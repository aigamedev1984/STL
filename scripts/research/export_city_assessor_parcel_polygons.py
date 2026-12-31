#!/usr/bin/env python3
"""Export City of St. Louis parcel polygons in the verified STL local frame.

Only parcel HANDLE and polygon geometry are retained. The source shapefile's
owner, site-address, and assessment fields are intentionally discarded here;
use attributes are joined separately from the privacy-preserving Assessor
parcel-use snapshot by HANDLE.
"""
from __future__ import annotations

import argparse
import gzip
import io
import hashlib
import json
import math
import os
import shutil
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import shapefile
from pyproj import CRS
from shapely import make_valid
from shapely.affinity import translate
from shapely.geometry import box, mapping, shape
from shapely.ops import transform as transform_geometry

from scripts.world.coordinate_transform import build_transform

PARCEL_POLYGON_URL = "https://dynamic.stlouis-mo.gov/citydata/downloads/prcl_shape.zip"
DATASET_URL = "https://www.stlouis-mo.gov/data/datasets/distribution.cfm?id=84"
TERMS_URL = "https://dynamic.stlouis-mo.gov/opendata/terms.cfm"
TARGET_CRS = "EPSG:6344"
MAX_TRANSFORM_ACCURACY_M = 5.0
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


def download(url: str, path: Path, attempts: int = 3) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    retryable = {408, 425, 429, 500, 502, 503, 504}
    last_error: BaseException | None = None
    for attempt in range(1, attempts + 1):
        partial.unlink(missing_ok=True)
        try:
            with urllib.request.urlopen(request, timeout=90) as response, partial.open("wb") as output:
                shutil.copyfileobj(response, output)
                status = getattr(response, "status", 200)
            if partial.stat().st_size <= 0:
                raise OSError("City parcel polygon download was empty")
            digest = sha256_file(partial)
            partial.replace(path)
            return {
                "url": url,
                "http_status": status,
                "bytes": path.stat().st_size,
                "sha256": digest,
                "download_attempts": attempt,
            }
        except urllib.error.HTTPError as error:
            last_error = error
            partial.unlink(missing_ok=True)
            if error.code not in retryable or attempt == attempts:
                raise
            retry_after = error.headers.get("Retry-After") if error.headers else None
            try:
                delay = min(60.0, max(1.0, float(retry_after))) if retry_after else min(30.0, 2 ** attempt)
            except ValueError:
                delay = min(30.0, 2 ** attempt)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            last_error = error
            partial.unlink(missing_ok=True)
            if attempt == attempts:
                raise
            delay = min(30.0, 2 ** attempt)
        print(f"Transient parcel polygon download error; retry {attempt + 1}/{attempts} in {delay:.1f}s: {last_error}")
        time.sleep(delay)
    raise ParcelPolygonExportError(f"Unable to download parcel polygons after {attempts} attempts") from last_error


def _safe_shapefile_members(archive: zipfile.ZipFile) -> dict[str, bytes]:
    members = [name for name in archive.namelist() if Path(name).suffix.casefold() in {".shp", ".shx", ".dbf", ".prj"}]
    by_suffix: dict[str, list[str]] = {}
    for name in members:
        member_path = Path(name)
        if member_path.is_absolute() or ".." in member_path.parts or not member_path.name:
            raise ParcelPolygonExportError("Parcel shapefile archive contains an unsafe member path")
        by_suffix.setdefault(member_path.suffix.casefold(), []).append(name)
    if any(len(by_suffix.get(suffix, [])) != 1 for suffix in (".shp", ".shx", ".dbf", ".prj")):
        raise ParcelPolygonExportError("Expected exactly one SHP, SHX, DBF, and PRJ file in parcel archive")
    component_paths = [Path(by_suffix[suffix][0]) for suffix in (".shp", ".shx", ".dbf", ".prj")]
    if len({item.stem.casefold() for item in component_paths}) != 1 or len({str(item.parent) for item in component_paths}) != 1:
        raise ParcelPolygonExportError("Parcel shapefile component names do not share one directory and stem")
    return {suffix: archive.read(by_suffix[suffix][0]) for suffix in (".shp", ".shx", ".dbf", ".prj")}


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


def _write_jsonl_gzip(path: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    raw = b"".join(
        (json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        for row in rows
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        with gzip.GzipFile(fileobj=handle, mode="wb", filename="", mtime=0, compresslevel=6) as stream:
            stream.write(raw)
    compressed = path.read_bytes()
    return {
        "file": path.name,
        "compression": "gzip",
        "feature_count": len(rows),
        "bytes": len(compressed),
        "uncompressed_bytes": len(raw),
        "sha256": sha256_bytes(compressed),
        "uncompressed_sha256": sha256_bytes(raw),
    }


def export_parcel_polygons(
    output: Path,
    source_root: Path,
    download_dir: Path,
    grid_dir: str,
) -> dict[str, Any]:
    anchor, building_extent, building_frame = _building_frame(source_root)
    source_zip = download(PARCEL_POLYGON_URL, download_dir / "current-parcel-polygons.zip")
    with zipfile.ZipFile(download_dir / "current-parcel-polygons.zip") as archive:
        members = _safe_shapefile_members(archive)
    source_crs = CRS.from_wkt(members[".prj"].decode("utf-8-sig"))
    transformer, source_crs = build_transform(source_crs.to_wkt(), grid_dir=grid_dir)
    accuracy = float(transformer.accuracy)
    if not math.isfinite(accuracy) or accuracy < 0 or accuracy > MAX_TRANSFORM_ACCURACY_M:
        raise ParcelPolygonExportError(
            f"Parcel-to-world transform accuracy is unknown or exceeds {MAX_TRANSFORM_ACCURACY_M:.1f}m: {accuracy}"
        )
    reader = shapefile.Reader(
        shp=io.BytesIO(members[".shp"]),
        shx=__import__("io").BytesIO(members[".shx"]),
        dbf=__import__("io").BytesIO(members[".dbf"]),
        encoding="latin1",
    )
    fields = [str(field[0]).strip().casefold() for field in reader.fields[1:]]
    if "handle" not in fields:
        reader.close()
        raise ParcelPolygonExportError("Current parcel polygon shapefile is missing HANDLE")
    handle_index = fields.index("handle")
    output.mkdir(parents=True, exist_ok=True)
    parcel_path = output / "parcel-polygons.jsonl.gz"
    rejected: dict[str, int] = {"missing_handle": 0, "invalid_geometry": 0, "outside_building_extent": 0}
    seen_handles: set[str] = set()
    repaired_count = 0
    source_count = 0
    retained_count = 0
    uncompressed_bytes = 0
    uncompressed_digest = hashlib.sha256()
    with parcel_path.open("wb") as handle_stream:
        with gzip.GzipFile(fileobj=handle_stream, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            for geometry_record, attribute_record in zip(reader.iterShapes(), reader.iterRecords()):
                source_count += 1
                handle = str(attribute_record[handle_index] or "").strip()
                if not handle:
                    rejected["missing_handle"] += 1
                    continue
                geometry = shape(geometry_record.__geo_interface__)
                if geometry.is_empty or geometry.geom_type not in ("Polygon", "MultiPolygon"):
                    rejected["invalid_geometry"] += 1
                    continue
                if not geometry.is_valid:
                    geometry = make_valid(geometry)
                    repaired_count += 1
                if geometry.is_empty or geometry.geom_type not in ("Polygon", "MultiPolygon") or not geometry.is_valid:
                    rejected["invalid_geometry"] += 1
                    continue
                projected = transform_geometry(transformer.transform, geometry)
                local = translate(projected, xoff=-anchor[0], yoff=-anchor[1])
                if local.is_empty or not local.is_valid:
                    rejected["invalid_geometry"] += 1
                    continue
                if not local.intersects(building_extent):
                    rejected["outside_building_extent"] += 1
                    continue
                if handle in seen_handles:
                    raise ParcelPolygonExportError(f"Duplicate parcel HANDLE in current polygon layer: {handle}")
                seen_handles.add(handle)
                row = {"handle": handle, "geometry": mapping(local)}
                raw_line = (json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
                stream.write(raw_line)
                uncompressed_bytes += len(raw_line)
                uncompressed_digest.update(raw_line)
                retained_count += 1
                if retained_count % 20_000 == 0:
                    print(f"Transformed and retained {retained_count:,} parcel polygons.", flush=True)

    reader.close()
    if source_count < 100_000 or retained_count < 100_000:
        raise ParcelPolygonExportError(
            f"Current parcel polygon coverage is unexpectedly small: scanned={source_count}, retained={retained_count}"
        )
    compressed = parcel_path.read_bytes()
    asset = {
        "file": parcel_path.name,
        "compression": "gzip",
        "feature_count": retained_count,
        "bytes": len(compressed),
        "uncompressed_bytes": uncompressed_bytes,
        "sha256": sha256_bytes(compressed),
        "uncompressed_sha256": uncompressed_digest.hexdigest(),
    }
    manifest = {
        "type": "STLCityAssessorParcelPolygonSnapshot",
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "dataset": "City of St. Louis Current Parcels",
            "publisher": "City of St. Louis",
            "dataset_url": DATASET_URL,
            "download_url": PARCEL_POLYGON_URL,
            "terms_url": TERMS_URL,
            "catalog_updated": "2026-08-27",
            "copyright": "City of St. Louis Assessor's Office",
            "reuse_note": "Public City GIS dataset. Raw site addresses, owner names, owner addresses, and all parcel attributes other than HANDLE are discarded. Parcel geometry and HANDLE are retained only for spatial association with city building footprints.",
            "download": source_zip,
        },
        "coordinate_reference": {
            "source": source_crs.to_string(),
            "target": TARGET_CRS,
            "axis_order": ["east", "north"],
            "units": "metres",
            "transform_operation": transformer.description,
            "transform_accuracy_m": accuracy,
            "nadcon5_grid_directory": str(Path(grid_dir).resolve()),
        },
        "preview_frame": building_frame,
        "summary": {
            "source_parcel_polygon_count": source_count,
            "retained_parcel_polygon_count": retained_count,
            "unique_handle_count": len(seen_handles),
            "geometry_repaired_count": repaired_count,
            "rejected": rejected,
            "raw_addresses_retained": False,
            "owner_fields_retained": False,
            "non_handle_attributes_retained": False,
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
    parser.add_argument("--download-dir", type=Path, default=Path("artifacts/assessor-parcel-polygon-source"))
    parser.add_argument("--grid-dir", default=os.environ.get("STL_NADCON5_GRID_DIR"))
    args = parser.parse_args()
    if not args.grid_dir:
        raise ParcelPolygonExportError("A verified NADCON5 grid directory is required")
    export_parcel_polygons(args.output_dir, args.source_root, args.download_dir, args.grid_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
