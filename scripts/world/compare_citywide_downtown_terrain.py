#!/usr/bin/env python3
"""Compare citywide 3DEP terrain against the existing downtown 2017 LiDAR grid."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path

import numpy as np


class TerrainOverlapError(ValueError):
    """Raised when terrain grids cannot be compared safely."""


def _load_grid(header_path: Path, data_path: Path) -> tuple[dict, np.ndarray]:
    try:
        header = json.loads(header_path.read_text(encoding="utf-8"))
        compressed = data_path.read_bytes()
        raw = gzip.decompress(compressed)
    except (OSError, EOFError, gzip.BadGzipFile, json.JSONDecodeError) as error:
        raise TerrainOverlapError(f"cannot read terrain grid {header_path}: {error}") from error
    if hashlib.sha256(compressed).hexdigest() != header.get("data_gzip_sha256"):
        raise TerrainOverlapError(f"compressed checksum mismatch: {data_path}")
    if len(raw) != header.get("data_bytes") or hashlib.sha256(raw).hexdigest() != header.get("data_sha256"):
        raise TerrainOverlapError(f"uncompressed checksum mismatch: {data_path}")
    width, height = header.get("width"), header.get("height")
    if not isinstance(width, int) or not isinstance(height, int) or len(raw) != width * height * 4:
        raise TerrainOverlapError(f"terrain dimensions do not match binary payload: {header_path}")
    values = np.frombuffer(raw, dtype="<f4").reshape((height, width))
    for key in ("origin_east", "origin_north", "spacing_east", "spacing_north", "anchor_elevation_metres"):
        value = header.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise TerrainOverlapError(f"{header_path} is missing finite {key}")
    preview_frame = header.get("preview_frame")
    if not isinstance(preview_frame, dict):
        raise TerrainOverlapError(f"{header_path} is missing its projected preview frame")
    for key in ("anchor_easting", "anchor_northing"):
        value = preview_frame.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise TerrainOverlapError(f"{header_path} is missing finite preview_frame.{key}")
    if header["spacing_east"] <= 0 or header["spacing_north"] <= 0:
        raise TerrainOverlapError(f"{header_path} has invalid sample spacing")
    if header.get("coordinate_reference", {}).get("horizontal") != "EPSG:6344":
        raise TerrainOverlapError(f"{header_path} is not in EPSG:6344")
    return header, values


def compare_grids(citywide_header: dict, citywide: np.ndarray, downtown_header: dict, downtown: np.ndarray) -> dict:
    for key in ("anchor_easting", "anchor_northing"):
        city_anchor = citywide_header["preview_frame"][key]
        downtown_anchor = downtown_header["preview_frame"][key]
        if abs(float(city_anchor) - float(downtown_anchor)) > 0.01:
            raise TerrainOverlapError(f"terrain grids use different projected preview anchors ({key})")
    city_vertical = citywide_header.get("coordinate_reference", {}).get("vertical")
    downtown_vertical = downtown_header.get("coordinate_reference", {}).get("vertical")
    if not city_vertical or city_vertical != downtown_vertical:
        raise TerrainOverlapError("terrain grids use different or unspecified vertical coordinate systems")
    rows, cols = np.indices(downtown.shape, dtype=np.float64)
    east = downtown_header["origin_east"] + cols * downtown_header["spacing_east"]
    north = downtown_header["origin_north"] - rows * downtown_header["spacing_north"]
    city_col = (east - citywide_header["origin_east"]) / citywide_header["spacing_east"]
    city_row = (citywide_header["origin_north"] - north) / citywide_header["spacing_north"]

    in_bounds = (
        (city_col >= 0) & (city_row >= 0)
        & (city_col <= citywide.shape[1] - 1)
        & (city_row <= citywide.shape[0] - 1)
    )
    valid = in_bounds & np.isfinite(downtown)
    if not valid.any():
        raise TerrainOverlapError("the two terrain grids have no overlapping valid samples")

    x = np.clip(city_col[valid], 0, citywide.shape[1] - 1)
    y = np.clip(city_row[valid], 0, citywide.shape[0] - 1)
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    x1 = np.minimum(x0 + 1, citywide.shape[1] - 1)
    y1 = np.minimum(y0 + 1, citywide.shape[0] - 1)
    fx, fy = x - x0, y - y0
    a, b = citywide[y0, x0], citywide[y0, x1]
    c, d = citywide[y1, x0], citywide[y1, x1]
    samples_valid = np.isfinite(a) & np.isfinite(b) & np.isfinite(c) & np.isfinite(d)
    if not samples_valid.any():
        raise TerrainOverlapError("the overlapping citywide samples are all NoData")

    # Match the runtime terrain mesh: each cell is split from top-right to
    # bottom-left, so use barycentric interpolation on the same two triangles
    # rather than bilinear interpolation over a different mathematical surface.
    first_triangle = fx + fy <= 1.0
    city_relative_grid = np.where(
        first_triangle,
        a * (1 - fx - fy) + b * fx + c * fy,
        b * (1 - fy) + c * (1 - fx) + d * (fx + fy - 1),
    )
    city_relative = city_relative_grid[samples_valid]
    downtown_relative = downtown[valid][samples_valid].astype(np.float64)
    city_absolute = city_relative.astype(np.float64) + citywide_header["anchor_elevation_metres"]
    downtown_absolute = downtown_relative + downtown_header["anchor_elevation_metres"]
    differences = city_absolute - downtown_absolute
    absolute = np.abs(differences)

    # Quantify agreement where the high-resolution downtown overlay meets
    # NoData. This is the actual transition boundary where a coarse-base seam
    # could become visible; interior outliers are normally hidden by the overlay.
    overlap_valid = np.zeros(downtown.shape, dtype=bool)
    valid_rows, valid_cols = np.where(valid)
    overlap_valid[valid_rows[samples_valid], valid_cols[samples_valid]] = True
    padded = np.pad(overlap_valid, 1, mode="constant", constant_values=False)
    surrounded = (
        padded[:-2, 1:-1] & padded[2:, 1:-1]
        & padded[1:-1, :-2] & padded[1:-1, 2:]
    )
    boundary_mask = overlap_valid & ~surrounded
    difference_grid = np.full(downtown.shape, np.nan, dtype=np.float64)
    difference_grid[valid_rows[samples_valid], valid_cols[samples_valid]] = differences
    boundary_differences = difference_grid[boundary_mask]
    boundary_absolute = np.abs(boundary_differences)
    # Keep the maximum residual traceable to a projected location and to both
    # source grids. Summary statistics alone can hide a localized visible defect.
    worst_index = int(np.argmax(absolute))
    downtown_rows = rows[valid][samples_valid]
    downtown_cols = cols[valid][samples_valid]
    worst_row = int(downtown_rows[worst_index])
    worst_col = int(downtown_cols[worst_index])
    worst_city_col = float(city_col[valid][samples_valid][worst_index])
    worst_city_row = float(city_row[valid][samples_valid][worst_index])
    local_east = float(east[valid][samples_valid][worst_index])
    local_north = float(north[valid][samples_valid][worst_index])
    anchor_east = float(citywide_header["preview_frame"]["anchor_easting"])
    anchor_north = float(citywide_header["preview_frame"]["anchor_northing"])
    worst_sample = {
        "east_local_m": local_east,
        "north_local_m": local_north,
        "east_projected_m": anchor_east + local_east,
        "north_projected_m": anchor_north + local_north,
        "downtown_row": worst_row,
        "downtown_column": worst_col,
        "citywide_row_fractional": worst_city_row,
        "citywide_column_fractional": worst_city_col,
        "citywide_absolute_elevation_m": float(city_absolute[worst_index]),
        "downtown_absolute_elevation_m": float(downtown_absolute[worst_index]),
        "signed_difference_m": float(differences[worst_index]),
        "absolute_difference_m": float(absolute[worst_index]),
    }
    return {
        "sample_count": int(differences.size),
        "downtown_valid_sample_count": int(np.isfinite(downtown).sum()),
        "downtown_overlap_coverage_percent": round(100 * differences.size / max(1, int(np.isfinite(downtown).sum())), 3),
        "citywide_anchor_elevation_metres": citywide_header["anchor_elevation_metres"],
        "downtown_anchor_elevation_metres": downtown_header["anchor_elevation_metres"],
        "anchor_elevation_difference_metres": citywide_header["anchor_elevation_metres"] - downtown_header["anchor_elevation_metres"],
        "difference_definition": "citywide absolute NAVD88 elevation minus downtown absolute NAVD88 elevation; both relative grids restored using their own recorded anchor elevations",
        "bias_mean_metres": float(np.mean(differences)),
        "bias_median_metres": float(np.median(differences)),
        "rmse_metres": float(np.sqrt(np.mean(differences ** 2))),
        "mae_metres": float(np.mean(absolute)),
        "absolute_difference_p95_metres": float(np.percentile(absolute, 95)),
        "absolute_difference_p99_metres": float(np.percentile(absolute, 99)),
        "absolute_difference_max_metres": float(np.max(absolute)),
        "downtown_overlap_boundary_sample_count": int(boundary_differences.size),
        "boundary_bias_mean_metres": float(np.mean(boundary_differences)) if boundary_differences.size else None,
        "boundary_rmse_metres": float(np.sqrt(np.mean(boundary_differences ** 2))) if boundary_differences.size else None,
        "boundary_absolute_difference_p95_metres": float(np.percentile(boundary_absolute, 95)) if boundary_absolute.size else None,
        "boundary_absolute_difference_max_metres": float(np.max(boundary_absolute)) if boundary_absolute.size else None,
        "citywide_sample_interpolation": "piecewise_linear_on_runtime_top_right_to_bottom_left_triangle_diagonal",
        "worst_absolute_difference_sample": worst_sample,
        "difference_min_metres": float(np.min(differences)),
        "difference_max_metres": float(np.max(differences)),
        "citywide_spacing_east_m": citywide_header["spacing_east"],
        "citywide_spacing_north_m": citywide_header["spacing_north"],
        "downtown_spacing_east_m": downtown_header["spacing_east"],
        "downtown_spacing_north_m": downtown_header["spacing_north"],
        "citywide_vertical_datums_reported": citywide_header.get("source", {}).get("vertical_datums", []),
        "downtown_vertical_crs": downtown_header.get("coordinate_reference", {}).get("vertical"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--citywide-dir", type=Path, required=True)
    parser.add_argument("--downtown-data-dir", type=Path, default=Path("public/data"))
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    manifest = json.loads((args.downtown_data_dir / "map-manifest.json").read_text(encoding="utf-8"))
    terrain_header_asset = manifest["assets"]["terrain_header"]
    terrain_data_asset = manifest["assets"]["terrain_data"]
    header_path = args.downtown_data_dir / terrain_header_asset["file"]
    data_path = args.downtown_data_dir / terrain_data_asset["file"]
    if hashlib.sha256(header_path.read_bytes()).hexdigest() != terrain_header_asset["sha256"]:
        raise TerrainOverlapError("downtown terrain header manifest checksum mismatch")
    if hashlib.sha256(data_path.read_bytes()).hexdigest() != terrain_data_asset["sha256"]:
        raise TerrainOverlapError("downtown terrain compressed manifest checksum mismatch")

    city_header, city_values = _load_grid(
        args.citywide_dir / "terrain-citywide.json",
        args.citywide_dir / "terrain-citywide.bin.gz",
    )
    downtown_header, downtown_values = _load_grid(header_path, data_path)
    report = compare_grids(city_header, city_values, downtown_header, downtown_values)
    report["citywide_grid"] = str(args.citywide_dir)
    report["downtown_grid"] = str(header_path)
    report["limitations"] = [
        "The downtown 2017 surface is a higher-resolution comparison reference, not independent survey truth.",
        "The citywide USGS mosaic is resampled and may combine source DEMs; catalog candidates are not per-pixel source attribution.",
        "The reported statistics describe overlap agreement only and do not establish absolute vertical accuracy.",
    ]
    if report["sample_count"] < 10000:
        raise TerrainOverlapError("terrain overlap comparison has fewer than 10,000 valid samples")
    output = args.output or (args.citywide_dir / "downtown-overlap-qa.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
