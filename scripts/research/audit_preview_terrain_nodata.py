#!/usr/bin/env python3
"""Spatially audit NoData regions in the checked-in downtown terrain preview.

This is diagnostic only: it does not interpolate, fill, or alter terrain data.
It reports connected mask regions and samples preview road centerlines against
those regions so source coverage gaps can be distinguished from edge clipping.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import struct
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "public" / "data"
DEFAULT_HEADER = DATA / "terrain-preview.ce4b89f810288e4f.json"
DEFAULT_BINARY = DATA / "terrain-preview.ba6440a1f7da193e.bin.gz"
DEFAULT_ROADS = DATA / "roads-preview.454906977271a998.json"


def connected_components(mask: list[bool], width: int, height: int) -> list[dict[str, Any]]:
    """Return 8-connected true-mask components, largest first."""
    if width < 1 or height < 1 or len(mask) != width * height:
        raise ValueError("mask dimensions are invalid")
    visited = bytearray(width * height)
    components: list[dict[str, Any]] = []
    for start, is_masked in enumerate(mask):
        if not is_masked or visited[start]:
            continue
        visited[start] = 1
        queue = [start]
        head = 0
        min_col = max_col = start % width
        min_row = max_row = start // width
        sum_col = sum_row = 0
        edge = False
        while head < len(queue):
            index = queue[head]
            head += 1
            row, col = divmod(index, width)
            sum_col += col
            sum_row += row
            min_col, max_col = min(min_col, col), max(max_col, col)
            min_row, max_row = min(min_row, row), max(max_row, row)
            edge = edge or row == 0 or col == 0 or row == height - 1 or col == width - 1
            for dr in (-1, 0, 1):
                nr = row + dr
                if nr < 0 or nr >= height:
                    continue
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    nc = col + dc
                    if nc < 0 or nc >= width:
                        continue
                    neighbor = nr * width + nc
                    if mask[neighbor] and not visited[neighbor]:
                        visited[neighbor] = 1
                        queue.append(neighbor)
        count = len(queue)
        components.append({
            "pixel_count": count,
            "row_min": min_row, "row_max": max_row,
            "col_min": min_col, "col_max": max_col,
            "centroid_row": sum_row / count,
            "centroid_col": sum_col / count,
            "touches_grid_edge": edge,
        })
    components.sort(key=lambda item: (-item["pixel_count"], item["row_min"], item["col_min"]))
    return components


def _sample_roads(roads: dict[str, Any], mask: list[bool], header: dict[str, Any]) -> dict[str, Any]:
    width, height = int(header["width"]), int(header["height"])
    east0, north0 = float(header["origin_east"]), float(header["origin_north"])
    dx, dy = float(header["spacing_east"]), float(header["spacing_north"])
    step = min(dx, dy) * 0.5
    inside = nodata = outside = 0
    affected: list[dict[str, Any]] = []
    by_class: Counter[str] = Counter()
    for feature in roads.get("features", []):
        geometry = feature.get("geometry") or {}
        if geometry.get("type") != "LineString":
            continue
        coords = geometry.get("coordinates") or []
        hit_count = 0
        hit_easts: list[float] = []
        hit_norths: list[float] = []
        for first, second in zip(coords, coords[1:]):
            x0, y0 = map(float, first[:2])
            x1, y1 = map(float, second[:2])
            length = math.hypot(x1 - x0, y1 - y0)
            count = max(1, math.ceil(length / step))
            for sample in range(count + 1):
                fraction = sample / count
                east = x0 + (x1 - x0) * fraction
                north = y0 + (y1 - y0) * fraction
                col = round((east - east0) / dx)
                row = round((north0 - north) / dy)
                if col < 0 or col >= width or row < 0 or row >= height:
                    outside += 1
                    continue
                inside += 1
                if mask[row * width + col]:
                    nodata += 1
                    hit_count += 1
                    hit_easts.append(east)
                    hit_norths.append(north)
        if hit_count:
            road_class = str(feature.get("road_class") or "unknown")
            sources = [
                {
                    key: source.get(key)
                    for key in ("provider", "dataset", "record_id", "resource", "version", "license")
                    if source.get(key) is not None
                }
                for source in feature.get("sources", [])
                if isinstance(source, dict)
            ]
            affected.append({
                "id": str(feature.get("id", "unknown")),
                "name": feature.get("name"),
                "road_class": road_class,
                "road_subclass": feature.get("road_subclass"),
                "nodata_sample_count": hit_count,
                "hit_bounds_local_m": {
                    "east_min": min(hit_easts), "east_max": max(hit_easts),
                    "north_min": min(hit_norths), "north_max": max(hit_norths),
                },
                "sources": sources,
            })
            by_class[road_class] += 1
    affected.sort(key=lambda item: (-item["nodata_sample_count"], item["id"]))
    return {
        "sampling_interval_m_max": step,
        "sampled_points_inside_grid": inside,
        "sampled_points_outside_grid": outside,
        "sampled_centerline_points_on_nodata": nodata,
        "features_with_centerline_samples_on_nodata": len(affected),
        "affected_feature_counts_by_road_class": dict(sorted(by_class.items())),
        "affected_features": affected,
        "limitation": "Centerline sampling only; this is not a buffered road-footprint area measurement.",
    }

def audit(header_path: Path, binary_path: Path, roads_path: Path) -> dict[str, Any]:
    header = json.loads(header_path.read_text(encoding="utf-8"))
    compressed = binary_path.read_bytes()
    if hashlib.sha256(compressed).hexdigest() != header["data_gzip_sha256"]:
        raise ValueError("terrain compressed checksum mismatch")
    raw = gzip.decompress(compressed)
    if len(raw) != int(header["data_bytes"]):
        raise ValueError("terrain uncompressed byte count mismatch")
    if hashlib.sha256(raw).hexdigest() != header["data_sha256"]:
        raise ValueError("terrain uncompressed checksum mismatch")
    width, height = int(header["width"]), int(header["height"])
    if len(raw) != width * height * 4:
        raise ValueError("terrain dimensions do not match Float32 payload")
    values = struct.unpack(f"<{width * height}f", raw)
    mask = [not math.isfinite(value) for value in values]
    no_data_count = sum(mask)
    if no_data_count != int(header["no_data_count"]):
        raise ValueError("terrain NoData count does not match header")
    components = connected_components(mask, width, height)
    dx, dy = float(header["spacing_east"]), float(header["spacing_north"])
    east0, north0 = float(header["origin_east"]), float(header["origin_north"])
    anchor = header.get("preview_frame", {})
    anchor_e, anchor_n = anchor.get("anchor_easting"), anchor.get("anchor_northing")
    for component in components:
        component["bounds_local_m"] = {
            "east_min": east0 + component["col_min"] * dx - dx / 2,
            "east_max": east0 + component["col_max"] * dx + dx / 2,
            "north_max": north0 - component["row_min"] * dy + dy / 2,
            "north_min": north0 - component["row_max"] * dy - dy / 2,
        }
        component["centroid_local_m"] = {
            "east": east0 + component["centroid_col"] * dx,
            "north": north0 - component["centroid_row"] * dy,
        }
        if isinstance(anchor_e, (int, float)) and isinstance(anchor_n, (int, float)):
            component["centroid_absolute_epsg6344_m"] = {
                "easting": anchor_e + component["centroid_local_m"]["east"],
                "northing": anchor_n + component["centroid_local_m"]["north"],
            }
    roads = json.loads(roads_path.read_text(encoding="utf-8"))
    band_counts = []
    for band in range(4):
        row_start, row_end = band * height // 4, (band + 1) * height // 4
        count = sum(mask[row * width:(row + 1) * width].count(True) for row in range(row_start, row_end))
        band_counts.append({"row_start": row_start, "row_end_exclusive": row_end, "nodata_pixels": count})
    column_bands = []
    for band in range(4):
        col_start, col_end = band * width // 4, (band + 1) * width // 4
        count = sum(1 for row in range(height) for col in range(col_start, col_end) if mask[row * width + col])
        column_bands.append({"col_start": col_start, "col_end_exclusive": col_end, "nodata_pixels": count})
    return {
        "schema_version": "1.0.0",
        "status": "completed",
        "terrain": {
            "width": width, "height": height,
            "valid_pixel_count": width * height - no_data_count,
            "nodata_pixel_count": no_data_count,
            "nodata_fraction": no_data_count / (width * height),
            "spacing_east_m": dx, "spacing_north_m": dy,
            "data_gzip_sha256": header["data_gzip_sha256"],
            "component_count_8_connected": len(components),
            "edge_connected_component_count": sum(bool(c["touches_grid_edge"]) for c in components),
            "interior_component_count": sum(not c["touches_grid_edge"] for c in components),
            "largest_components": components[:25],
            "row_band_distribution": band_counts,
            "column_band_distribution": column_bands,
        },
        "road_centerline_intersection": _sample_roads(roads, mask, header),
        "interpretation": [
            "NoData clusters touching the raster edge may represent extent or source-coverage limits.",
            "Interior clusters may represent water, voids, or source mosaic gaps and require source attribution before recovery.",
            "No elevation values are inferred or modified by this audit.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--header", type=Path, default=DEFAULT_HEADER)
    parser.add_argument("--binary", type=Path, default=DEFAULT_BINARY)
    parser.add_argument("--roads", type=Path, default=DEFAULT_ROADS)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    report = audit(args.header, args.binary, args.roads)
    payload = json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
