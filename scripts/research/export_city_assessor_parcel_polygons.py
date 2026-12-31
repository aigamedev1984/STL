#!/usr/bin/env python3
"""Export City Assessor parcel polygons via the public ArcGIS service.

Only parcel HANDLE and polygon geometry are retained. The service query requests
HANDLE alone (never owner/address attributes), returns geometry in EPSG:6344
using the documented ArcGIS WGS84-to-NAD83(2011) operation, and is paginated
for a deterministic citywide scan.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from shapely import make_valid
from shapely.affinity import translate
from shapely.geometry import box, mapping, shape
from shapely.ops import unary_union

SERVICE_LAYER_URL = (
    "https://maps8.stlouis-mo.gov/arcgis/rest/services/"
    "ASSESSOR/Assessor_Public_Parcels/MapServer/11"
)
SERVICE_QUERY_URL = SERVICE_LAYER_URL + "/query"
DATASET_URL = "https://www.stlouis-mo.gov/data/datasets/distribution.cfm?id=84"
TERMS_URL = "https://dynamic.stlouis-mo.gov/opendata/terms.cfm"
TARGET_CRS = "EPSG:6344"
SOURCE_CRS = "EPSG:3857"
DATUM_TRANSFORMATION = {
    "geoTransforms": [
        {"wkid": 108354, "transformForward": True},
    ],
}
DATUM_TRANSFORMATION_NAME = "WGS_1984_(ITRF00)_To_NAD_1983_2011"
DATUM_TRANSFORMATION_WKID = 108354
DATUM_TRANSFORMATION_ACCURACY_M = 0.1
PAGE_SIZE = 2000
USER_AGENT = "STL-World-Research/1.0 (citywide parcel-to-building spatial association)"


class ParcelPolygonExportError(ValueError):
    """Raised when parcel source geometry or its coordinate frame is invalid."""


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _request_json(params: dict[str, Any], attempts: int = 3) -> dict[str, Any]:
    body = urlencode({
        key: json.dumps(value, separators=(",", ":")) if isinstance(value, (dict, list)) else (str(value).lower() if isinstance(value, bool) else str(value))
        for key, value in params.items()
    }).encode("utf-8")
    request = urllib.request.Request(
        SERVICE_QUERY_URL,
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
        method="POST",
    )
    retryable = {408, 425, 429, 500, 502, 503, 504}
    last_error: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(payload, dict):
                raise ParcelPolygonExportError("ArcGIS query response root must be an object")
            if "error" in payload:
                error = payload["error"]
                raise ParcelPolygonExportError(
                    f"ArcGIS parcel query returned an error: {error.get('code')} {error.get('message')}"
                )
            return payload
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in retryable or attempt == attempts:
                raise
            delay = min(20.0, 2 ** attempt)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, json.JSONDecodeError) as error:
            last_error = error
            if attempt == attempts:
                raise
            delay = min(20.0, 2 ** attempt)
        print(f"Transient ArcGIS parcel query error; retry {attempt + 1}/{attempts} in {delay:.1f}s: {last_error}", flush=True)
        time.sleep(delay)
    raise ParcelPolygonExportError(f"ArcGIS parcel query failed after {attempts} attempts: {last_error}") from last_error


def _validate_geojson_crs(payload: dict[str, Any]) -> str:
    crs = payload.get("crs")
    if not isinstance(crs, dict):
        raise ParcelPolygonExportError("ArcGIS GeoJSON page omitted its CRS declaration")
    name = str((crs.get("properties") or {}).get("name") or "").strip().upper()
    accepted = {
        "EPSG:6344",
        "URN:OGC:DEF:CRS:EPSG::6344",
        "HTTP://WWW.OPENGIS.NET/DEF/CRS/EPSG/0/6344",
    }
    if name not in accepted:
        raise ParcelPolygonExportError(f"ArcGIS parcel page CRS is not EPSG:6344: {name!r}")
    return name


def _building_frame(source_root: Path) -> tuple[tuple[float, float], Any, dict[str, Any]]:
    index_path = source_root / "citywide-building-tiles" / "building-tile-index.json"
    manifest_path = source_root / "citywide-building-tiles" / "manifest.json"
    if not index_path.is_file() or not manifest_path.is_file():
        raise ParcelPolygonExportError("Citywide building tile index is missing")
    index_bytes = index_path.read_bytes()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if sha256_bytes(index_bytes) != manifest.get("index_sha256"):
        raise ParcelPolygonExportError("Citywide building tile index checksum mismatch")
    index = json.loads(index_bytes)
    if index.get("coordinate_reference", {}).get("projected") != TARGET_CRS:
        raise ParcelPolygonExportError("Building tile index must use EPSG:6344")
    anchor = index.get("preview_frame", {}).get("anchor_projected_m")
    if not isinstance(anchor, list) or len(anchor) != 2 or not all(
        isinstance(value, (int, float)) and math.isfinite(value) for value in anchor
    ):
        raise ParcelPolygonExportError("Building tile index has no finite projected anchor")
    bounds = [entry["bounds_local_m"] for entry in index.get("tiles", [])]
    if not bounds:
        raise ParcelPolygonExportError("Building tile index has no tile bounds")
    extent = box(
        min(item[0] for item in bounds), min(item[1] for item in bounds),
        max(item[2] for item in bounds), max(item[3] for item in bounds),
    )
    return (float(anchor[0]), float(anchor[1])), extent, {
        "building_tile_index_sha256": sha256_bytes(index_bytes),
        "building_tile_manifest_sha256": sha256_file(manifest_path),
        "preview_anchor_projected_m": [float(anchor[0]), float(anchor[1])],
        "building_extent_local_m": list(extent.bounds),
    }


def _write_stream_asset(path: Path, raw_bytes: int, raw_digest: str, feature_count: int) -> dict[str, Any]:
    compressed = path.read_bytes()
    return {
        "file": path.name,
        "compression": "gzip",
        "feature_count": feature_count,
        "bytes": len(compressed),
        "uncompressed_bytes": raw_bytes,
        "sha256": sha256_bytes(compressed),
        "uncompressed_sha256": raw_digest,
    }


def _merge_parcel_geometry(existing: Any | None, incoming: Any) -> tuple[Any, bool]:
    """Merge multiple polygon features that share one authoritative parcel HANDLE."""
    if existing is None:
        return incoming, False
    merged = unary_union([existing, incoming])
    if merged.is_empty or merged.geom_type not in ("Polygon", "MultiPolygon"):
        raise ParcelPolygonExportError("Duplicate HANDLE union produced non-polygonal geometry")
    if not merged.is_valid:
        merged = make_valid(merged)
    if merged.is_empty or merged.geom_type not in ("Polygon", "MultiPolygon") or not merged.is_valid:
        raise ParcelPolygonExportError("Duplicate HANDLE union could not be repaired as polygon geometry")
    return merged, True


def _parcel_page_query_params(offset: int) -> dict[str, Any]:
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ParcelPolygonExportError("parcel page offset must be a non-negative integer")
    return {
        "where": "1=1",
        "outFields": "Handle",
        "returnGeometry": True,
        "outSR": 6344,
        "datumTransformation": DATUM_TRANSFORMATION,
        "resultRecordCount": PAGE_SIZE,
        "resultOffset": offset,
        "orderByFields": "OBJECTID ASC",
        "f": "geojson",
    }


def export_parcel_polygons(output: Path, source_root: Path) -> dict[str, Any]:
    anchor, building_extent, building_frame = _building_frame(source_root)
    count_payload = _request_json({
        "where": "1=1",
        "returnCountOnly": True,
        "f": "json",
    })
    total_count = count_payload.get("count")
    if isinstance(total_count, bool) or not isinstance(total_count, int) or total_count < 100_000:
        raise ParcelPolygonExportError(f"Unexpected city parcel count from ArcGIS service: {total_count!r}")

    output.mkdir(parents=True, exist_ok=True)
    parcel_path = output / "parcel-polygons.jsonl.gz"
    rejected = {"missing_handle": 0, "invalid_geometry": 0, "outside_building_extent": 0}
    geometry_by_handle: dict[str, Any] = {}
    handle_feature_counts: dict[str, int] = {}
    duplicate_handle_feature_count = 0
    repaired_count = 0
    scanned_count = 0
    page_count = math.ceil(total_count / PAGE_SIZE)

    with parcel_path.open("wb") as handle_stream:
        with gzip.GzipFile(fileobj=handle_stream, mode="wb", filename="", mtime=0, compresslevel=6) as stream:
            for page_number, offset in enumerate(range(0, total_count, PAGE_SIZE), start=1):
                payload = _request_json(_parcel_page_query_params(offset))
                _validate_geojson_crs(payload)
                features = payload.get("features")
                expected = min(PAGE_SIZE, total_count - offset)
                if not isinstance(features, list) or len(features) != expected:
                    raise ParcelPolygonExportError(
                        f"ArcGIS parcel page {page_number}/{page_count} returned "
                        f"{len(features) if isinstance(features, list) else 'no'} features; expected {expected}"
                    )
                for feature in features:
                    scanned_count += 1
                    properties = feature.get("properties") or {}
                    handle = str(properties.get("Handle") or "").strip()
                    if not handle:
                        rejected["missing_handle"] += 1
                        continue
                    geometry_data = feature.get("geometry")
                    if not isinstance(geometry_data, dict):
                        rejected["invalid_geometry"] += 1
                        continue
                    geometry = shape(geometry_data)
                    if geometry.is_empty or geometry.geom_type not in ("Polygon", "MultiPolygon"):
                        rejected["invalid_geometry"] += 1
                        continue
                    if not geometry.is_valid:
                        geometry = make_valid(geometry)
                        repaired_count += 1
                    if geometry.is_empty or geometry.geom_type not in ("Polygon", "MultiPolygon") or not geometry.is_valid:
                        rejected["invalid_geometry"] += 1
                        continue
                    local = translate(geometry, xoff=-anchor[0], yoff=-anchor[1])
                    if local.is_empty or not local.is_valid:
                        rejected["invalid_geometry"] += 1
                        continue
                    if not local.intersects(building_extent):
                        rejected["outside_building_extent"] += 1
                        continue
                    previous = geometry_by_handle.get(handle)
                    merged, was_duplicate = _merge_parcel_geometry(previous, local)
                    geometry_by_handle[handle] = merged
                    handle_feature_counts[handle] = handle_feature_counts.get(handle, 0) + 1
                    if was_duplicate:
                        duplicate_handle_feature_count += 1
                if page_number % 5 == 0 or page_number == page_count:
                    print(
                        f"Scanned {scanned_count:,}/{total_count:,} parcel polygons; "
                        f"retained {len(geometry_by_handle):,} unique parcel handles.",
                        flush=True,
                    )

    retained_count = len(geometry_by_handle)
    if scanned_count != total_count or retained_count < 100_000:
        raise ParcelPolygonExportError(
            f"Parcel polygon scan coverage is incomplete: scanned={scanned_count}/{total_count}, retained={retained_count}"
        )
    uncompressed_bytes = 0
    uncompressed_digest = hashlib.sha256()
    with parcel_path.open("wb") as handle_stream:
        with gzip.GzipFile(fileobj=handle_stream, mode="wb", filename="", mtime=0, compresslevel=6) as stream:
            for handle, geometry in sorted(geometry_by_handle.items()):
                row = {"handle": handle, "geometry": mapping(geometry)}
                raw_line = (json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
                stream.write(raw_line)
                uncompressed_bytes += len(raw_line)
                uncompressed_digest.update(raw_line)
    asset = _write_stream_asset(parcel_path, uncompressed_bytes, uncompressed_digest.hexdigest(), retained_count)
    manifest = {
        "type": "STLCityAssessorParcelPolygonSnapshot",
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "dataset": "City of St. Louis Current Parcels",
            "publisher": "City of St. Louis Assessor's Office",
            "dataset_url": DATASET_URL,
            "service_url": SERVICE_LAYER_URL,
            "service_layer_id": 11,
            "catalog_updated": "2026-08-27",
            "terms_url": TERMS_URL,
            "copyright": "City of St. Louis Assessor's Office",
            "reuse_note": "Public City open-data distribution. The query requested only HANDLE and geometry; raw site addresses, owner names, owner addresses, and all other parcel attributes were not requested or retained. Parcel geometry is build-time only and is not included in the browser runtime package.",
            "query": {
                "where": "1=1",
                "out_fields": ["Handle"],
                "page_size": PAGE_SIZE,
                "page_count": page_count,
                "source_feature_count": total_count,
            },
        },
        "coordinate_reference": {
            "source": SOURCE_CRS,
            "target": TARGET_CRS,
            "axis_order": ["east", "north"],
            "units": "metres",
            "transform_operation": DATUM_TRANSFORMATION_NAME,
            "transform_wkid": DATUM_TRANSFORMATION_WKID,
            "transform_accuracy_m": DATUM_TRANSFORMATION_ACCURACY_M,
            "output_crs_verified": True,
        },
        "preview_frame": building_frame,
        "summary": {
            "source_parcel_polygon_count": total_count,
            "scanned_parcel_polygon_count": scanned_count,
            "retained_parcel_polygon_count": retained_count,
            "unique_handle_count": retained_count,
            "duplicate_handle_feature_count": duplicate_handle_feature_count,
            "maximum_features_per_handle": max(handle_feature_counts.values(), default=0),
            "geometry_repaired_count": repaired_count,
            "rejected": rejected,
            "raw_addresses_requested": False,
            "owner_fields_requested": False,
            "non_handle_attributes_requested": False,
        },
        "assets": {"parcel_polygons": asset},
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True, help="Citywide source artifact root")
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/city-assessor-parcel-polygons"))
    args = parser.parse_args()
    export_parcel_polygons(args.output_dir, args.source_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
