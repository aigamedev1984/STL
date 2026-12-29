#!/usr/bin/env python3
"""Export Microsoft's pinned global building-footprint tiles for St. Louis.

Only L9 tiles intersecting the Census city plus context buffer are downloaded.
Source geometries remain in EPSG:4326; a documented research transform is used
only for spatial filtering. This produces a research snapshot, never runtime
assets. Invalid or conflicting records are quarantined rather than repaired.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlparse

from shapely.geometry import shape, mapping
from shapely.validation import explain_validity

from scripts.research.export_citywide_overture import prepare_extract_aoi

INDEX_URL = "https://bfppub.blob.core.windows.net/$web/2026-11-12/dataset-links.csv"
INDEX_RELEASE = "2026-11-12"
EXPECTED_INDEX_SHA256 = "b3e3e9966cdfd3e3cef4aeed43a36c6d144e96d537501506a669ded68b127612"
EXPECTED_TILE_SHA256 = {
    "023111311": "6a37204b3e3bf94ae25f4c79567fdfaee3cba491fc86069b573dedc4f7dbd262",
}
ALLOWED_BLOB_HOSTS = {
    "bfppub.blob.core.windows.net",
    "bfppub.z5.web.core.windows.net",
}
DATASET_RELEASE = "Microsoft Global ML Building Footprints"
LICENSE = "CDLA-Permissive-2.0"
ATTRIBUTION = "Microsoft Global ML Building Footprints; Bing Maps imagery contributors"
SOURCE_CRS = "EPSG:4326"
ZOOM = 9
USER_AGENT = "STL-3D-Explorer/1.0 (Microsoft building footprint research)"
MAX_RECORD_BYTES = 8 * 1024 * 1024


class MicrosoftExportError(RuntimeError):
    """Raised when Microsoft's public building source cannot be safely exported."""


def _validate_microsoft_blob_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_BLOB_HOSTS:
        raise MicrosoftExportError(f"URL is not an approved Microsoft dataset host: {url}")


def _request_bytes(url: str, timeout: int = 90) -> bytes:
    _validate_microsoft_blob_url(url)
    request = Request(url, headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            with urlopen(request, timeout=timeout) as response:
                _validate_microsoft_blob_url(response.geturl())
                return response.read()
        except HTTPError as error:
            last_error = error
            if error.code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                raise
            retry = error.headers.get("Retry-After")
            try:
                delay = int(retry)
            except (TypeError, ValueError):
                delay = min(2 ** (attempt + 1), 20)
            time.sleep(min(max(delay, 1), 30))
        except (URLError, TimeoutError) as error:
            last_error = error
            if attempt == 3:
                raise
            time.sleep(min(2 ** (attempt + 1), 20))
    raise MicrosoftExportError(f"request retries exhausted: {last_error}")


def tile_xy(lon: float, lat: float, zoom: int = ZOOM) -> tuple[int, int]:
    """Convert longitude/latitude to Bing Web Mercator XYZ tile coordinates."""
    if not math.isfinite(lon) or not math.isfinite(lat) or not -180 <= lon <= 180:
        raise ValueError("invalid longitude/latitude")
    lat = max(min(lat, 85.05112878), -85.05112878)
    scale = 1 << zoom
    x = int(math.floor((lon + 180.0) / 360.0 * scale))
    sin_lat = math.sin(math.radians(lat))
    y = int(math.floor((0.5 - math.log((1 + sin_lat) / (1 - sin_lat)) / (4 * math.pi)) * scale))
    return min(max(x, 0), scale - 1), min(max(y, 0), scale - 1)


def quadkey_for_tile(x: int, y: int, zoom: int = ZOOM) -> str:
    """Encode Bing XYZ tile coordinates as a quadkey."""
    if zoom < 1 or zoom > 23:
        raise ValueError("zoom must be between 1 and 23")
    limit = 1 << zoom
    if not (0 <= x < limit and 0 <= y < limit):
        raise ValueError("tile coordinate is outside zoom range")
    digits = []
    for level in range(zoom, 0, -1):
        mask = 1 << (level - 1)
        digit = (1 if x & mask else 0) + (2 if y & mask else 0)
        digits.append(str(digit))
    return "".join(digits)


def quadkeys_for_bbox(
    west: float, south: float, east: float, north: float, zoom: int = ZOOM
) -> set[str]:
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("invalid geographic bounding box")
    x_min, y_north = tile_xy(west, north, zoom)
    x_max, y_south = tile_xy(east, south, zoom)
    return {
        quadkey_for_tile(x, y, zoom)
        for x in range(min(x_min, x_max), max(x_min, x_max) + 1)
        for y in range(min(y_north, y_south), max(y_north, y_south) + 1)
    }


def parse_dataset_index(payload: bytes, required_quadkeys: set[str]) -> tuple[list[dict], str]:
    digest = hashlib.sha256(payload).hexdigest()
    try:
        text = payload.decode("utf-8-sig")
        reader = csv.DictReader(text.splitlines())
    except (UnicodeDecodeError, csv.Error) as error:
        raise MicrosoftExportError(f"Microsoft dataset index is not valid UTF-8 CSV: {error}") from error
    required_columns = {"Location", "QuadKey", "Url", "Size"}
    if not reader.fieldnames or not required_columns.issubset(set(reader.fieldnames)):
        raise MicrosoftExportError(
            f"Microsoft dataset index is missing required columns: {sorted(required_columns)}"
        )
    rows = []
    seen = set()
    for row in reader:
        location = (row.get("Location") or "").strip()
        normalized_location = "".join(character for character in location.casefold() if character.isalnum())
        quadkey = (row.get("QuadKey") or "").strip()
        url = (row.get("Url") or "").strip()
        if normalized_location not in {"unitedstates", "usa", "us"} or quadkey not in required_quadkeys:
            continue
        _validate_microsoft_blob_url(url)
        if quadkey in seen:
            raise MicrosoftExportError(f"duplicate US tile index entry for quadkey {quadkey}")
        seen.add(quadkey)
        rows.append({
            "location": location,
            "quadkey": quadkey,
            "url": url,
            "published_size": (row.get("Size") or "").strip(),
        })
    return sorted(rows, key=lambda item: item["quadkey"]), digest


def _download_file(url: str, destination: Path) -> dict[str, Any]:
    _validate_microsoft_blob_url(url)
    request = Request(url, headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            digest = hashlib.sha256()
            size = 0
            with urlopen(request, timeout=180) as response, destination.open("wb") as output:
                _validate_microsoft_blob_url(response.geturl())
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    output.write(block)
                    digest.update(block)
                    size += len(block)
            if size == 0:
                raise MicrosoftExportError("Microsoft tile download is empty")
            return {"compressed_bytes": size, "compressed_sha256": digest.hexdigest()}
        except HTTPError as error:
            last_error = error
            if error.code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                raise
            time.sleep(min(2 ** (attempt + 1), 20))
        except (URLError, TimeoutError) as error:
            last_error = error
            if attempt == 3:
                raise
            time.sleep(min(2 ** (attempt + 1), 20))
    raise MicrosoftExportError(f"tile download retries exhausted: {last_error}")


def _source_properties(record: dict[str, Any]) -> dict[str, Any]:
    nested = record.get("properties")
    return nested if isinstance(nested, dict) else record


def _stable_source_id(record: dict[str, Any], properties: dict[str, Any], quadkey: str, geometry_data: dict) -> tuple[str, str]:
    for candidate in (
        record.get("id"),
        properties.get("id"),
        properties.get("building_id"),
        properties.get("buildingId"),
        properties.get("fid"),
    ):
        if isinstance(candidate, (str, int)) and str(candidate).strip():
            return str(candidate), "provider_id"
    canonical = json.dumps(geometry_data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256((quadkey + "|" + canonical).encode("utf-8")).hexdigest(), "geometry_hash_fallback"


def _positive_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and number > 0 else None


def _confidence(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and 0.0 <= number <= 1.0 else None


def normalize_record(
    record: dict[str, Any],
    quadkey: str,
    line_number: int,
    aoi: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    geometry_data = record.get("geometry")
    if not isinstance(geometry_data, dict):
        return None, {"source_tile_quadkey": quadkey, "source_line": line_number, "reason": "missing GeoJSON geometry"}
    try:
        geometry = shape(geometry_data)
        if geometry.is_empty or not geometry.is_valid:
            return None, {
                "source_tile_quadkey": quadkey,
                "source_line": line_number,
                "reason": "invalid source geometry: " + explain_validity(geometry),
            }
        if geometry.geom_type not in ("Polygon", "MultiPolygon"):
            return None, {
                "source_tile_quadkey": quadkey,
                "source_line": line_number,
                "reason": f"unsupported geometry type: {geometry.geom_type}",
            }
        if not all(math.isfinite(float(value)) for value in geometry.bounds):
            raise ValueError("non-finite geometry bounds")
        west, south, east, north = geometry.bounds
        if west < -180 or east > 180 or south < -90 or north > 90:
            raise ValueError("geometry coordinates are outside EPSG:4326")
        projected = geometry_transform(geometry, aoi["source_transformer"].transform)
        if not projected.is_valid or projected.is_empty:
            raise ValueError("projected source geometry is invalid")
        relation = classify_projected_geometry(
            projected, aoi["city_projected"], aoi["context_projected"]
        )
        if relation is None:
            return None, None
    except Exception as error:
        return None, {
            "source_tile_quadkey": quadkey,
            "source_line": line_number,
            "reason": f"geometry processing error: {error}",
        }

    properties = _source_properties(record)
    source_id, id_method = _stable_source_id(record, properties, quadkey, geometry_data)
    raw_height = properties.get("height", record.get("height"))
    raw_confidence = properties.get("confidence", record.get("confidence"))
    height = _positive_number(raw_height)
    confidence = _confidence(raw_confidence)
    capture_date = (
        properties.get("capture_date")
        or properties.get("captureDate")
        or properties.get("date")
        or record.get("capture_date")
    )
    feature = {
        "type": "Feature",
        "id": f"microsoft:global:{INDEX_RELEASE}:{source_id}",
        "properties": {
            "source_provider": DATASET_RELEASE,
            "source_license": LICENSE,
            "source_release": INDEX_RELEASE,
            "source_collection": "building_footprints",
            "source_feature_id": source_id,
            "source_id_method": id_method,
            "source_tile_quadkey": quadkey,
            "source_crs": SOURCE_CRS,
            "boundary_relation": relation,
            "boundary_relation_method": "projected_polygon_intersection",
            "boundary_relation_uncertainty_m": max(
                aoi["source_transform_accuracy_m"],
                aoi["boundary_transform_accuracy_m"] or 0.0,
            ),
            "height_m": height,
            "height_value_status": "measured" if height is not None else "not_provided_or_unmeasured",
            "confidence": confidence,
            "capture_date": str(capture_date) if capture_date is not None else None,
        },
        "geometry": mapping(geometry),
    }
    return feature, None


def geometry_transform(geometry: Any, transform: Any):
    from shapely import transform as shapely_transform
    return shapely_transform(geometry, transform, interleaved=False)


def classify_projected_geometry(geometry: Any, city: Any, context: Any) -> str | None:
    if not geometry.intersects(context):
        return None
    if city.covers(geometry):
        return "inside"
    if city.intersects(geometry):
        return "crosses"
    return "context"


def _write_gzip_jsonl(path: Path, records: list[dict]) -> dict[str, Any]:
    digest = hashlib.sha256()
    count = 0
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as stream:
            for record in records:
                line = (
                    json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
                    + "\n"
                ).encode("utf-8")
                stream.write(line)
                digest.update(line)
                count += 1
    return {
        "path": path.name,
        "feature_count": count,
        "compressed_bytes": path.stat().st_size,
        "compressed_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "uncompressed_sha256": digest.hexdigest(),
    }


def export_citywide(output_dir: Path, year: int = 2026, margin_m: float = 1500.0) -> dict[str, Any]:
    aoi = prepare_extract_aoi(year, margin_m)
    west, south, east, north = aoi["bbox"]
    required_quadkeys = quadkeys_for_bbox(west, south, east, north, ZOOM)
    index_payload = _request_bytes(INDEX_URL)
    rows, index_sha256 = parse_dataset_index(index_payload, required_quadkeys)
    if index_sha256 != EXPECTED_INDEX_SHA256:
        raise MicrosoftExportError(
            f"Microsoft dataset index checksum mismatch: expected {EXPECTED_INDEX_SHA256}, got {index_sha256}"
        )
    indexed_quadkeys = {row["quadkey"] for row in rows}
    missing_quadkeys = sorted(required_quadkeys - indexed_quadkeys)
    if not rows:
        reader = csv.DictReader(index_payload.decode("utf-8-sig").splitlines())
        locations = Counter((row.get("Location") or "").strip() for row in reader)
        reader = csv.DictReader(index_payload.decode("utf-8-sig").splitlines())
        matching_quadkeys = [
            {
                "location": row.get("Location"),
                "quadkey": row.get("QuadKey"),
                "url": row.get("Url"),
                "size": row.get("Size"),
            }
            for row in reader
            if (row.get("QuadKey") or "").strip() in required_quadkeys
        ]
        raise MicrosoftExportError(
            "No US tiles matched. "
            f"Required quadkeys: {sorted(required_quadkeys)}. "
            f"Matching rows regardless of location: {matching_quadkeys[:20]}. "
            f"Index locations: {locations.most_common(30)}."
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    features: list[dict] = []
    quarantine: list[dict] = []
    seen_ids: dict[str, str] = {}
    geometry_hashes = Counter()
    tile_reports = []
    for row in rows:
        with tempfile.TemporaryDirectory(prefix="stl-ms-buildings-") as temporary:
            tile_path = Path(temporary) / f"{row['quadkey']}.csv.gz"
            download = _download_file(row["url"], tile_path)
            expected_tile_sha256 = EXPECTED_TILE_SHA256.get(row["quadkey"])
            if expected_tile_sha256 is None or download["compressed_sha256"] != expected_tile_sha256:
                raise MicrosoftExportError(
                    f"Microsoft tile checksum mismatch for quadkey {row['quadkey']}: "
                    f"expected {expected_tile_sha256}, got {download['compressed_sha256']}"
                )
            tile_count = 0
            duplicate_count = 0
            with gzip.open(tile_path, "rt", encoding="utf-8") as stream:
                for line_number, line in enumerate(stream, 1):
                    if len(line) > MAX_RECORD_BYTES:
                        quarantine.append({
                            "source_tile_quadkey": row["quadkey"],
                            "source_line": line_number,
                            "reason": "source record exceeds 8 MiB safety limit",
                        })
                        continue
                    if not line.strip():
                        continue
                    try:
                        record = json.loads(line)
                        if not isinstance(record, dict):
                            raise ValueError("record is not a JSON object")
                        feature, rejected = normalize_record(record, row["quadkey"], line_number, aoi)
                        if rejected:
                            quarantine.append(rejected)
                        if feature is None:
                            continue
                        source_id = feature["properties"]["source_feature_id"]
                        geometry_digest = hashlib.sha256(
                            json.dumps(feature["geometry"], sort_keys=True, separators=(",", ":")).encode("utf-8")
                        ).hexdigest()
                        geometry_hashes[geometry_digest] += 1
                        prior = seen_ids.get(source_id)
                        if prior is not None:
                            if prior != geometry_digest:
                                quarantine.append({
                                    "source_tile_quadkey": row["quadkey"],
                                    "source_line": line_number,
                                    "source_feature_id": source_id,
                                    "reason": "duplicate provider ID has conflicting geometry",
                                })
                            else:
                                duplicate_count += 1
                            continue
                        seen_ids[source_id] = geometry_digest
                        features.append(feature)
                        tile_count += 1
                    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
                        quarantine.append({
                            "source_tile_quadkey": row["quadkey"],
                            "source_line": line_number,
                            "reason": f"record parse error: {error}",
                        })
            tile_reports.append({
                "quadkey": row["quadkey"],
                "url": row["url"],
                "published_size": row["published_size"],
                **download,
                "source_records_retained": tile_count,
                "duplicate_records_skipped": duplicate_count,
            })

    assets = {
        "buildings": _write_gzip_jsonl(output_dir / "buildings.geojsonl.gz", features),
        "quarantine": _write_gzip_jsonl(output_dir / "quarantine.geojsonl.gz", quarantine),
    }
    relation_counts = Counter(feature["properties"]["boundary_relation"] for feature in features)
    height_count = sum(feature["properties"]["height_m"] is not None for feature in features)
    confidence_count = sum(feature["properties"]["confidence"] is not None for feature in features)
    manifest = {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "provider": DATASET_RELEASE,
        "source_url": "https://github.com/microsoft/GlobalMLBuildingFootprints",
        "dataset_index_url": INDEX_URL,
        "dataset_index_release": INDEX_RELEASE,
        "dataset_index_sha256": index_sha256,
        "license": LICENSE,
        "attribution": ATTRIBUTION,
        "coordinate_reference_system": SOURCE_CRS,
        "tile_zoom": ZOOM,
        "aoi": {
            "boundary_year": year,
            "census_geoid": "29510",
            "context_margin_m": margin_m,
            "query_bbox_wgs84": [west, south, east, north],
            "boundary_sha256_epsg26915": aoi["boundary_sha256"],
            "boundary_source_url": aoi["boundary_source_url"],
            "classification_crs": aoi["clip_crs"],
            "source_transform_accuracy_m": aoi["source_transform_accuracy_m"],
            "boundary_transform_accuracy_m": aoi["boundary_transform_accuracy_m"],
            "geometry_clipped": False,
        },
        "tiles": {
            "required_quadkeys": sorted(required_quadkeys),
            "downloaded": tile_reports,
            "missing_from_index": missing_quadkeys,
        },
        "summary": {
            "feature_count": len(features),
            "quarantine_count": len(quarantine),
            "boundary_relation_counts": dict(relation_counts),
            "height_attribute_count": height_count,
            "height_coverage_percent": round(100 * height_count / len(features), 3) if features else 0.0,
            "confidence_attribute_count": confidence_count,
            "confidence_coverage_percent": round(100 * confidence_count / len(features), 3) if features else 0.0,
            "duplicate_geometry_hash_groups": sum(count > 1 for count in geometry_hashes.values()),
        },
        "assets": assets,
        "limitations": [
            "Microsoft footprints are machine-extracted polygons, not survey-grade cadastral boundaries.",
            "Microsoft height values are imagery-derived estimates and require independent calibration before gameplay or engineering use.",
            "The source does not provide residential/commercial occupancy classification; residential prioritization must come from a separate semantic source such as OSM tags.",
            "The source CRS is EPSG:4326. Coordinates are retained unchanged; the EPSG:26915 transform is used only for AOI classification.",
            "The output is a research snapshot and is not promoted to canonical runtime geometry.",
        ],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/source/microsoft"))
    parser.add_argument("--boundary-year", type=int, default=2026)
    parser.add_argument("--context-margin-m", type=float, default=1500.0)
    args = parser.parse_args()
    manifest = export_citywide(args.output_dir, args.boundary_year, args.context_margin_m)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
