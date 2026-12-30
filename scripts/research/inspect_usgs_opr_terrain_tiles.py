#!/usr/bin/env python3
"""Download and inspect small USGS 3DEP OPR DEM tiles intersecting preview NoData.

Only USGS public-domain OPR tiles from the identified St. Clair 2019 project
are eligible. The script verifies download sizes, hashes every tile, inspects
its raster CRS/vertical metadata, and measures valid pixels in the exact
NoData-region intersection. It does not compile or modify terrain assets.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from pyproj.enums import TransformDirection
from rasterio.errors import WindowError
from rasterio.windows import Window, from_bounds, intersection

from scripts.world.coordinate_transform import build_transform

PROJECT_TOKEN = "IL_HicksDome_FluorsparDistrict_2019_D19"
MAX_TILE_BYTES = 10_000_000
USER_AGENT = "STL-world-data-research/1.0"


def select_opr_tiles(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Select only small OPR products from the St. Clair 2019 project."""
    queries = report.get("usgs_tnm_access", {}).get("queries", [])
    selected: list[dict[str, Any]] = []
    for query in queries:
        if query.get("dataset") != "Original Product Resolution (OPR) Digital Elevation Model (DEM)":
            continue
        for item in query.get("items", []):
            title = str(item.get("title", ""))
            url = str(item.get("downloadURL", ""))
            size = item.get("sizeInBytes")
            if PROJECT_TOKEN not in title or PROJECT_TOKEN not in url:
                continue
            if not isinstance(size, int) or size <= 0 or size > MAX_TILE_BYTES:
                raise ValueError(f"unexpected OPR tile size for {title}: {size!r}")
            if not url.startswith("https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/OPR/Projects/"):
                raise ValueError(f"unexpected USGS OPR download host/path: {url}")
            if item.get("format") != "GeoTIFF":
                raise ValueError(f"unexpected OPR product format for {title}")
            selected.append(item)
    selected.sort(key=lambda item: str(item.get("title", "")))
    if not selected:
        raise ValueError("no eligible St. Clair 2019 OPR tiles found in TNMAccess report")
    return selected


def _download(item: dict[str, Any], output_dir: Path, retries: int = 3) -> dict[str, Any]:
    url = str(item["downloadURL"])
    filename = url.rsplit("/", 1)[-1]
    if not filename or Path(filename).name != filename:
        raise ValueError(f"invalid tile filename: {filename!r}")
    expected_size = int(item["sizeInBytes"])
    target = output_dir / filename
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error: str | None = None
    for attempt in range(1, retries + 1):
        digest = hashlib.sha256()
        byte_count = 0
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                if response.status != 200:
                    raise RuntimeError(f"unexpected HTTP status {response.status}")
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) != expected_size:
                    raise ValueError(f"Content-Length mismatch: {content_length} != {expected_size}")
                with target.open("wb") as output:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        byte_count += len(chunk)
                        if byte_count > expected_size or byte_count > MAX_TILE_BYTES:
                            raise ValueError("download exceeded expected or allowed tile size")
                        digest.update(chunk)
                        output.write(chunk)
            if byte_count != expected_size:
                raise ValueError(f"download size mismatch: {byte_count} != {expected_size}")
            return {
                "path": str(target),
                "filename": filename,
                "bytes": byte_count,
                "sha256": digest.hexdigest(),
                "download_attempts": attempt,
                "url": url,
            }
        except (urllib.error.URLError, urllib.error.HTTPError, socket.timeout, TimeoutError,
                ConnectionError, OSError, RuntimeError, ValueError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            target.unlink(missing_ok=True)
            if attempt < retries:
                time.sleep(2 ** (attempt - 1))
    raise RuntimeError(f"failed to download {filename}: {last_error}")


def _source_bounds_for_projected_region(
    projected_bounds: dict[str, float],
    transformer: Any,
    edge_spacing_m: float = 25.0,
) -> list[float]:
    east_min, east_max = float(projected_bounds["east_min"]), float(projected_bounds["east_max"])
    north_min, north_max = float(projected_bounds["north_min"]), float(projected_bounds["north_max"])
    edges = (
        ((east_min, north_min), (east_min, north_max)),
        ((east_max, north_min), (east_max, north_max)),
        ((east_min, north_min), (east_max, north_min)),
        ((east_min, north_max), (east_max, north_max)),
    )
    points: list[tuple[float, float]] = []
    for start, end in edges:
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        count = max(1, math.ceil(length / edge_spacing_m))
        for index in range(count + 1):
            fraction = index / count
            easting = start[0] + (end[0] - start[0]) * fraction
            northing = start[1] + (end[1] - start[1]) * fraction
            x, y = transformer.transform(easting, northing, direction=TransformDirection.INVERSE)
            if not math.isfinite(x) or not math.isfinite(y):
                raise ValueError("inverse source transform returned non-finite coordinates")
            points.append((float(x), float(y)))
    return [
        min(point[0] for point in points),
        min(point[1] for point in points),
        max(point[0] for point in points),
        max(point[1] for point in points),
    ]


def inspect_raster(
    path: Path,
    no_data_bounds_local_m: dict[str, float],
    anchor_easting: float,
    anchor_northing: float,
    grid_dir: Path,
) -> dict[str, Any]:
    with rasterio.open(path) as dataset:
        if dataset.count < 1:
            raise ValueError(f"raster has no bands: {path.name}")
        source_crs = dataset.crs
        if source_crs is None:
            raise ValueError(f"raster has no horizontal CRS: {path.name}")
        transformer, _ = build_transform(source_crs.to_string(), grid_dir=str(grid_dir))
        projected_bounds = {
            key: float(value) + (anchor_easting if key.startswith("east") else anchor_northing)
            for key, value in no_data_bounds_local_m.items()
        }
        source_bbox = _source_bounds_for_projected_region(projected_bounds, transformer)
        try:
            raw_window = from_bounds(*source_bbox, transform=dataset.transform)
            clipped_window = intersection(raw_window, Window(0, 0, dataset.width, dataset.height))
            window = clipped_window.round_offsets().round_lengths()
        except WindowError:
            window = Window(0, 0, 0, 0)

        if window.width > 0 and window.height > 0:
            band = dataset.read(1, window=window, masked=False)
            mask = dataset.read_masks(1, window=window) > 0
            valid = mask & np.isfinite(band)
            if dataset.nodata is not None:
                valid &= band != dataset.nodata
            valid_count = int(np.count_nonzero(valid))
            sample_count = int(band.size)
            nodata_count = sample_count - valid_count
            if valid_count:
                valid_values = band[valid]
                minimum = float(np.min(valid_values))
                maximum = float(np.max(valid_values))
                mean = float(np.mean(valid_values, dtype=np.float64))
            else:
                minimum = maximum = mean = None
        else:
            sample_count = valid_count = nodata_count = 0
            minimum = maximum = mean = None

        tags = dataset.tags()
        band_tags = dataset.tags(1)
        return {
            "filename": path.name,
            "crs": source_crs.to_string(),
            "crs_wkt": source_crs.to_wkt(),
            "bounds_source_crs": list(dataset.bounds),
            "transform": list(dataset.transform),
            "width": dataset.width,
            "height": dataset.height,
            "band_count": dataset.count,
            "dtype": dataset.dtypes[0],
            "nodata_value": dataset.nodata,
            "resolution_source_units": list(dataset.res),
            "raster_units": list(dataset.units),
            "scales": list(dataset.scales),
            "offsets": list(dataset.offsets),
            "compression": str(dataset.compression),
            "dataset_tags": tags,
            "band_tags": band_tags,
            "nodata_region_source_bbox": source_bbox,
            "nodata_region_window": {
                "col_off": int(window.col_off), "row_off": int(window.row_off),
                "width": int(window.width), "height": int(window.height),
            },
            "nodata_region_sample_count": sample_count,
            "nodata_region_valid_pixel_count": valid_count,
            "nodata_region_nodata_pixel_count": nodata_count,
            "nodata_region_valid_fraction": valid_count / sample_count if sample_count else None,
            "nodata_region_elevation_min": minimum,
            "nodata_region_elevation_max": maximum,
            "nodata_region_elevation_mean": mean,
        }


def inspect_products(
    source_report_path: Path,
    output_dir: Path,
    grid_dir: Path,
) -> dict[str, Any]:
    source_report = json.loads(source_report_path.read_text(encoding="utf-8"))
    tiles = select_opr_tiles(source_report)
    terrain = source_report["terrain_source"]
    local_bounds = terrain["largest_component_bounds_local_m"]
    header = json.loads(Path("public/data/terrain-preview.ce4b89f810288e4f.json").read_text(encoding="utf-8"))
    frame = header["preview_frame"]
    anchor_easting = float(frame["anchor_easting"])
    anchor_northing = float(frame["anchor_northing"])

    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for item in tiles:
        download = _download(item, output_dir)
        inspection = inspect_raster(
            Path(download["path"]), local_bounds, anchor_easting, anchor_northing, grid_dir
        )
        results.append({
            "product": {
                "title": item.get("title"),
                "publication_date": item.get("publicationDate"),
                "size_bytes": item.get("sizeInBytes"),
                "source_id": item.get("sourceId"),
                "metadata_url": item.get("metaUrl"),
                "project": PROJECT_TOKEN,
                "license": "USGS 3DEP public domain",
            },
            "download": download,
            "raster": inspection,
        })
    return {
        "schema_version": "1.0.0",
        "status": "completed",
        "source_report_sha256": hashlib.sha256(source_report_path.read_bytes()).hexdigest(),
        "projected_nodata_region_local_m": local_bounds,
        "tile_count": len(results),
        "total_download_bytes": sum(item["download"]["bytes"] for item in results),
        "tiles": results,
        "interpretation": [
            "A tile footprint or file presence does not prove complete ground coverage; valid-pixel counts are measured only in each tile's overlap with the NoData-region bounding rectangle.",
            "Raster CRS, units, vertical datum tags, and NoData values must be verified before combining elevations with the existing terrain.",
            "Water and bridge/tunnel surfaces must remain separate from ordinary ground terrain.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-report", type=Path, default=Path("artifacts/terrain-source-coverage.json"))
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/terrain-opr-tiles"))
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=Path("artifacts/terrain-opr-tile-inspection.json"))
    args = parser.parse_args()
    report = inspect_products(args.source_report, args.output_dir, args.grid_dir)
    payload = json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
