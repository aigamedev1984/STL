"""Run the Stage 4 conformance pipeline on real checked-in St. Louis preview roads.

The sample uses OSM-attributed preview centerlines and the exact checked-in
terrain Float32 grid. It constructs small rectangular road-segment fixtures
with a fixed 3 m width solely to exercise the draping pipeline; this is not a
claim that those widths are authoritative source geometry.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import struct
from pathlib import Path
from typing import Any

from scripts.research.terrain_facet_conformance import TerrainGrid, conform_triangle_with_coverage
from scripts.research.validate_terrain_conformance import (
    normalize_float32_nodata,
    validate_conformed_triangles,
)
from scripts.research.validate_terrain_road_frame import validate_local_frame_contract

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "public" / "data"
TERRAIN_HEADER = DATA / "terrain-preview.ce4b89f810288e4f.json"
TERRAIN_BINARY = DATA / "terrain-preview.ba6440a1f7da193e.bin.gz"
ROADS_FILE = DATA / "roads-preview.454906977271a998.json"
ROAD_HALF_WIDTH_M = 1.5
MAX_SEGMENTS = 128


def _load_terrain() -> TerrainGrid:
    header = json.loads(TERRAIN_HEADER.read_text(encoding="utf-8"))
    compressed = TERRAIN_BINARY.read_bytes()
    if hashlib.sha256(compressed).hexdigest() != header["data_gzip_sha256"]:
        raise ValueError("terrain preview compressed checksum mismatch")
    raw = gzip.decompress(compressed)
    if len(raw) != header["data_bytes"]:
        raise ValueError("terrain preview byte count mismatch")
    if hashlib.sha256(raw).hexdigest() != header["data_sha256"]:
        raise ValueError("terrain preview uncompressed checksum mismatch")
    count = header["width"] * header["height"]
    values = struct.unpack(f"<{count}f", raw)
    elevations = normalize_float32_nodata(values)
    if sum(value is None for value in elevations) != header["no_data_count"]:
        raise ValueError("terrain preview NoData count mismatch")
    return TerrainGrid(
        width=header["width"],
        height=header["height"],
        origin_east=header["origin_east"],
        origin_north=header["origin_north"],
        spacing_east=header["spacing_east"],
        spacing_north=header["spacing_north"],
        elevations=elevations,
    )


def _cell_range(points: list[tuple[float, float]], grid: TerrainGrid):
    cols = [(east - grid.origin_east) / grid.spacing_east for east, _ in points]
    rows = [(grid.origin_north - north) / grid.spacing_north for _, north in points]
    # Clamp the candidate-cell window to terrain bounds rather than rejecting
    # partially covered roads. The coverage API separately accounts for the
    # source footprint outside the terrain grid.
    c0 = max(0, math.floor(min(cols)))
    c1 = min(grid.width - 2, math.floor(max(cols)))
    r0 = max(0, math.floor(min(rows)))
    r1 = min(grid.height - 2, math.floor(max(rows)))
    if c0 > c1 or r0 > r1:
        return None
    return c0, c1, r0, r1


def _all_cells_valid(cell_range, grid: TerrainGrid) -> bool:
    c0, c1, r0, r1 = cell_range
    for row in range(r0, r1 + 1):
        for col in range(c0, c1 + 1):
            if any(grid.elevations[index] is None for index in (
                row * grid.width + col,
                row * grid.width + col + 1,
                (row + 1) * grid.width + col,
                (row + 1) * grid.width + col + 1,
            )):
                return False
    return True


def _road_rectangle(a: list[float], b: list[float]):
    east_a, north_a = float(a[0]), float(a[1])
    east_b, north_b = float(b[0]), float(b[1])
    dx, dn = east_b - east_a, north_b - north_a
    length = math.hypot(dx, dn)
    if not 1.0 <= length <= 15.0:
        return None
    normal_east, normal_north = dn / length, -dx / length
    half = ROAD_HALF_WIDTH_M
    left_a = (east_a + normal_east * half, north_a + normal_north * half)
    right_a = (east_a - normal_east * half, north_a - normal_north * half)
    left_b = (east_b + normal_east * half, north_b + normal_north * half)
    right_b = (east_b - normal_east * half, north_b - normal_north * half)
    return left_a, right_a, left_b, right_b


def build_real_preview_sample(max_segments: int = MAX_SEGMENTS) -> dict[str, Any]:
    if max_segments < 1:
        raise ValueError("max_segments must be positive")
    grid = _load_terrain()
    terrain_header = json.loads(TERRAIN_HEADER.read_text(encoding="utf-8"))
    roads = json.loads(ROADS_FILE.read_text(encoding="utf-8"))
    frame_report = validate_local_frame_contract(roads, terrain_header)
    candidates = []
    for feature in sorted(roads["features"], key=lambda item: item["id"]):
        if not any(source.get("provider") == "osm" for source in feature.get("sources", [])):
            continue
        geometry = feature.get("geometry", {})
        if geometry.get("type") == "LineString":
            paths = [geometry.get("coordinates", [])]
        elif geometry.get("type") == "MultiLineString":
            paths = geometry.get("coordinates", [])
        else:
            continue
        for path in paths:
            for a, b in zip(path, path[1:]):
                rectangle = _road_rectangle(a, b)
                if rectangle is None:
                    continue
                bounds = _cell_range(list(rectangle), grid)
                if bounds is None:
                    continue
                candidates.append((feature["id"], rectangle))
                if len(candidates) >= max_segments:
                    break
            if len(candidates) >= max_segments:
                break
        if len(candidates) >= max_segments:
            break

    source_area = 0.0
    emitted_area = 0.0
    no_data_area = 0.0
    outside_grid_area = 0.0
    area_balance_error = 0.0
    emitted_triangles = []
    source_segment_count = 0
    for _, (left_a, right_a, left_b, right_b) in candidates:
        source_triangles = (
            (left_a, right_a, left_b),
            (left_b, right_a, right_b),
        )
        for source in source_triangles:
            source_area += abs(
                (source[1][0] - source[0][0]) * (source[2][1] - source[0][1])
                - (source[1][1] - source[0][1]) * (source[2][0] - source[0][0])
            ) * 0.5
            conformed, coverage = conform_triangle_with_coverage(
                source, grid, clearance=0.30
            )
            emitted_triangles.extend(conformed)
            emitted_area += coverage.emitted_area_m2
            no_data_area += coverage.no_data_area_m2
            outside_grid_area += coverage.outside_grid_area_m2
            area_balance_error += coverage.area_balance_error_m2
        source_segment_count += 1

    if source_segment_count == 0 or not emitted_triangles:
        raise AssertionError("no valid OSM road segments intersect the terrain preview")
    report = validate_conformed_triangles(emitted_triangles, grid, clearance=0.30)
    independently_measured_area = report.horizontal_area_m2
    if abs(independently_measured_area - emitted_area) > max(1e-8, emitted_area * 1e-9):
        raise AssertionError("independent validator disagrees with compiler emitted area")
    coverage_ratio = emitted_area / source_area
    accounted_area = emitted_area + no_data_area + outside_grid_area
    if abs(source_area - accounted_area) > max(1e-8, source_area * 1e-9):
        raise AssertionError(
            f"road area accounting failed: source={source_area:.12f}, "
            f"accounted={accounted_area:.12f}"
        )
    if area_balance_error > max(1e-8, source_area * 1e-9):
        raise AssertionError("per-triangle road area balance exceeds tolerance")
    return {
        "status": "passed",
        "source": "checked-in OSM-attributed St. Louis road preview",
        "terrain": "checked-in 2017 MSDIS/USGS Float32 preview grid",
        "coordinate_frame_validation": frame_report,
        "road_segment_count": source_segment_count,
        "source_triangle_count": source_segment_count * 2,
        "emitted_triangle_count": report.triangle_count,
        "source_area_m2": source_area,
        "emitted_area_m2": emitted_area,
        "no_data_omitted_area_m2": no_data_area,
        "outside_grid_omitted_area_m2": outside_grid_area,
        "accounted_area_m2": accounted_area,
        "area_balance_error_m2": area_balance_error,
        "coverage_ratio": coverage_ratio,
        "max_vertical_residual_m": report.max_vertical_residual_m,
        "p95_vertical_residual_m": report.p95_vertical_residual_m,
        "p99_vertical_residual_m": report.p99_vertical_residual_m,
    }


if __name__ == "__main__":
    print(json.dumps(build_real_preview_sample(), sort_keys=True, indent=2))
