#!/usr/bin/env python3
"""Export a reproducible, Census-polygon-filtered Overture citywide building snapshot.

The source query uses a buffered WGS84 bbox for efficient partition selection,
then tests every source footprint against the Census St. Louis city polygon in
a common projected frame. Complete building footprints are retained (not cut
at the city boundary); each record is classified as inside, crossing, or
context. Invalid source geometries are quarantined, never silently repaired.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import sqlite3
import tempfile
import warnings
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import CRS, Transformer
from shapely import transform as shapely_transform
from shapely import wkb
from shapely.geometry import mapping, shape
from shapely.errors import GEOSException
from shapely.validation import explain_validity
from pyproj.exceptions import ProjError

from scripts.world.coordinate_transform import configure_proj_data_directory

from scripts.research.inspect_citywide_overture import (
    CENSUS_GEOID,
    OVERTURE_COLLECTION_URL,
    census_city_geometry,
    fetch_json,
)
from scripts.research.inspect_citywide_overture import FeatureAccumulator

PROJECT_CLIP_CRS = CRS.from_epsg(6344)  # NAD83(2011) / UTM zone 15N
MAX_ACCEPTED_OPERATION_ACCURACY_M = 2.0
MAX_BOUNDARY_OPERATION_ACCURACY_M = 0.2
PROVIDER = "Overture Maps Foundation"
LICENSE = "ODbL-1.0"
ATTRIBUTION = "© Overture Maps Foundation; includes data from OpenStreetMap contributors and other sources."
SOURCE_URL = "https://docs.overturemaps.org/"


class CitywideExportError(ValueError):
    """Raised when a citywide source extract cannot be produced safely."""


def _operation_accuracy(
    transformer: Transformer,
    label: str,
    *,
    allow_unknown: bool = False,
) -> float | None:
    accuracy = float(transformer.accuracy)
    if not math.isfinite(accuracy) or accuracy < 0:
        if allow_unknown:
            return None
        raise CitywideExportError(f"{label} has unknown coordinate-operation accuracy")
    if accuracy > MAX_ACCEPTED_OPERATION_ACCURACY_M:
        raise CitywideExportError(
            f"{label} accuracy {accuracy:.3f} m exceeds the "
            f"{MAX_ACCEPTED_OPERATION_ACCURACY_M:.1f} m extraction limit"
        )
    return accuracy


def prepare_extract_aoi(
    year: int, margin_m: float, proj_data_dir: str | None = None
) -> dict[str, Any]:
    """Prepare city/context geometry and query bounds in the approved EPSG:6344 frame."""
    configure_proj_data_directory(proj_data_dir)
    if not math.isfinite(margin_m) or margin_m < 0 or margin_m > 10000:
        raise CitywideExportError("context margin must be between 0 and 10,000 metres")

    boundary, source_crs, source_url = census_city_geometry(year)
    geographic_crs = CRS.from_user_input("OGC:CRS84")
    boundary_transformer = Transformer.from_crs(
        source_crs, PROJECT_CLIP_CRS, always_xy=True,
        allow_ballpark=False, only_best=True,
    )
    source_transformer = Transformer.from_crs(
        geographic_crs, PROJECT_CLIP_CRS, always_xy=True,
        allow_ballpark=False, only_best=True,
    )
    inverse_transformer = Transformer.from_crs(
        PROJECT_CLIP_CRS, geographic_crs, always_xy=True,
        allow_ballpark=False, only_best=True,
    )

    boundary_accuracy = _operation_accuracy(
        boundary_transformer, "Census boundary transformation"
    )
    source_accuracy = _operation_accuracy(
        source_transformer, "WGS84 source geometry transformation"
    )
    query_accuracy = _operation_accuracy(
        inverse_transformer, "EPSG:6344 query bbox inverse transformation"
    )
    if boundary_accuracy > MAX_BOUNDARY_OPERATION_ACCURACY_M:
        raise CitywideExportError(
            f"Census boundary transformation accuracy {boundary_accuracy:.3f} m exceeds "
            f"{MAX_BOUNDARY_OPERATION_ACCURACY_M:.1f} m"
        )

    city_projected = shapely_transform(
        boundary, boundary_transformer.transform, interleaved=False
    )
    if city_projected.is_empty or not city_projected.is_valid:
        raise CitywideExportError("projected Census city boundary is invalid")
    context_projected = city_projected.buffer(margin_m)
    query_projected = context_projected.buffer(
        max(boundary_accuracy, source_accuracy, query_accuracy)
    )
    context_geographic = shapely_transform(
        query_projected,
        lambda x, y: inverse_transformer.transform(x, y, errcheck=True),
        interleaved=False,
    )
    west, south, east, north = context_geographic.bounds
    if not all(math.isfinite(v) for v in (west, south, east, north)):
        raise CitywideExportError("query bbox contains non-finite coordinates")

    return {
        "city_projected": city_projected,
        "context_projected": context_projected,
        "bbox": (west, south, east, north),
        "boundary_source_url": source_url,
        "source_crs": source_crs.to_string(),
        "clip_crs": PROJECT_CLIP_CRS.to_string(),
        "analysis_crs": PROJECT_CLIP_CRS.to_string(),
        "boundary_transformer": boundary_transformer,
        "source_transformer": source_transformer,
        "inverse_transformer": inverse_transformer,
        "boundary_transform_accuracy_m": boundary_accuracy,
        "source_transform_accuracy_m": source_accuracy,
        "query_bbox_transform_accuracy_m": query_accuracy,
        "boundary_relation_uncertainty_m": max(boundary_accuracy, source_accuracy, query_accuracy),
        "context_margin_m": margin_m,
        "boundary_sha256": hashlib.sha256(
            json.dumps(mapping(city_projected), sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
    }

def schema_versions_from_batch(batch: Any) -> dict[str, str]:
    """Read the pinned Overture schema versions from GeoParquet Arrow metadata."""
    metadata = getattr(getattr(batch, "schema", None), "metadata", None) or {}
    raw = metadata.get(b"schema_versions") or metadata.get("schema_versions")
    if raw is None:
        return {}
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise CitywideExportError("Arrow schema_versions metadata is not a JSON object")
    return {str(key): str(value) for key, value in parsed.items()}


def _source_geometry(value: Any):
    if hasattr(value, "geom_type"):
        return value
    if isinstance(value, dict):
        return shape(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        try:
            return wkb.loads(bytes(value))
        except Exception as error:
            raise CitywideExportError(f"source WKB geometry cannot be decoded: {error}") from error
    raise CitywideExportError(
        "source geometry is not a Shapely geometry, GeoJSON object, or WKB byte sequence"
    )


def classify_projected_geometry(geometry: Any, city: Any, context: Any) -> str | None:
    """Return inside/crosses/context, or None when outside the buffered AOI."""
    if geometry.is_empty or not geometry.is_valid:
        raise CitywideExportError("invalid source geometry: " + explain_validity(geometry))
    if geometry.geom_type not in ("Polygon", "MultiPolygon"):
        raise CitywideExportError(f"unsupported building geometry type: {geometry.geom_type}")
    if not geometry.intersects(context):
        return None
    if city.covers(geometry):
        return "inside"
    if city.intersects(geometry):
        return "crosses"
    return "context"


def build_feature_record(
    record: dict[str, Any],
    feature_type: str,
    relation: str,
    release: str,
    schema_version: str,
    boundary_relation_uncertainty_m: float | None = None,
) -> dict[str, Any]:
    source_id = record.get("id")
    if not isinstance(source_id, str) or not source_id.strip():
        raise CitywideExportError("source feature is missing a stable string ID")
    if feature_type not in ("building", "building_part"):
        raise CitywideExportError(f"unsupported Overture feature collection: {feature_type}")

    source_records = []
    for source in record.get("sources") or []:
        if not isinstance(source, dict):
            continue
        item = {}
        for key in ("dataset", "property", "record_id", "update_time", "confidence"):
            if key in source:
                item[key] = source[key]
        source_records.append(item)

    properties = {
        "source_provider": PROVIDER,
        "source_release": release,
        "source_schema_version": schema_version,
        "source_collection": feature_type,
        "source_feature_id": source_id,
        "boundary_relation": relation,
        "boundary_relation_method": "projected_polygon_intersection",
        "boundary_relation_uncertainty_m": boundary_relation_uncertainty_m,
        "building_id": record.get("building_id"),
        "height_m": record.get("height"),
        "min_height_m": record.get("min_height"),
        "num_floors": record.get("num_floors"),
        "roof_height_m": record.get("roof_height"),
        "roof_shape": record.get("roof_shape"),
        "subtype": record.get("subtype"),
        "class": record.get("class"),
        "has_parts": record.get("has_parts"),
        "sources": source_records,
    }
    return {
        "type": "Feature",
        "id": f"overture:{feature_type}:{source_id}",
        "properties": properties,
        "geometry": mapping(_source_geometry(record.get("geometry"))),
    }


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def export_citywide(
    release: str,
    output_dir: Path,
    year: int = 2026,
    margin_m: float = 1500.0,
    proj_data_dir: str | None = None,
) -> dict[str, Any]:
    try:
        from overturemaps import record_batch_reader
        from overturemaps.core import StacIndexWarning
    except ImportError as error:
        raise RuntimeError("Install requirements-research-citywide.txt") from error

    aoi = prepare_extract_aoi(year, margin_m, proj_data_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    buildings_path = output_dir / "buildings.geojsonl.gz"
    parts_path = output_dir / "building-parts.geojsonl.gz"
    quarantine_path = output_dir / "quarantine.jsonl.gz"

    with tempfile.TemporaryDirectory(prefix="stl-citywide-overture-") as temporary:
        database = Path(temporary) / "features.sqlite3"
        connection = sqlite3.connect(database)
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute("PRAGMA temp_store=FILE")
        connection.executescript("""
            CREATE TABLE features (
                feature_type TEXT NOT NULL,
                feature_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                boundary_relation TEXT NOT NULL,
                PRIMARY KEY (feature_type, feature_id)
            );
            CREATE TABLE quarantine (
                feature_type TEXT NOT NULL,
                feature_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (feature_type, feature_id)
            );
        """)

        accumulators = {}
        relation_counts = {kind: Counter() for kind in ("building", "building_part")}
        quarantine_counts = Counter()
        total_seen = Counter()
        collections = {}
        parent_ids: set[str] = set()
        part_parent_ids: set[str] = set()

        for feature_type in ("building", "building_part"):
            collection_url = OVERTURE_COLLECTION_URL.format(
                release=release, feature_type=feature_type
            )
            collection = fetch_json(collection_url)
            if collection.get("license") != LICENSE:
                raise CitywideExportError(
                    f"unexpected Overture license for {feature_type}: {collection.get('license')}"
                )
            schema_version = str(collection.get("version") or collection.get("schema_version") or "unknown")
            collections[feature_type] = {
                "id": collection.get("id"),
                "license": collection.get("license"),
                "url": collection_url,
                "schema_version": schema_version,
            }
            accumulator = FeatureAccumulator(feature_type)
            accumulators[feature_type] = accumulator

            with warnings.catch_warnings():
                warnings.simplefilter("error", StacIndexWarning)
                reader = record_batch_reader(
                    feature_type,
                    bbox=aoi["bbox"],
                    release=release,
                    stac=True,
                    connect_timeout=30,
                    request_timeout=180,
                )
            if reader is None:
                continue

            for batch in reader:
                if not collections[feature_type].get("schema_versions"):
                    schema_versions = schema_versions_from_batch(batch)
                    if schema_versions:
                        schema_version = schema_versions.get("overture-schema", schema_version)
                        collections[feature_type]["schema_version"] = schema_version
                        collections[feature_type]["schema_versions"] = schema_versions
                for record in batch.to_pylist():
                    total_seen[feature_type] += 1
                    source_id = record.get("id")
                    if not isinstance(source_id, str) or not source_id.strip():
                        quarantine_counts[(feature_type, "missing_id")] += 1
                        continue
                    try:
                        source_geometry = _source_geometry(record.get("geometry"))
                        if source_geometry.is_empty or not source_geometry.is_valid:
                            raise CitywideExportError(
                                "invalid source geometry: " + explain_validity(source_geometry)
                            )
                        if source_geometry.geom_type not in ("Polygon", "MultiPolygon"):
                            raise CitywideExportError(
                                f"unsupported source geometry type: {source_geometry.geom_type}"
                            )
                        projected_geometry = shapely_transform(
                            source_geometry,
                            lambda x, y: aoi["source_transformer"].transform(
                                x, y, errcheck=True
                            ),
                            interleaved=False,
                        )
                        relation = classify_projected_geometry(
                            projected_geometry, aoi["city_projected"], aoi["context_projected"]
                        )
                        if relation is None:
                            continue
                        feature = build_feature_record(
                            record, feature_type, relation, release, schema_version,
                            boundary_relation_uncertainty_m=max(
                                aoi["boundary_transform_accuracy_m"] or 0.0,
                                aoi["source_transform_accuracy_m"],
                            ),
                        )
                        payload = _canonical_json(feature).decode("utf-8")
                        connection.execute(
                            "INSERT INTO features VALUES (?, ?, ?, ?)",
                            (feature_type, feature["id"], payload, relation),
                        )
                        accumulator.add(record)
                        relation_counts[feature_type][relation] += 1
                        if feature_type == "building":
                            parent_ids.add(source_id)
                        elif record.get("building_id"):
                            part_parent_ids.add(str(record["building_id"]))
                    except sqlite3.IntegrityError as error:
                        raise CitywideExportError(
                            f"duplicate {feature_type} source ID in pinned release: {source_id}"
                        ) from error
                    except (CitywideExportError, ValueError, TypeError, OverflowError, GEOSException, ProjError) as error:
                        quarantine_counts[(feature_type, type(error).__name__)] += 1
                        quarantine = {
                            "feature_type": feature_type,
                            "source_feature_id": source_id,
                            "reason": str(error),
                        }
                        connection.execute(
                            "INSERT OR REPLACE INTO quarantine VALUES (?, ?, ?)",
                            (feature_type, source_id, _canonical_json(quarantine).decode("utf-8")),
                        )
            connection.commit()

        # Write separate parent/part streams to keep runtime loaders simple.
        # The database remains disk-backed, so large geometry sets are bounded.
        def write_type(feature_type: str, path: Path) -> dict[str, Any]:
            digest = hashlib.sha256()
            count = 0
            with path.open("wb") as raw:
                with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0, filename="") as compressed:
                    for (payload,) in connection.execute(
                        "SELECT payload FROM features WHERE feature_type=? ORDER BY feature_id",
                        (feature_type,),
                    ):
                        line = payload.encode("utf-8") + b"\n"
                        compressed.write(line)
                        digest.update(line)
                        count += 1
            return {
                "feature_count": count,
                "compressed_bytes": path.stat().st_size,
                "uncompressed_sha256": digest.hexdigest(),
                "compressed_sha256": _sha256_file(path),
            }

        buildings_stats = write_type("building", buildings_path)
        parts_stats = write_type("building_part", parts_path)
        quarantine_stats = {
            "feature_count": 0,
            "compressed_bytes": 0,
            "compressed_sha256": hashlib.sha256(b"").hexdigest(),
        }
        with quarantine_path.open("wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0, filename="") as compressed:
                digest = hashlib.sha256()
                for (payload,) in connection.execute(
                    "SELECT payload FROM quarantine ORDER BY feature_type, feature_id"
                ):
                    line = payload.encode("utf-8") + b"\n"
                    compressed.write(line)
                    digest.update(line)
                    quarantine_stats["feature_count"] += 1
                quarantine_stats["uncompressed_sha256"] = digest.hexdigest()
        quarantine_stats["compressed_bytes"] = quarantine_path.stat().st_size
        quarantine_stats["compressed_sha256"] = _sha256_file(quarantine_path)

        manifest = {
            "schema_version": "1.0.0",
            "dataset": "stl-citywide-overture-buildings",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "provider": PROVIDER,
            "source_url": SOURCE_URL,
            "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
            "release": release,
            "license": LICENSE,
            "license_url": "https://opendatacommons.org/licenses/odbl/1-0/",
            "attribution": ATTRIBUTION,
            "boundary": {
                "provider": "U.S. Census Bureau TIGER/Line",
                "year": year,
                "geoid": CENSUS_GEOID,
                "source_url": aoi["boundary_source_url"],
                "source_crs": aoi["source_crs"],
                "clip_crs": aoi["clip_crs"],
                "context_margin_m": margin_m,
                "boundary_transform_accuracy_m": aoi["boundary_transform_accuracy_m"],
                "source_transform_accuracy_m": aoi["source_transform_accuracy_m"],
                "query_bbox_transform_accuracy_m": aoi["query_bbox_transform_accuracy_m"],
                "query_bbox_wgs84": list(aoi["bbox"]),
                "boundary_sha256": aoi["boundary_sha256"],
                "boundary_uncertainty_note": (
                    "Boundary relation uses a documented coordinate operation with the recorded "
                    "accuracy; features close to the Census boundary should be reviewed rather "
                    "than treated as legal parcel determinations."
                ),
            },
            "collections": collections,
            "query_feature_counts": dict(total_seen),
            "selected_feature_counts": {
                "building": buildings_stats["feature_count"],
                "building_part": parts_stats["feature_count"],
            },
            "boundary_relation_counts": {
                kind: dict(counts) for kind, counts in relation_counts.items()
            },
            "parent_part_relationships": {
                "parent_ids_in_extract": len(parent_ids),
                "part_parent_ids_in_extract": len(part_parent_ids),
                "part_parent_ids_missing_from_parent_extract": len(part_parent_ids - parent_ids),
            },
            "attribute_inventory": {
                kind: accumulator.summary() for kind, accumulator in accumulators.items()
            },
            "quarantine": {
                "feature_count": quarantine_stats["feature_count"],
                "reason_counts": {
                    f"{kind}:{reason}": count
                    for (kind, reason), count in sorted(quarantine_counts.items())
                },
                "sha256": quarantine_stats["compressed_sha256"],
            },
            "assets": {
                "buildings": {"path": buildings_path.name, **buildings_stats},
                "building_parts": {"path": parts_path.name, **parts_stats},
                "quarantine": {"path": quarantine_path.name, **quarantine_stats},
            },
            "limitations": [
                "Selection uses a broad WGS84 bbox followed by projected polygon intersection with documented datum-operation uncertainty; the bbox itself is not treated as the city boundary.",
                "Complete source footprints are preserved and classified; geometries are not clipped at the City limit or context edge.",
                "The Census county-equivalent boundary and per-feature coordinate-operation uncertainty are recorded; this is not a legal parcel or cadastral determination.",
                "Overture is mixed-source conflated data; source records are retained per property but do not independently validate geometry or attributes.",
                "Source confidence is preserved with its source meaning and is not automatically a height-accuracy score.",
                "Invalid or unsupported source geometries are quarantined and never silently repaired.",
                "This extract is a research source snapshot, not yet the canonical EPSG:6344 STL world dataset or production runtime package.",
            ],
        }
        manifest_path.write_bytes(_canonical_json(manifest) + b"\n")
        connection.close()
    print(json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default="2026-12-16.0")
    parser.add_argument("--boundary-year", type=int, default=2026)
    parser.add_argument("--context-margin-m", type=float, default=1500.0)
    parser.add_argument("--proj-data-dir", default=None, help="Directory containing pinned local PROJ grids")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    export_citywide(
        args.release,
        args.output_dir,
        year=args.boundary_year,
        margin_m=args.context_margin_m,
        proj_data_dir=args.proj_data_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
