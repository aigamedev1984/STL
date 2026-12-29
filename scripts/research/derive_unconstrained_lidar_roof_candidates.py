#!/usr/bin/env python3
"""Derive research-only roof-surface candidates from unclassified LiDAR returns.

Class-1 points remain unclassified. This proposes elevated planar surface
clusters; it does not assert that any cluster is a building or footprint.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.ndimage import binary_closing, distance_transform_edt, label
from shapely.geometry import box, mapping
from shapely.ops import unary_union


def fit_plane_ransac(points: np.ndarray, threshold_m: float = 0.35, iterations: int = 60, seed: int = 42) -> tuple[float, float]:
    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 6:
        return 0.0, float("inf")
    rng = np.random.default_rng(seed)
    best = None
    best_count = 0
    for _ in range(iterations):
        sample = points[rng.choice(len(points), 3, replace=False)]
        normal = np.cross(sample[1] - sample[0], sample[2] - sample[0])
        if abs(float(normal[2])) < 1e-8:
            continue
        a, b = -normal[0] / normal[2], -normal[1] / normal[2]
        c = sample[0, 2] - a * sample[0, 0] - b * sample[0, 1]
        residual = np.abs(points[:, 2] - (a * points[:, 0] + b * points[:, 1] + c))
        inliers = residual <= threshold_m
        count = int(inliers.sum())
        if count > best_count:
            best_count, best = count, inliers
    if best is None:
        return 0.0, float("inf")
    inliers = points[best]
    design = np.column_stack((inliers[:, 0], inliers[:, 1], np.ones(len(inliers))))
    coefficients, *_ = np.linalg.lstsq(design, inliers[:, 2], rcond=None)
    residual = inliers[:, 2] - design @ coefficients
    return best_count / len(points), float(np.sqrt(np.mean(residual * residual)))


def _flag(chunk, name: str) -> np.ndarray:
    try:
        return np.asarray(getattr(chunk, name), dtype=bool)
    except (AttributeError, ValueError):
        return np.zeros(len(chunk), dtype=bool)


def read_lidar_tile(path: Path, resolution_m: float = 1.0) -> dict:
    import laspy

    with laspy.open(path) as reader:
        header = reader.header
        min_x, min_y, _ = map(float, header.mins)
        max_x, max_y, _ = map(float, header.maxs)
        width = max(1, int(math.ceil((max_x - min_x) / resolution_m)))
        height = max(1, int(math.ceil((max_y - min_y) / resolution_m)))
        size = width * height
        ground_sum = np.zeros(size, dtype=np.float64)
        ground_count = np.zeros(size, dtype=np.uint32)
        xs, ys, zs, cells = [], [], [], []
        class_counts = Counter()
        total = 0

        for chunk in reader.chunk_iterator(1_000_000):
            total += len(chunk)
            classification = np.asarray(chunk.classification, dtype=np.uint8)
            codes, counts = np.unique(classification, return_counts=True)
            class_counts.update({int(code): int(count) for code, count in zip(codes, counts)})
            x, y, z = map(lambda v: np.asarray(v, dtype=np.float64), (chunk.x, chunk.y, chunk.z))
            col = np.floor((x - min_x) / resolution_m).astype(np.int64)
            row = np.floor((max_y - y) / resolution_m).astype(np.int64)
            inside = (col >= 0) & (col < width) & (row >= 0) & (row < height)
            cell = row * width + col
            ground = inside & (classification == 2) & ~_flag(chunk, "withheld")
            if ground.any():
                ground_sum += np.bincount(cell[ground], weights=z[ground], minlength=size)
                ground_count += np.bincount(cell[ground], minlength=size).astype(np.uint32)

            try:
                first = (np.asarray(chunk.return_number) == 1) | (np.asarray(chunk.number_of_returns) == 1)
            except AttributeError:
                first = np.ones(len(chunk), dtype=bool)
            surface = (
                inside & (classification == 1) & first
                & ~_flag(chunk, "withheld") & ~_flag(chunk, "synthetic") & ~_flag(chunk, "overlap")
            )
            if surface.any():
                xs.append(x[surface].astype(np.float32))
                ys.append(y[surface].astype(np.float32))
                zs.append(z[surface].astype(np.float32))
                cells.append(cell[surface].astype(np.int64))

    if not ground_count.any():
        raise ValueError("No class-2 ground points are available for a local ground model.")
    return {
        "bounds": (min_x, min_y, max_x, max_y),
        "width": width, "height": height, "resolution_m": resolution_m,
        "ground_sum": ground_sum, "ground_count": ground_count,
        "x": np.concatenate(xs) if xs else np.array([], dtype=np.float32),
        "y": np.concatenate(ys) if ys else np.array([], dtype=np.float32),
        "z": np.concatenate(zs) if zs else np.array([], dtype=np.float32),
        "cells": np.concatenate(cells) if cells else np.array([], dtype=np.int64),
        "point_count": total, "classification_counts": dict(class_counts),
        "horizontal_crs": str(header.parse_crs()) if header.parse_crs() else None,
    }


def extract_candidates(tile: dict, tile_id: str, min_area_m2: float = 8.0, max_area_m2: float = 500.0) -> list[dict]:
    width, height = tile["width"], tile["height"]
    res = tile["resolution_m"]
    min_x, min_y, max_x, max_y = tile["bounds"]
    ground_count = tile["ground_count"].reshape(height, width)
    ground_sum = tile["ground_sum"].reshape(height, width)
    valid_ground = ground_count > 0
    ground = np.zeros((height, width), dtype=np.float32)
    ground[valid_ground] = (ground_sum[valid_ground] / ground_count[valid_ground]).astype(np.float32)
    distance, nearest = distance_transform_edt(~valid_ground, return_indices=True)
    ground = ground[tuple(nearest)]
    ground_valid = distance <= 3.0

    x, y, z, cells = tile["x"].astype(float), tile["y"].astype(float), tile["z"].astype(float), tile["cells"]
    if len(cells) == 0:
        return []
    rows, cols = cells // width, cells % width
    hag = z - ground[rows, cols]
    keep = ground_valid[rows, cols] & (hag >= 2.5) & (hag <= 35.0)
    x, y, z, hag, cells, rows, cols = x[keep], y[keep], z[keep], hag[keep], cells[keep], rows[keep], cols[keep]
    if not len(cells):
        return []

    size = width * height
    count = np.bincount(cells, minlength=size).reshape(height, width)
    total = np.bincount(cells, weights=hag, minlength=size).reshape(height, width)
    total2 = np.bincount(cells, weights=hag * hag, minlength=size).reshape(height, width)
    mean = np.divide(total, count, out=np.zeros_like(total), where=count > 0)
    variance = np.divide(total2, count, out=np.zeros_like(total2), where=count > 0) - mean * mean
    std = np.sqrt(np.maximum(variance, 0))
    mask = (count >= 2) & (mean >= 2.5) & (mean <= 35.0) & (std <= 1.0)
    if not mask.any():
        return []
    mask = binary_closing(mask, structure=np.ones((3, 3), dtype=bool), iterations=1)
    labels, number = label(mask, structure=np.ones((3, 3), dtype=np.uint8))

    output = []
    for component in range(1, number + 1):
        rr, cc = np.where(labels == component)
        area = len(rr) * res * res
        if area < min_area_m2 or area > max_area_m2:
            continue
        min_row, max_row = int(rr.min()), int(rr.max())
        min_col, max_col = int(cc.min()), int(cc.max())
        bw, bh = (max_col - min_col + 1) * res, (max_row - min_row + 1) * res
        aspect = max(bw, bh) / max(0.001, min(bw, bh))
        if aspect > 6.0:
            continue
        point_mask = labels[rows, cols] == component
        points = np.column_stack((x[point_mask], y[point_mask], hag[point_mask]))
        if len(points) < 12:
            continue
        planar_ratio, plane_rmse = fit_plane_ransac(points, seed=42 + component)
        if planar_ratio < 0.35 or not math.isfinite(plane_rmse) or plane_rmse > 0.6:
            continue
        heights = hag[point_mask]
        density = len(points) / area
        density_score = min(1.0, density / 3.6)
        score = 0.50 * planar_ratio + 0.30 * math.exp(-plane_rmse / 0.5) + 0.20 * density_score
        band = "high" if score >= 0.78 else "medium" if score >= 0.60 else "low"
        cells_geometry = []
        for row, col in zip(rr, cc):
            left, top = min_x + int(col) * res, max_y - int(row) * res
            cells_geometry.append(box(left, top - res, left + res, top))
        polygon = unary_union(cells_geometry).buffer(0)
        if polygon.is_empty or polygon.area <= 0:
            continue
        output.append({
            "type": "Feature",
            "id": "{}-roof-{:05d}".format(tile_id, component),
            "geometry": mapping(polygon),
            "properties": {
                "candidate_type": "elevated_planar_roof_surface_cluster",
                "status": "research-candidate-not-approved-building-footprint",
                "source": "USGS 2017 St. Louis QL2 LiDAR",
                "source_license": "Public domain (USGS 3DEP)",
                "source_tile": tile_id,
                "crs": "EPSG:6344",
                "grid_resolution_m": res,
                "area_m2": round(float(polygon.area), 2),
                "bbox_width_m": round(bw, 2),
                "bbox_height_m": round(bh, 2),
                "aspect_ratio": round(aspect, 3),
                "point_count": int(len(points)),
                "point_density_per_m2": round(density, 3),
                "median_height_above_ground_m": round(float(np.median(heights)), 2),
                "p95_height_above_ground_m": round(float(np.percentile(heights, 95)), 2),
                "median_ground_elevation_navd88_m": round(float(np.median(z[point_mask] - heights)), 2),
                "planar_inlier_ratio": round(float(planar_ratio), 3),
                "plane_rmse_m": round(float(plane_rmse), 3),
                "heuristic_score": round(float(score), 3),
                "heuristic_band": band,
                "geometry_note": "1 m elevated surface envelope; refine against 15 cm aerial imagery before any footprint acceptance.",
            },
        })
    return output


def process_tile(path: Path, output_dir: Path, resolution_m: float = 1.0) -> dict:
    tile = read_lidar_tile(path, resolution_m)
    features = extract_candidates(tile, path.stem)
    output_dir.mkdir(parents=True, exist_ok=True)
    asset = output_dir / (path.stem + "-roof-surface-candidates.geojsonl.gz")
    with asset.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=9) as compressed:
            for feature in sorted(features, key=lambda item: item["id"]):
                compressed.write((json.dumps(feature, sort_keys=True, separators=(",", ":")) + "\n").encode())
    summary = {
        "schema_version": "1.0.0",
        "package_type": "STLLidarRoofSurfaceCandidateLayer",
        "status": "research-only-not-approved-building-footprints",
        "source": "USGS 2017 St. Louis QL2 LiDAR",
        "source_license": "Public domain (USGS 3DEP)",
        "source_tile": path.stem,
        "horizontal_crs": tile["horizontal_crs"] or "EPSG:6344 (from VPC work unit)",
        "vertical_datum": "NAVD88; Geoid12B (from 2017 VPC work unit)",
        "grid_resolution_m": resolution_m,
        "point_count": tile["point_count"],
        "classification_counts": tile["classification_counts"],
        "roof_surface_candidate_count": len(features),
        "heuristic_band_counts": dict(Counter(item["properties"]["heuristic_band"] for item in features)),
        "asset": {
            "path": asset.name,
            "sha256": hashlib.sha256(asset.read_bytes()).hexdigest(),
            "bytes": asset.stat().st_size,
        },
        "method": {
            "ground_model": "mean class-2 elevation per 1 m cell; nearest valid fill up to 3 m",
            "surface_returns": "class-1 unclassified first returns; withheld/synthetic/overlap excluded",
            "height_filter_m": [2.5, 35.0],
            "cell_filter": "at least two returns per 1 m cell and within-cell height standard deviation <= 1 m",
            "component_filter": "8-connectivity after one 3x3 closing; 8–500 m2; aspect ratio <= 6; at least 12 points",
            "planarity_filter": "deterministic RANSAC; at least 0.35 inlier ratio and <= 0.6 m RMSE",
            "geometry": "union of 1 m cells; roof-surface envelope, not a building footprint",
        },
        "limitations": [
            "Class-1 returns are unclassified, not building-classified; tree canopies, bridges, vehicles, and other elevated surfaces can remain.",
            "This is a conservative surface-cluster proposal, not a validated roof classifier.",
            "Gabled/complex roofs can split or be rejected; attached homes can merge into one component.",
            "One-metre rasterization cannot resolve eaves, dormers, small appendages, or exact footprint edges.",
            "All features require aerial imagery, topology, and identity review before adoption.",
        ],
    }
    (output_dir / (path.stem + "-summary.json")).write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resolution-m", type=float, default=1.0)
    args = parser.parse_args()
    files = sorted(args.input_dir.glob("*.laz"))
    if not files:
        raise SystemExit("No LAZ tiles found in input directory.")
    results = [process_tile(path, args.output_dir, args.resolution_m) for path in files]
    print(json.dumps({"tile_count": len(results), "summaries": results}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
