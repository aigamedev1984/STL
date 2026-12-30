#!/usr/bin/env python3
"""Deterministic Stage 1 road-corridor geometry benchmark.

This is an offline research tool. It does not alter production road assets or
browser runtime code. Fixtures intentionally stress at-grade union and polygon
triangulation boundaries before any citywide compiler is attempted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import resource
import time
from pathlib import Path
from typing import Any

import shapely
from shapely import constrained_delaunay_triangles
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Polygon
from shapely.ops import triangulate, unary_union

BUFFER_QUAD_SEGS = 8
BUFFER_CAP_STYLE = 2  # flat: way endpoints meet through topology, not circular caps
BUFFER_JOIN_STYLE = 2  # mitre, bounded below by mitre_limit
MITRE_LIMIT = 2.0
AREA_EPSILON_M2 = 1e-8


def _polygon_parts(geometry: Any) -> list[Polygon]:
    if geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [geometry]
    if isinstance(geometry, (MultiPolygon, GeometryCollection)) or hasattr(geometry, "geoms"):
        result: list[Polygon] = []
        for part in geometry.geoms:
            result.extend(_polygon_parts(part))
        return result
    return []


def _triangle_parts(geometry: Any) -> list[Polygon]:
    return [part for part in _polygon_parts(geometry) if len(part.exterior.coords) == 4]


def _finite_geometry(geometry: Any) -> bool:
    return all(math.isfinite(value) for value in geometry.bounds)


def _canonical_hash(geometry: Any) -> str:
    normalized = shapely.normalize(geometry)
    return hashlib.sha256(normalized.wkb).hexdigest()


def _fixture_set() -> dict[str, list[tuple[LineString, float]]]:
    line = lambda points, width: (LineString(points), width)
    return {
        "four_way_cross": [
            line([(-30, 0), (30, 0)], 8), line([(0, -30), (0, 30)], 8),
        ],
        "t_junction": [
            line([(-25, 0), (25, 0)], 7), line([(0, 0), (0, 24)], 5),
        ],
        "acute_junction": [
            line([(-25, 0), (25, 0)], 7), line([(0, 0), (18, 7)], 5),
        ],
        "skewed_five_arm": [
            line([(-30, 0), (30, 0)], 8), line([(0, 0), (8, 27)], 5),
            line([(0, 0), (-17, 19)], 4), line([(0, 0), (12, -23)], 4),
        ],
        "curved_corridor": [
            line([(-30, 0), (-18, 2), (-8, 9), (2, 12), (15, 8), (30, 0)], 6),
            line([(0, 12), (0, 28)], 4),
        ],
        "closely_spaced_parallel": [
            line([(-30, -5), (30, -5)], 6),
            line([(-30, 5), (30, 5)], 6),
        ],
        "short_segment_cluster": [
            line([(-20, 0), (0, 0)], 5), line([(0, 0), (4, 3)], 4),
            line([(0, 0), (2, -7)], 4), line([(0, 0), (-3, 8)], 4),
        ],
    }


def _build_corridors(ways: list[tuple[LineString, float]]) -> list[Any]:
    corridors = []
    for centerline, width in ways:
        if not math.isfinite(width) or width <= 0:
            raise ValueError("corridor width must be finite and positive")
        corridor = centerline.buffer(
            width * 0.5,
            quad_segs=BUFFER_QUAD_SEGS,
            cap_style=BUFFER_CAP_STYLE,
            join_style=BUFFER_JOIN_STYLE,
            mitre_limit=MITRE_LIMIT,
        )
        if corridor.is_empty or not corridor.is_valid or not _finite_geometry(corridor):
            raise ValueError("buffer produced invalid or non-finite corridor")
        corridors.append(corridor)
    return corridors


def _triangulation_metrics(surface: Any, triangles: list[Polygon]) -> dict[str, Any]:
    surface_area = float(surface.area)
    triangle_area = sum(float(triangle.area) for triangle in triangles)
    outside_area = sum(float(triangle.difference(surface).area) for triangle in triangles)
    invalid_count = sum(not triangle.is_valid or not _finite_geometry(triangle) for triangle in triangles)
    return {
        "triangle_count": len(triangles),
        "surface_area_m2": round(surface_area, 8),
        "triangle_area_m2": round(triangle_area, 8),
        "absolute_area_error_m2": round(abs(triangle_area - surface_area), 8),
        "outside_area_m2": round(outside_area, 8),
        "invalid_triangle_count": invalid_count,
    }


def benchmark_fixture(name: str, ways: list[tuple[LineString, float]]) -> dict[str, Any]:
    started = time.perf_counter()
    corridors = _build_corridors(ways)
    buffered_at = time.perf_counter()
    surface = unary_union(corridors)
    union_at = time.perf_counter()
    if surface.is_empty or not surface.is_valid or not _finite_geometry(surface):
        raise ValueError(f"{name}: union produced invalid or non-finite geometry")

    iterative_started = time.perf_counter()
    iterative_surface = corridors[0]
    for corridor in corridors[1:]:
        iterative_surface = iterative_surface.union(corridor)
    iterative_finished = time.perf_counter()

    raw_overlap_area = 0.0
    for index, left in enumerate(corridors):
        for right in corridors[index + 1:]:
            raw_overlap_area += float(left.intersection(right).area)

    constrained = _triangle_parts(constrained_delaunay_triangles(surface))
    constrained_finished = time.perf_counter()
    unconstrained_candidates = triangulate(surface)
    unconstrained_inside = [triangle for triangle in unconstrained_candidates if surface.covers(triangle)]
    unconstrained_finished = time.perf_counter()

    repeated = unary_union(_build_corridors(ways))
    deterministic = _canonical_hash(surface) == _canonical_hash(repeated)
    components = _polygon_parts(surface)
    return {
        "fixture": name,
        "way_count": len(ways),
        "raw_corridor_overlap_area_m2": round(raw_overlap_area, 8),
        "union_valid": bool(surface.is_valid),
        "union_component_count": len(components),
        "union_area_m2": round(float(surface.area), 8),
        "constrained": _triangulation_metrics(surface, constrained),
        "unconstrained_fully_contained": _triangulation_metrics(surface, unconstrained_inside),
        "deterministic_normalized_wkb": deterministic,
        "normalized_geometry_sha256": _canonical_hash(surface),
        "stage_timings_ms": {
            "corridor_buffering": round((buffered_at - started) * 1000.0, 4),
            "unary_union": round((union_at - buffered_at) * 1000.0, 4),
            "iterative_union_control": round((iterative_finished - iterative_started) * 1000.0, 4),
            "constrained_triangulation": round((constrained_finished - union_at) * 1000.0, 4),
            "unconstrained_triangulation_control": round((unconstrained_finished - constrained_finished) * 1000.0, 4),
        },
        "iterative_union_control": {
            "symmetric_difference_area_m2": round(float(iterative_surface.symmetric_difference(surface).area), 10),
            "valid": bool(iterative_surface.is_valid),
        },
    }


def _hole_fixture() -> Polygon:
    outer = [(0, 0), (40, 0), (40, 30), (0, 30), (0, 0)]
    hole = [(12, 8), (28, 8), (28, 22), (12, 22), (12, 8)]
    return Polygon(outer, [hole])


def benchmark() -> dict[str, Any]:
    fixtures = {
        name: benchmark_fixture(name, ways)
        for name, ways in _fixture_set().items()
    }

    sample_path = Path(__file__).resolve().parents[2] / "tests/fixtures/road_surface_osm_preview_sample.json"
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    source = sample.get("source") or {}
    if (
        source.get("source_dataset") != "OpenStreetMap"
        or source.get("source_license") != "ODbL-1.0"
        or source.get("coordinate_reference") != "EPSG:6344"
    ):
        raise ValueError("OSM preview sample provenance or coordinate reference is invalid")

    for group in sample.get("groups", []):
        ways = []
        junction_positions = []
        source_way_ids = []
        for way in group.get("ways", []):
            centerline = LineString(way.get("coordinates") or [])
            width = way.get("width_m")
            connector_at = way.get("connector_at")
            if (
                centerline.is_empty
                or not centerline.is_valid
                or not isinstance(connector_at, (int, float))
                or not 0.0 <= connector_at <= 1.0
            ):
                raise ValueError(f"{group.get('id')}: invalid OSM preview centerline or connector fraction")
            junction_positions.append(centerline.interpolate(centerline.length * connector_at))
            ways.append((centerline, float(width)))
            source_way_ids.append(way.get("source_record_id"))

        if len(ways) < 3 or any(not source_id for source_id in source_way_ids):
            raise ValueError(f"{group.get('id')}: OSM sample must retain at least three source way IDs")
        maximum_spread = max(
            (left.distance(right) for index, left in enumerate(junction_positions) for right in junction_positions[index + 1:]),
            default=0.0,
        )
        if maximum_spread > 0.05:
            raise ValueError(f"{group.get('id')}: shared connector positions diverge by {maximum_spread:.6f} m")

        result = benchmark_fixture(group["id"], ways)
        result["source_connector_id"] = group["connector_id"]
        result["source_way_ids"] = sorted(source_way_ids)
        result["junction_position_spread_m"] = round(maximum_spread, 10)
        result["source_snapshot"] = source.get("snapshot")
        fixtures[group["id"]] = result

    hole = _hole_fixture()
    hole_triangles = _triangle_parts(constrained_delaunay_triangles(hole))
    fixtures["polygon_with_hole"] = {
        "fixture": "polygon_with_hole",
        "way_count": 0,
        "raw_corridor_overlap_area_m2": 0.0,
        "union_valid": bool(hole.is_valid),
        "union_component_count": len(_polygon_parts(hole)),
        "union_area_m2": round(float(hole.area), 8),
        "constrained": _triangulation_metrics(hole, hole_triangles),
        "unconstrained_fully_contained": _triangulation_metrics(
            hole, [triangle for triangle in triangulate(hole) if hole.covers(triangle)]
        ),
        "deterministic_normalized_wkb": _canonical_hash(hole) == _canonical_hash(_hole_fixture()),
        "normalized_geometry_sha256": _canonical_hash(hole),
    }
    return {
        "schema_version": "1.0.0",
        "benchmark": "stl-road-surface-stage-1",
        "shapely_version": shapely.__version__,
        "geos_version": shapely.geos_version_string,
        "process_peak_rss_kib": int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),
        "osm_preview_source": {
            "asset": source["asset"],
            "snapshot": source["snapshot"],
            "license": source["source_license"],
            "coordinate_reference": source["coordinate_reference"],
            "group_count": len(sample["groups"]),
        },
        "parameters": {
            "buffer_quad_segs": BUFFER_QUAD_SEGS,
            "buffer_cap_style": "flat",
            "buffer_join_style": "mitre",
            "mitre_limit": MITRE_LIMIT,
            "area_epsilon_m2": AREA_EPSILON_M2,
        },
        "fixtures": fixtures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="optional JSON report path")
    args = parser.parse_args()
    report = benchmark()
    payload = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
