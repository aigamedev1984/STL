#!/usr/bin/env python3
"""Download and inspect small USGS 3DEP OPR DEM tiles intersecting preview NoData.

Only USGS public-domain OPR tiles from the identified St. Clair 2019 project
are eligible. The script verifies download sizes, hashes every tile, inspects
its raster CRS/vertical metadata, and measures valid pixels in the exact
NoData-region intersection. It does not compile or modify terrain assets.
"""
from __future__ import annotations

import argparse
import gzip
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
import pyproj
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


def load_pinned_opr_manifest(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "1.0.0":
        raise ValueError("unsupported pinned OPR manifest schema")
    if manifest.get("project") != PROJECT_TOKEN:
        raise ValueError("pinned OPR manifest project mismatch")
    if manifest.get("license") != "USGS 3DEP public domain":
        raise ValueError("pinned OPR manifest license mismatch")
    items = manifest.get("tiles")
    if not isinstance(items, list) or not items:
        raise ValueError("pinned OPR manifest has no tiles")
    for item in items:
        title = str(item.get("title", ""))
        url = str(item.get("downloadURL", ""))
        size = item.get("sizeInBytes")
        digest = str(item.get("sha256", ""))
        filename = str(item.get("filename", ""))
        if PROJECT_TOKEN not in title or PROJECT_TOKEN not in url:
            raise ValueError("pinned OPR tile does not match approved project")
        if not url.startswith("https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/OPR/Projects/"):
            raise ValueError("pinned OPR tile has an untrusted download URL")
        if not isinstance(size, int) or size <= 0 or size > MAX_TILE_BYTES:
            raise ValueError("pinned OPR tile size is outside the allowed limit")
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest.lower()):
            raise ValueError("pinned OPR tile SHA-256 is invalid")
        if not filename or Path(filename).name != filename or url.rsplit("/", 1)[-1] != filename:
            raise ValueError("pinned OPR tile filename does not match its URL")
        if item.get("format") != "GeoTIFF":
            raise ValueError("pinned OPR tile format is not GeoTIFF")
    return manifest, items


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
            actual_sha256 = digest.hexdigest()
            expected_sha256 = item.get("sha256")
            if expected_sha256 and actual_sha256.lower() != str(expected_sha256).lower():
                raise ValueError(f"SHA-256 mismatch: {actual_sha256} != {expected_sha256}")
            return {
                "path": str(target),
                "filename": filename,
                "bytes": byte_count,
                "sha256": actual_sha256,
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
        compound_crs = pyproj.CRS.from_wkt(source_crs.to_wkt())
        if not compound_crs.is_compound or len(compound_crs.sub_crs_list) != 2:
            raise ValueError(f"expected horizontal + vertical compound CRS: {path.name}")
        horizontal_crs, vertical_crs = compound_crs.sub_crs_list
        transformer, _ = build_transform(horizontal_crs.to_string(), grid_dir=str(grid_dir))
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
            "horizontal_crs": horizontal_crs.to_string(),
            "horizontal_crs_name": horizontal_crs.name,
            "horizontal_crs_epsg": horizontal_crs.to_epsg(),
            "horizontal_axis_unit": horizontal_crs.axis_info[0].unit_name,
            "vertical_crs": vertical_crs.to_string(),
            "vertical_crs_name": vertical_crs.name,
            "vertical_crs_epsg": vertical_crs.to_epsg(),
            "vertical_datum_name": vertical_crs.datum.name,
            "vertical_axis_unit": vertical_crs.axis_info[0].unit_name,
            "vertical_unit_to_metres": vertical_crs.axis_info[0].unit_conversion_factor,
            "compound_crs_name": compound_crs.name,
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


def _residual_summary(residuals: np.ndarray) -> dict[str, Any]:
    if residuals.size == 0:
        return {"count": 0}
    absolute = np.abs(residuals)
    return {
        "count": int(residuals.size),
        "mean_m": float(np.mean(residuals, dtype=np.float64)),
        "median_m": float(np.median(residuals)),
        "rmse_m": float(np.sqrt(np.mean(np.square(residuals), dtype=np.float64))),
        "p95_absolute_m": float(np.percentile(absolute, 95)),
        "p99_absolute_m": float(np.percentile(absolute, 99)),
        "maximum_absolute_m": float(np.max(absolute)),
        "minimum_m": float(np.min(residuals)),
        "maximum_m": float(np.max(residuals)),
    }


def _compare_tile_to_preview(
    path: Path,
    header: dict[str, Any],
    preview_values: np.ndarray,
    grid_east: np.ndarray,
    grid_north: np.ndarray,
    assigned: np.ndarray,
    grid_dir: Path,
) -> dict[str, Any]:
    """Compare tile samples to the existing preview and cover its NoData grid nodes."""
    with rasterio.open(path) as dataset:
        compound_crs = pyproj.CRS.from_wkt(dataset.crs.to_wkt())
        if not compound_crs.is_compound or len(compound_crs.sub_crs_list) != 2:
            raise ValueError(f"expected horizontal + vertical compound CRS: {path.name}")
        horizontal_crs, vertical_crs = compound_crs.sub_crs_list
        target_vertical = pyproj.CRS.from_user_input(
            header["coordinate_reference"]["vertical"]
        )
        if vertical_crs.datum.name != target_vertical.datum.name:
            raise ValueError(
                f"vertical datum mismatch: {vertical_crs.datum.name} != {target_vertical.datum.name}"
            )
        geoid_model_match = (
            "GEOID12B" in compound_crs.name.upper()
            and "GEOID12B" in str(header["source"].get("vertical_crs", "")).upper()
        )
        if not geoid_model_match:
            raise ValueError("source/preview geoid model is not explicitly GEOID12B")
        vertical_factor = float(vertical_crs.axis_info[0].unit_conversion_factor)
        if not math.isclose(vertical_factor, 0.30480060960121924, rel_tol=0.0, abs_tol=1e-12):
            raise ValueError(f"unexpected source vertical unit conversion factor: {vertical_factor}")

        transformer, target_crs = build_transform(horizontal_crs.to_string(), grid_dir=str(grid_dir))
        xs, ys = transformer.transform(
            grid_east.ravel(), grid_north.ravel(), direction=TransformDirection.INVERSE
        )
        inverse = ~dataset.transform
        cols_f = inverse.a * xs + inverse.b * ys + inverse.c
        rows_f = inverse.d * xs + inverse.e * ys + inverse.f
        cols = np.floor(cols_f).astype(np.int32)
        rows = np.floor(rows_f).astype(np.int32)
        inside = (
            (rows >= 0) & (rows < dataset.height)
            & (cols >= 0) & (cols < dataset.width)
            & ~assigned
        )
        assigned[inside] = True
        flat_preview = preview_values.ravel()
        preview_nodata = ~np.isfinite(flat_preview)
        inside_indices = np.flatnonzero(inside)
        source_band = dataset.read(1, masked=False)
        source_mask = dataset.read_masks(1) > 0
        source_values = source_band[rows[inside], cols[inside]]
        source_valid = source_mask[rows[inside], cols[inside]] & np.isfinite(source_values)
        if dataset.nodata is not None:
            source_valid &= source_values != dataset.nodata
        local_nodata = preview_nodata[inside_indices]
        nodata_covered = int(np.count_nonzero(local_nodata))
        nodata_valid = int(np.count_nonzero(local_nodata & source_valid))
        nodata_invalid = nodata_covered - nodata_valid
        preview_valid = ~local_nodata
        compare_mask = preview_valid & source_valid
        preview_absolute = flat_preview[inside_indices][compare_mask] + float(header["anchor_elevation_metres"])
        source_metres = source_values[compare_mask].astype(np.float64) * vertical_factor
        residuals = source_metres - preview_absolute.astype(np.float64)
        return {
            "horizontal_crs": horizontal_crs.to_string(),
            "horizontal_crs_epsg": horizontal_crs.to_epsg(),
            "vertical_crs": vertical_crs.to_string(),
            "vertical_crs_epsg": vertical_crs.to_epsg(),
            "vertical_datum_name": vertical_crs.datum.name,
            "vertical_geoid_model_match": geoid_model_match,
            "vertical_unit": vertical_crs.axis_info[0].unit_name,
            "vertical_unit_to_metres": vertical_factor,
            "coordinate_operation_to_epsg6344": transformer.description,
            "coordinate_operation_accuracy_m": transformer.accuracy,
            "preview_grid_nodes_in_tile": int(inside.sum()),
            "preview_nodata_nodes_in_tile": nodata_covered,
            "preview_nodata_nodes_with_valid_source": nodata_valid,
            "preview_nodata_nodes_with_source_nodata": nodata_invalid,
            "preview_valid_overlap_samples": int(np.count_nonzero(compare_mask)),
            "preview_overlap_residual_source_minus_preview": _residual_summary(residuals),
            "_residuals_for_aggregate": residuals,
        }


def inspect_products(
    source_report_path: Path,
    tile_manifest_path: Path,
    output_dir: Path,
    grid_dir: Path,
) -> dict[str, Any]:
    source_report = json.loads(source_report_path.read_text(encoding="utf-8"))
    pinned_manifest, tiles = load_pinned_opr_manifest(tile_manifest_path)
    terrain = source_report["terrain_source"]
    local_bounds = terrain["largest_component_bounds_local_m"]
    header_path = Path("public/data/terrain-preview.ce4b89f810288e4f.json")
    header = json.loads(header_path.read_text(encoding="utf-8"))
    if terrain.get("data_gzip_sha256") != header.get("data_gzip_sha256"):
        raise ValueError("pinned TNMAccess terrain-source snapshot does not match the checked-in preview grid")
    binary_path = Path("public/data") / header["data_file"]
    compressed = binary_path.read_bytes()
    if hashlib.sha256(compressed).hexdigest() != header["data_gzip_sha256"]:
        raise ValueError("preview terrain compressed checksum mismatch")
    raw = gzip.decompress(compressed)
    if hashlib.sha256(raw).hexdigest() != header["data_sha256"]:
        raise ValueError("preview terrain uncompressed checksum mismatch")
    width, height = int(header["width"]), int(header["height"])
    preview_values = np.frombuffer(raw, dtype="<f4").reshape((height, width))
    if int(np.count_nonzero(~np.isfinite(preview_values))) != int(header["no_data_count"]):
        raise ValueError("preview terrain NoData count mismatch")
    frame = header["preview_frame"]
    anchor_easting = float(frame["anchor_easting"])
    anchor_northing = float(frame["anchor_northing"])
    columns, rows = np.meshgrid(np.arange(width), np.arange(height))
    grid_east = (
        anchor_easting + float(header["origin_east"])
        + columns * float(header["spacing_east"])
    )
    grid_north = (
        anchor_northing + float(header["origin_north"])
        - rows * float(header["spacing_north"])
    )
    assigned = np.zeros(width * height, dtype=bool)

    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    all_residuals: list[np.ndarray] = []
    total_nodata_covered = 0
    total_nodata_valid = 0
    total_nodata_source_void = 0
    for item in tiles:
        download = _download(item, output_dir)
        path = Path(download["path"])
        inspection = inspect_raster(
            path, local_bounds, anchor_easting, anchor_northing, grid_dir
        )
        comparison = _compare_tile_to_preview(
            path, header, preview_values, grid_east, grid_north, assigned, grid_dir
        )
        residuals = comparison.pop("_residuals_for_aggregate")
        if residuals.size:
            all_residuals.append(residuals)
        total_nodata_covered += comparison["preview_nodata_nodes_in_tile"]
        total_nodata_valid += comparison["preview_nodata_nodes_with_valid_source"]
        total_nodata_source_void += comparison["preview_nodata_nodes_with_source_nodata"]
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
            "preview_comparison": comparison,
        })
    total_nodata = int(header["no_data_count"])
    aggregate_residuals = np.concatenate(all_residuals) if all_residuals else np.array([], dtype=np.float64)
    return {
        "schema_version": "1.0.0",
        "status": "completed",
        "source_report_sha256": hashlib.sha256(source_report_path.read_bytes()).hexdigest(),
        "pinned_tile_manifest_sha256": hashlib.sha256(tile_manifest_path.read_bytes()).hexdigest(),
        "pinned_tile_manifest_discovery": pinned_manifest.get("discovery"),
        "preview_terrain_sha256": header["data_sha256"],
        "projected_nodata_region_local_m": local_bounds,
        "tile_count": len(results),
        "total_download_bytes": sum(item["download"]["bytes"] for item in results),
        "source_coverage_of_preview_nodata": {
            "preview_nodata_grid_nodes": total_nodata,
            "covered_by_opr_tiles": total_nodata_covered,
            "covered_by_valid_opr_elevation": total_nodata_valid,
            "covered_by_opr_nodata": total_nodata_source_void,
            "not_covered_by_any_opr_tile": total_nodata - total_nodata_covered,
            "valid_elevation_coverage_fraction": total_nodata_valid / total_nodata if total_nodata else 1.0,
        },
        "preview_overlap_vertical_comparison": _residual_summary(aggregate_residuals),
        "vertical_datum_contract": {
            "preview_vertical_crs": header["coordinate_reference"]["vertical"],
            "preview_vertical_units": header["coordinate_reference"]["vertical_units"],
            "preview_geoid_model": header["source"]["vertical_crs"],
            "expected_source_vertical_crs_epsg": 6360,
            "expected_source_vertical_unit": "US survey foot",
            "expected_source_geoid_model": "GEOID12B",
            "conversion_to_metres": 0.30480060960121924,
        },
        "tiles": results,
        "interpretation": [
            "NoData-region grid-node coverage is sampled at the existing preview terrain grid centres, not inferred from tile bounding boxes.",
            "Vertical residuals compare the 2019 OPR source with the 2017 preview source after unit conversion; temporal surface changes, water, and interpolation differences remain possible.",
            "A matching vertical datum does not identify water pixels or justify treating all source values as ordinary ground.",
            "No terrain assets are modified by this audit.",
        ],
    }

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-report", type=Path, default=Path("artifacts/terrain-source-coverage.json"))
    parser.add_argument("--tile-manifest", type=Path, default=Path("research/terrain_opr_tiles_manifest.json"))
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/terrain-opr-tiles"))
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=Path("artifacts/terrain-opr-tile-inspection.json"))
    args = parser.parse_args()
    report = inspect_products(args.source_report, args.tile_manifest, args.output_dir, args.grid_dir)
    payload = json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
