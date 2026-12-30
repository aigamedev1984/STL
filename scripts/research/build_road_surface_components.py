#!/usr/bin/env python3
"""Build bounded, grade-aware unified road surfaces from the Stage 2 corridor IR.

This research compiler creates offline polygon/triangle samples only. It does
not change runtime road assets or the browser renderer.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import sys
import time

try:
    import resource
except ImportError:  # pragma: no cover - unavailable on Windows
    resource = None
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from shapely import constrained_delaunay_triangles
from shapely.geometry import LineString, Polygon, box, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

from scripts.research.build_road_corridor_ir import (
    RoadCorridorIRError,
    validate_road_corridor_ir,
)

SCHEMA_VERSION = "1.0.0"
BUFFER_QUAD_SEGS = 8
BUFFER_CAP_STYLE = "flat"
BUFFER_JOIN_STYLE = "mitre"
MITRE_LIMIT = 2.0
DEFAULT_TILE_SIZE_M = 500.0
DEFAULT_MAX_TILES = 8
AREA_EPSILON_M2 = 1e-8


class RoadSurfaceComponentError(ValueError):
    """Raised when source topology cannot produce a safe surface sample."""


def _peak_rss_mb() -> float | None:
    try:
        if resource is None:
            return None
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except (AttributeError, OSError):
        return None
    # Linux reports KiB; macOS reports bytes.
    return float(peak / (1024 * 1024 if sys.platform == "darwin" else 1024))


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_asset(root: Path, relative: str) -> Path:
    path = Path(relative)
    if not relative or path.is_absolute() or ".." in path.parts:
        raise RoadSurfaceComponentError("surface asset path must be a safe relative path")
    resolved_root = root.resolve()
    resolved = (resolved_root / path).resolve()
    if not resolved.is_relative_to(resolved_root):
        raise RoadSurfaceComponentError("surface asset path escapes the output directory")
    return resolved


def _iter_jsonl_gzip(path: Path):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if line.strip():
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError as error:
                        raise RoadSurfaceComponentError(f"invalid JSONL at {path.name}:{line_number}") from error
    except (OSError, EOFError) as error:
        raise RoadSurfaceComponentError(f"cannot read {path.name}: {error}") from error


def _write_gzip(path: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    payload = b"".join(_canonical(record) + b"\n" for record in records)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            stream.write(payload)
    compressed = path.read_bytes()
    return {
        "path": path.name,
        "compression": "gzip",
        "bytes": len(compressed),
        "sha256": _sha256(compressed),
        "uncompressed_bytes": len(payload),
        "uncompressed_sha256": _sha256(payload),
        "record_count": len(records),
    }


class _DisjointSet:
    def __init__(self, values: list[str]):
        self.parent = {value: value for value in values}

    def find(self, value: str) -> str:
        parent = self.parent[value]
        while parent != self.parent[parent]:
            parent = self.parent[parent]
        while value != parent:
            next_value = self.parent[value]
            self.parent[value] = parent
            value = next_value
        return parent

    def union(self, left: str, right: str) -> None:
        root_left = self.find(left)
        root_right = self.find(right)
        if root_left == root_right:
            return
        # Stable representative independent of input order.
        first, second = sorted((root_left, root_right))
        self.parent[second] = first


def _polygon_parts(geometry: Any) -> list[Polygon]:
    if geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [geometry]
    if hasattr(geometry, "geoms"):
        result = []
        for part in geometry.geoms:
            result.extend(_polygon_parts(part))
        return result
    return []


def _triangle_parts(geometry: Any) -> list[Polygon]:
    return [
        part for part in _polygon_parts(geometry)
        if len(part.exterior.coords) == 4 and len(part.interiors) == 0
    ]


def _polygon_payload(parts: list[Polygon]) -> dict[str, Any]:
    def rings(part: Polygon):
        return [
            [[float(x), float(y)] for x, y in ring.coords]
            for ring in [part.exterior, *part.interiors]
        ]
    if not parts:
        return {"type": "Polygon", "coordinates": []}
    if len(parts) == 1:
        return {"type": "Polygon", "coordinates": rings(parts[0])}
    return {"type": "MultiPolygon", "coordinates": [rings(part) for part in parts]}


def _triangulate_parts(parts: list[Polygon]) -> tuple[list[list[list[float]]], dict[str, Any]]:
    triangles: list[list[list[float]]] = []
    metrics = {
        "triangle_count": 0,
        "surface_area_m2": 0.0,
        "triangle_area_m2": 0.0,
        "absolute_area_error_m2": 0.0,
        "outside_area_m2": 0.0,
        "invalid_triangle_count": 0,
        "hole_count": 0,
    }
    for part in parts:
        part_triangles, part_metrics = _triangulate_polygon(part)
        triangles.extend(part_triangles)
        for key in ("triangle_count", "surface_area_m2", "triangle_area_m2", "outside_area_m2", "invalid_triangle_count", "hole_count"):
            metrics[key] += part_metrics[key]
    metrics["absolute_area_error_m2"] = abs(metrics["triangle_area_m2"] - metrics["surface_area_m2"])
    tolerance = max(AREA_EPSILON_M2, metrics["surface_area_m2"] * 1e-9)
    if metrics["outside_area_m2"] > tolerance or metrics["absolute_area_error_m2"] > tolerance:
        raise RoadSurfaceComponentError("multi-part constrained triangulation failed aggregate coverage")
    return triangles, metrics


def _tile_range(bounds: tuple[float, float, float, float], tile_size: float) -> tuple[range, range]:
    min_x, min_y, max_x, max_y = bounds
    min_tile_x = math.floor(min_x / tile_size)
    min_tile_y = math.floor(min_y / tile_size)
    max_tile_x = math.floor(math.nextafter(max_x, -math.inf) / tile_size) if max_x > min_x else min_tile_x
    max_tile_y = math.floor(math.nextafter(max_y, -math.inf) / tile_size) if max_y > min_y else min_tile_y
    return range(min_tile_x, max_tile_x + 1), range(min_tile_y, max_tile_y + 1)


def _choose_tiles(
    tile_corridors: dict[tuple[int, int], list[int]],
    corridors: list[dict[str, Any]],
    maximum_tiles: int,
) -> list[tuple[int, int]]:
    selected: list[tuple[int, int]] = []
    selected_set: set[tuple[int, int]] = set()
    grade_classes = ("ground", "bridge", "tunnel", "layer", "ambiguous")
    grade_counts: dict[tuple[int, int], Counter[str]] = {}
    for tile, indexes in tile_corridors.items():
        grade_counts[tile] = Counter(corridors[index]["grade"]["classification"] for index in indexes)
    for grade_class in grade_classes:
        candidates = sorted(
            (
                (counts[grade_class], len(tile_corridors[tile]), tile)
                for tile, counts in grade_counts.items() if counts[grade_class] > 0
            ),
            key=lambda item: (-item[0], -item[1], item[2]),
        )
        if candidates:
            tile = candidates[0][2]
            if tile not in selected_set and len(selected) < maximum_tiles:
                selected.append(tile)
                selected_set.add(tile)
    remaining = sorted(
        tile_corridors,
        key=lambda tile: (-len(tile_corridors[tile]), tile),
    )
    for tile in remaining:
        if len(selected) >= maximum_tiles:
            break
        if tile not in selected_set:
            selected.append(tile)
            selected_set.add(tile)
    return selected


def _triangulate_polygon(surface: Polygon) -> tuple[list[list[list[float]]], dict[str, Any]]:
    if surface.is_empty or not surface.is_valid:
        raise RoadSurfaceComponentError("surface polygon is empty or invalid")
    triangles = _triangle_parts(constrained_delaunay_triangles(surface))
    surface_area = float(surface.area)
    triangle_area = sum(float(triangle.area) for triangle in triangles)
    outside_area = sum(float(triangle.difference(surface).area) for triangle in triangles)
    invalid_count = sum(not triangle.is_valid for triangle in triangles)
    area_error = abs(triangle_area - surface_area)
    tolerance = max(AREA_EPSILON_M2, surface_area * 1e-9)
    if invalid_count or outside_area > tolerance or area_error > tolerance:
        raise RoadSurfaceComponentError(
            f"constrained triangulation failed coverage: area_error={area_error:.9g}, outside={outside_area:.9g}, invalid={invalid_count}"
        )
    coordinates = [
        [[float(x), float(y)] for x, y in triangle.exterior.coords]
        for triangle in triangles
    ]
    return coordinates, {
        "triangle_count": len(triangles),
        "surface_area_m2": surface_area,
        "triangle_area_m2": triangle_area,
        "absolute_area_error_m2": area_error,
        "outside_area_m2": outside_area,
        "invalid_triangle_count": invalid_count,
        "hole_count": len(surface.interiors),
    }


def build_road_surface_components(
    ir_dir: Path,
    output_dir: Path,
    *,
    tile_size_m: float = DEFAULT_TILE_SIZE_M,
    maximum_tiles: int = DEFAULT_MAX_TILES,
    overlap_tolerance_m2: float = AREA_EPSILON_M2,
) -> dict[str, Any]:
    if tile_size_m <= 0 or maximum_tiles < 1 or overlap_tolerance_m2 < 0:
        raise RoadSurfaceComponentError("tile size, tile count, or overlap tolerance is invalid")
    build_started = time.perf_counter()
    ir_dir = ir_dir.resolve()
    output_dir = output_dir.resolve()
    read_started = time.perf_counter()
    ir_validation = validate_road_corridor_ir(ir_dir)
    ir_manifest = json.loads((ir_dir / "manifest.json").read_text(encoding="utf-8"))
    corridor_asset = ir_manifest["assets"]["corridors"]
    junction_asset = ir_manifest["assets"]["junctions"]
    corridor_path = _safe_asset(ir_dir, corridor_asset["path"])
    junction_path = _safe_asset(ir_dir, junction_asset["path"])

    corridors = list(_iter_jsonl_gzip(corridor_path))
    junctions = list(_iter_jsonl_gzip(junction_path))
    source_read_seconds = time.perf_counter() - read_started
    corridor_by_id = {item["corridor_id"]: item for item in corridors}
    if len(corridor_by_id) != len(corridors):
        raise RoadSurfaceComponentError("corridor IDs are not unique")
    excluded_corridors = [
        {
            "source_corridor_id": item["corridor_id"],
            "operational_status": item.get("operational_status", "operational_or_unspecified"),
            "reason": "non_operational_road_status",
        }
        for item in corridors
        if item.get("operational_status", "operational_or_unspecified") == "non_operational"
    ]
    surface_corridors = [
        item for item in corridors
        if item.get("operational_status", "operational_or_unspecified") != "non_operational"
    ]
    surface_corridor_ids = {item["corridor_id"] for item in surface_corridors}

    topology_build_started = time.perf_counter()
    disjoint = _DisjointSet(sorted(surface_corridor_ids))
    for junction in junctions:
        for group in junction.get("grade_groups", []):
            if group.get("connection_status") != "same_grade_connection_candidate":
                continue
            all_corridor_ids = set(group.get("corridor_ids", []))
            if any(corridor_id not in corridor_by_id for corridor_id in all_corridor_ids):
                raise RoadSurfaceComponentError("junction references an unknown corridor")
            corridor_ids = sorted(all_corridor_ids & surface_corridor_ids)
            if len(corridor_ids) < 2:
                continue
            for corridor_id in corridor_ids:
                if corridor_by_id[corridor_id]["grade"]["key"] != group["grade_group_key"]:
                    raise RoadSurfaceComponentError("junction grade key differs from its source corridor")
            for corridor_id in corridor_ids[1:]:
                disjoint.union(corridor_ids[0], corridor_id)

    polygons: list[Polygon] = []
    corridor_roots: list[str] = []
    tile_corridors: dict[tuple[int, int], list[int]] = defaultdict(list)
    grade_class_counts: Counter[str] = Counter()
    source_grade_class_counts = Counter(item["grade"]["classification"] for item in corridors)
    for corridor in surface_corridors:
        coords = corridor["geometry"]["coordinates"]
        centerline = LineString(coords)
        width = float(corridor["width"]["width_m"])
        if centerline.is_empty or not centerline.is_valid or centerline.length <= 1e-6:
            raise RoadSurfaceComponentError(f"{corridor['corridor_id']} has invalid centerline")
        if not math.isfinite(width) or width <= 0:
            raise RoadSurfaceComponentError(f"{corridor['corridor_id']} has invalid width")
        polygon = centerline.buffer(
            width * 0.5,
            quad_segs=BUFFER_QUAD_SEGS,
            cap_style=2,
            join_style=2,
            mitre_limit=MITRE_LIMIT,
        )
        if polygon.is_empty or not polygon.is_valid or not all(math.isfinite(value) for value in polygon.bounds):
            raise RoadSurfaceComponentError(f"{corridor['corridor_id']} produced an invalid corridor polygon")
        polygons.append(polygon)
        corridor_roots.append(disjoint.find(corridor["corridor_id"]))
        grade_class_counts[corridor["grade"]["classification"]] += 1
        tile_xs, tile_ys = _tile_range(polygon.bounds, tile_size_m)
        index = len(polygons) - 1
        for tile_x in tile_xs:
            for tile_y in tile_ys:
                tile_corridors[(tile_x, tile_y)].append(index)

    corridor_polygon_by_id = {
        corridor["corridor_id"]: polygons[index]
        for index, corridor in enumerate(surface_corridors)
    }
    topology_build_seconds = time.perf_counter() - topology_build_started
    selected_tiles = _choose_tiles(tile_corridors, surface_corridors, maximum_tiles)
    surface_build_started = time.perf_counter()
    surfaces: list[dict[str, Any]] = []
    surface_geometries: list[Polygon] = []
    tile_summaries = []
    for tile_x, tile_y in selected_tiles:
        tile_id = f"{tile_x}:{tile_y}"
        core = box(tile_x * tile_size_m, tile_y * tile_size_m, (tile_x + 1) * tile_size_m, (tile_y + 1) * tile_size_m)
        indexes = sorted(set(tile_corridors[(tile_x, tile_y)]), key=lambda index: surface_corridors[index]["corridor_id"])
        by_component: dict[tuple[str, str], list[int]] = defaultdict(list)
        for index in indexes:
            clipped_area = polygons[index].intersection(core).area
            if clipped_area <= overlap_tolerance_m2:
                continue
            corridor = surface_corridors[index]
            # Ambiguous grade signatures are never joined, even when their tags match.
            component_id = corridor["corridor_id"] if corridor["grade"]["classification"] == "ambiguous" else corridor_roots[index]
            by_component[(corridor["grade"]["key"], component_id)].append(index)

        tile_started = time.perf_counter()
        tile_surface_count = 0
        for (grade_key, component_id), component_indexes in sorted(by_component.items()):
            unioned = unary_union([polygons[index] for index in component_indexes])
            clipped = unioned.intersection(core)
            parts = sorted(_polygon_parts(clipped), key=lambda part: (part.bounds, part.area))
            for part_index, part in enumerate(parts):
                if part.area <= overlap_tolerance_m2:
                    continue
                contributors = sorted({
                    surface_corridors[index]["corridor_id"]
                    for index in component_indexes
                    if polygons[index].intersection(part).area > overlap_tolerance_m2
                })
                if not contributors:
                    raise RoadSurfaceComponentError("surface polygon has no source corridor mapping")
                triangles, metrics = _triangulate_polygon(part)
                first_corridor = corridor_by_id[contributors[0]]
                surface_id = f"tile:{tile_id}/component:{component_id}/part:{part_index}"
                surface = {
                    "surface_id": surface_id,
                    "tile_id": tile_id,
                    "component_id": component_id,
                    "grade_group_key": grade_key,
                    "grade_classification": first_corridor["grade"]["classification"],
                    "source_corridor_ids": contributors,
                    "polygon": {
                        "type": "Polygon",
                        "coordinates": [
                            [[float(x), float(y)] for x, y in ring.coords]
                            for ring in [part.exterior, *part.interiors]
                        ],
                    },
                    "triangles": triangles,
                    "triangulation": metrics,
                    "status": "valid",
                }
                surfaces.append(surface)
                surface_geometries.append(part)
                tile_surface_count += 1
        tile_summaries.append({
            "tile_id": tile_id,
            "tile_x": tile_x,
            "tile_y": tile_y,
            "candidate_corridor_count": len(indexes),
            "surface_count": tile_surface_count,
            "build_seconds": time.perf_counter() - tile_started,
        })

    surface_build_seconds = time.perf_counter() - surface_build_started
    overlap_started = time.perf_counter()
    # Do not hide same-grade XY overlaps between graph-disconnected components.
    # Quarantine only the ambiguous overlap region, not the entire connected road
    # component. Safe portions of both surfaces remain triangulated.
    conflicts = []
    conflict_geometries_by_surface: dict[int, list[Any]] = defaultdict(list)
    by_tile_grade: dict[tuple[str, str], list[int]] = defaultdict(list)
    for index, surface in enumerate(surfaces):
        by_tile_grade[(surface["tile_id"], surface["grade_group_key"])].append(index)
    for (tile_id, grade_key), indexes in sorted(by_tile_grade.items()):
        if len(indexes) < 2:
            continue
        geometries = [surface_geometries[index] for index in indexes]
        tree = STRtree(geometries)
        pairs = set()
        for local_index, geometry in enumerate(geometries):
            for other_local in tree.query(geometry, predicate="intersects"):
                other_local = int(other_local)
                if other_local > local_index:
                    pairs.add((local_index, other_local))
        for local_left, local_right in sorted(pairs):
            left_index = indexes[local_left]
            right_index = indexes[local_right]
            overlap_parts = _polygon_parts(geometries[local_left].intersection(geometries[local_right]))
            overlap_geometry = unary_union(overlap_parts) if overlap_parts else None
            if overlap_geometry is None or overlap_geometry.area <= overlap_tolerance_m2:
                continue
            left_id = surfaces[left_index]["surface_id"]
            right_id = surfaces[right_index]["surface_id"]
            conflict_id = "conflict:" + _sha256(_canonical([tile_id, grade_key, left_id, right_id]))[:20]
            source_corridor_ids = sorted(
                set(surfaces[left_index]["source_corridor_ids"])
                | set(surfaces[right_index]["source_corridor_ids"])
            )
            geometry_parts = sorted(_polygon_parts(overlap_geometry), key=lambda part: (part.bounds, part.area))
            record = {
                "conflict_region_id": conflict_id,
                "tile_id": tile_id,
                "grade_group_key": grade_key,
                "left_surface_id": left_id,
                "right_surface_id": right_id,
                "source_surface_ids": sorted((left_id, right_id)),
                "source_corridor_ids": source_corridor_ids,
                "overlap_area_m2": float(overlap_geometry.area),
                "reason": "same_grade_surface_overlap_without_shared_source_topology",
                "geometry": _polygon_payload(geometry_parts),
            }
            conflicts.append(record)
            conflict_geometries_by_surface[left_index].append(overlap_geometry)
            conflict_geometries_by_surface[right_index].append(overlap_geometry)

    overlap_detection_seconds = time.perf_counter() - overlap_started
    cutout_started = time.perf_counter()
    quarantined = []
    for index, conflict_geometries in sorted(conflict_geometries_by_surface.items()):
        removed_geometry = unary_union(conflict_geometries)
        safe_geometry = surface_geometries[index].difference(removed_geometry)
        safe_parts = sorted(_polygon_parts(safe_geometry), key=lambda part: (part.bounds, part.area))
        triangles, metrics = _triangulate_parts(safe_parts)
        surface = surfaces[index]
        surface["polygon"] = _polygon_payload(safe_parts)
        surface["source_corridor_ids"] = sorted(
            corridor_id for corridor_id in surface["source_corridor_ids"]
            if corridor_polygon_by_id[corridor_id].intersection(safe_geometry).area > overlap_tolerance_m2
        )
        surface["triangles"] = triangles
        surface["triangulation"] = metrics
        surface["status"] = "valid" if safe_parts else "fully_quarantined"
        surface["conflict_region_ids"] = sorted(
            record["conflict_region_id"]
            for record in conflicts
            if surface["surface_id"] in record["source_surface_ids"]
        )
        surface["quarantined_area_m2"] = float(removed_geometry.area)
        if not safe_parts:
            surface["triangles"] = []
    quarantined = [
        {
            "conflict_region_id": record["conflict_region_id"],
            "tile_id": record["tile_id"],
            "source_surface_ids": record["source_surface_ids"],
            "source_corridor_ids": record["source_corridor_ids"],
            "area_m2": record["overlap_area_m2"],
            "reason": record["reason"],
            "geometry": record["geometry"],
        }
        for record in conflicts
    ]

    conflict_cutout_seconds = time.perf_counter() - cutout_started
    mapped_corridor_ids = {
        corridor_id
        for surface in surfaces
        for corridor_id in surface["source_corridor_ids"]
    }
    quarantined_corridor_ids = {
        corridor_id
        for conflict in conflicts
        for corridor_id in conflict["source_corridor_ids"]
    }
    accounted_corridor_ids = mapped_corridor_ids | quarantined_corridor_ids
    unaccounted_corridor_count = max(0, len(surface_corridor_ids) - len(accounted_corridor_ids))
    full_city_tile_coverage = len(selected_tiles) == len(tile_corridors)
    write_started = time.perf_counter()
    output_dir.mkdir(parents=True, exist_ok=True)
    surfaces.sort(key=lambda item: item["surface_id"])
    conflicts.sort(key=lambda item: (item["tile_id"], item["left_surface_id"], item["right_surface_id"]))
    quarantined.sort(key=lambda item: item["conflict_region_id"])
    surface_asset = _write_gzip(output_dir / "surfaces.jsonl.gz", surfaces)
    conflict_asset = _write_gzip(output_dir / "overlap-conflicts.jsonl.gz", conflicts)
    quarantine_asset = _write_gzip(output_dir / "quarantine.jsonl.gz", quarantined)
    excluded_corridors.sort(key=lambda item: item["source_corridor_id"])
    excluded_asset = _write_gzip(output_dir / "excluded-corridors.jsonl.gz", excluded_corridors)
    manifest = {
        "type": "STLRoadSurfaceComponentSample",
        "schema_version": SCHEMA_VERSION,
        "compiler": "scripts/research/build_road_surface_components.py",
        "source": {
            "ir_schema_version": ir_manifest["schema_version"],
            "ir_manifest_sha256": ir_manifest["manifest_sha256"],
            "provider": ir_manifest["source"]["provider"],
            "license": ir_manifest["source"]["license"],
            "pbf_sha256": ir_manifest["source"]["pbf_sha256"],
        },
        "parameters": {
            "tile_size_m": tile_size_m,
            "maximum_tiles": maximum_tiles,
            "overlap_tolerance_m2": overlap_tolerance_m2,
            "buffer_quad_segs": BUFFER_QUAD_SEGS,
            "buffer_cap_style": BUFFER_CAP_STYLE,
            "buffer_join_style": BUFFER_JOIN_STYLE,
            "mitre_limit": MITRE_LIMIT,
            "triangulation": "Shapely constrained_delaunay_triangles",
            "topology_policy": "union only corridors connected by explicit same-grade source-node groups; ambiguous and cross-grade groups never union",
        },
        "summary": {
            "source_corridor_count": len(corridors),
            "surface_eligible_corridor_count": len(surface_corridors),
            "excluded_non_operational_corridor_count": len(excluded_corridors),
            "source_junction_count": len(junctions),
            "source_grade_class_counts": dict(sorted(source_grade_class_counts.items())),
            "surface_eligible_grade_class_counts": dict(sorted(grade_class_counts.items())),
            "indexed_tile_count": len(tile_corridors),
            "selected_tile_count": len(selected_tiles),
            "full_city_tile_coverage": full_city_tile_coverage,
            "tile_count_with_surfaces": len({item["tile_id"] for item in surfaces}),
            "empty_selected_tile_count": len(selected_tiles) - len({item["tile_id"] for item in surfaces}),
            "accounted_surface_eligible_corridor_count": len(accounted_corridor_ids),
            "unaccounted_surface_eligible_corridor_count": unaccounted_corridor_count,
            "surface_corridor_accounting_complete": full_city_tile_coverage and unaccounted_corridor_count == 0,
            "selected_tiles": tile_summaries,
            "surface_count": len(surfaces),
            "valid_surface_count": sum(item["status"] == "valid" for item in surfaces),
            "quarantined_surface_count": sum(item["status"] == "fully_quarantined" for item in surfaces),
            "quarantined_region_count": len(conflicts),
            "conflict_participant_surface_count": len(conflict_geometries_by_surface),
            "same_grade_overlap_conflict_count": len(conflicts),
            "triangle_count": sum(len(item["triangles"]) for item in surfaces),
            "hole_count": sum(item["triangulation"]["hole_count"] for item in surfaces),
            "source_ir_validation": ir_validation["status"],
        },
        "assets": {
            "surfaces": surface_asset,
            "overlap_conflicts": conflict_asset,
            "quarantine": quarantine_asset,
            "excluded_corridors": excluded_asset,
        },
    }
    write_seconds = time.perf_counter() - write_started
    manifest["performance"] = {
        "source_read_seconds": source_read_seconds,
        "topology_and_buffer_seconds": topology_build_seconds,
        "surface_union_and_triangulation_seconds": surface_build_seconds,
        "overlap_detection_seconds": overlap_detection_seconds,
        "conflict_cutout_retriangulation_seconds": conflict_cutout_seconds,
        "asset_write_seconds": write_seconds,
        "total_seconds": time.perf_counter() - build_started,
        "peak_rss_mb": _peak_rss_mb(),
    }
    manifest["manifest_sha256"] = _sha256(_canonical(manifest) + b"\n")
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return {"status": "passed", "manifest": manifest}


def validate_road_surface_components(output_dir: Path) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    try:
        manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RoadSurfaceComponentError(f"cannot read surface manifest: {error}") from error
    if manifest.get("type") != "STLRoadSurfaceComponentSample" or manifest.get("schema_version") != SCHEMA_VERSION:
        raise RoadSurfaceComponentError("unsupported road surface component schema")
    expected_hash = manifest.pop("manifest_sha256", None)
    if not isinstance(expected_hash, str) or _sha256(_canonical(manifest) + b"\n") != expected_hash:
        raise RoadSurfaceComponentError("road surface manifest checksum mismatch")

    records: dict[str, list[dict[str, Any]]] = {}
    for name, descriptor in manifest.get("assets", {}).items():
        path = _safe_asset(output_dir, descriptor["path"])
        compressed = path.read_bytes()
        if len(compressed) != descriptor["bytes"] or _sha256(compressed) != descriptor["sha256"]:
            raise RoadSurfaceComponentError(f"{name} compressed asset integrity failure")
        raw = gzip.decompress(compressed)
        if len(raw) != descriptor["uncompressed_bytes"] or _sha256(raw) != descriptor["uncompressed_sha256"]:
            raise RoadSurfaceComponentError(f"{name} uncompressed asset integrity failure")
        items = [json.loads(line) for line in raw.splitlines() if line]
        if len(items) != descriptor["record_count"]:
            raise RoadSurfaceComponentError(f"{name} record count mismatch")
        records[name] = items

    surfaces = records.get("surfaces", [])
    surfaces_by_id = {item["surface_id"]: item for item in surfaces}
    surface_ids = set(surfaces_by_id)
    if len(surface_ids) != len(surfaces):
        raise RoadSurfaceComponentError("surface IDs are not unique")
    tolerance = manifest["parameters"]["overlap_tolerance_m2"]
    conflicts = records.get("overlap_conflicts", [])
    quarantined_regions = records.get("quarantine", [])
    conflict_region_ids = {item["conflict_region_id"] for item in conflicts}
    quarantine_region_ids = {item["conflict_region_id"] for item in quarantined_regions}
    if len(conflict_region_ids) != len(conflicts) or len(quarantine_region_ids) != len(quarantined_regions):
        raise RoadSurfaceComponentError("conflict region IDs are not unique")
    if quarantine_region_ids != conflict_region_ids:
        raise RoadSurfaceComponentError("quarantine sidecar does not match overlap conflict regions")

    expected_conflicts_by_surface: dict[str, set[str]] = defaultdict(set)
    for conflict in conflicts:
        left, right = conflict["left_surface_id"], conflict["right_surface_id"]
        if left not in surface_ids or right not in surface_ids or left == right:
            raise RoadSurfaceComponentError("overlap conflict references an unknown or identical surface")
        if conflict["overlap_area_m2"] <= tolerance:
            raise RoadSurfaceComponentError("overlap conflict is below the declared tolerance")
        region = shape(conflict["geometry"])
        if region.is_empty or not region.is_valid or abs(region.area - conflict["overlap_area_m2"]) > max(tolerance, region.area * 1e-9):
            raise RoadSurfaceComponentError("overlap conflict geometry does not match its area")
        for surface_id in (left, right):
            expected_conflicts_by_surface[surface_id].add(conflict["conflict_region_id"])
            safe_geometry = shape(surfaces_by_id[surface_id]["polygon"])
            if not safe_geometry.is_empty and safe_geometry.intersection(region).area > tolerance:
                raise RoadSurfaceComponentError("safe surface still intersects a quarantined conflict region")
        left_safe = shape(surfaces_by_id[left]["polygon"])
        right_safe = shape(surfaces_by_id[right]["polygon"])
        if not left_safe.is_empty and not right_safe.is_empty and left_safe.intersection(right_safe).area > tolerance:
            raise RoadSurfaceComponentError("same-grade safe surfaces still overlap after local quarantine")

    quarantine_by_id = {item["conflict_region_id"]: item for item in quarantined_regions}
    for conflict in conflicts:
        quarantine = quarantine_by_id[conflict["conflict_region_id"]]
        if quarantine["source_surface_ids"] != conflict["source_surface_ids"]:
            raise RoadSurfaceComponentError("quarantine source surface mapping differs from conflict record")
        if sorted(quarantine["source_corridor_ids"]) != sorted(conflict["source_corridor_ids"]):
            raise RoadSurfaceComponentError("quarantine source corridor mapping differs from conflict record")
        if quarantine["tile_id"] != conflict["tile_id"] or quarantine["reason"] != conflict["reason"]:
            raise RoadSurfaceComponentError("quarantine metadata differs from conflict record")
        if abs(quarantine["area_m2"] - conflict["overlap_area_m2"]) > max(tolerance, conflict["overlap_area_m2"] * 1e-9):
            raise RoadSurfaceComponentError("quarantine region area differs from conflict record")
        if shape(quarantine["geometry"]).symmetric_difference(shape(conflict["geometry"])).area > tolerance:
            raise RoadSurfaceComponentError("quarantine geometry differs from conflict geometry")

    fully_quarantined_count = 0
    for surface in surfaces:
        status = surface["status"]
        if status not in {"valid", "fully_quarantined"}:
            raise RoadSurfaceComponentError("surface has an unsupported status")
        expected_region_ids = sorted(expected_conflicts_by_surface.get(surface["surface_id"], set()))
        if surface.get("conflict_region_ids", []) != expected_region_ids:
            raise RoadSurfaceComponentError("surface conflict-region mapping is inconsistent")
        geometry = shape(surface["polygon"])
        if status == "valid":
            if geometry.is_empty or not surface["triangles"] or not surface["source_corridor_ids"]:
                raise RoadSurfaceComponentError("valid surface has no polygon, triangles, or source corridor mapping")
        else:
            fully_quarantined_count += 1
            if not geometry.is_empty or surface["triangles"] or surface["source_corridor_ids"]:
                raise RoadSurfaceComponentError("fully quarantined surface still contains render geometry or source mappings")
        metrics = surface["triangulation"]
        if status == "valid" and (
            not geometry.is_valid
            or abs(geometry.area - metrics["surface_area_m2"]) > max(tolerance, metrics["surface_area_m2"] * 1e-9)
            or metrics["invalid_triangle_count"] != 0
            or metrics["outside_area_m2"] > tolerance
            or metrics["absolute_area_error_m2"] > max(AREA_EPSILON_M2, metrics["surface_area_m2"] * 1e-9)
        ):
            raise RoadSurfaceComponentError("surface triangulation coverage validation failed")

    summary = manifest["summary"]
    if summary["same_grade_overlap_conflict_count"] != len(conflicts):
        raise RoadSurfaceComponentError("manifest overlap conflict count mismatch")
    if summary["quarantined_region_count"] != len(quarantined_regions):
        raise RoadSurfaceComponentError("manifest quarantined region count mismatch")
    if summary["quarantined_surface_count"] != fully_quarantined_count:
        raise RoadSurfaceComponentError("manifest fully quarantined surface count mismatch")
    mapped_corridor_ids = {
        corridor_id
        for surface in surfaces
        for corridor_id in surface["source_corridor_ids"]
    }
    quarantined_corridor_ids = {
        corridor_id
        for conflict in conflicts
        for corridor_id in conflict["source_corridor_ids"]
    }
    accounted_corridor_count = len(mapped_corridor_ids | quarantined_corridor_ids)
    eligible_corridor_count = summary["surface_eligible_corridor_count"]
    if accounted_corridor_count > eligible_corridor_count:
        raise RoadSurfaceComponentError("surface source-corridor accounting exceeds eligible source count")
    expected_unaccounted = eligible_corridor_count - accounted_corridor_count
    if summary.get("accounted_surface_eligible_corridor_count") != accounted_corridor_count:
        raise RoadSurfaceComponentError("manifest accounted source-corridor count mismatch")
    if summary.get("unaccounted_surface_eligible_corridor_count") != expected_unaccounted:
        raise RoadSurfaceComponentError("manifest unaccounted source-corridor count mismatch")
    selected_tile_count = summary.get("selected_tile_count")
    if selected_tile_count != len(summary.get("selected_tiles", [])):
        raise RoadSurfaceComponentError("manifest selected tile count mismatch")
    tile_count_with_surfaces = len({item["tile_id"] for item in surfaces})
    if summary.get("tile_count_with_surfaces") != tile_count_with_surfaces:
        raise RoadSurfaceComponentError("manifest tile-with-surfaces count mismatch")
    if summary.get("empty_selected_tile_count") != selected_tile_count - tile_count_with_surfaces:
        raise RoadSurfaceComponentError("manifest empty selected tile count mismatch")
    full_city_tile_coverage = summary.get("full_city_tile_coverage") is True
    if full_city_tile_coverage and expected_unaccounted != 0:
        raise RoadSurfaceComponentError("full-city build has unaccounted eligible source corridors")
    if summary.get("surface_corridor_accounting_complete") != (full_city_tile_coverage and expected_unaccounted == 0):
        raise RoadSurfaceComponentError("manifest source-corridor completeness flag mismatch")
    return {"status": "passed", "schema_version": SCHEMA_VERSION, "summary": manifest["summary"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tile-size-m", type=float, default=DEFAULT_TILE_SIZE_M)
    parser.add_argument("--maximum-tiles", type=int, default=DEFAULT_MAX_TILES)
    args = parser.parse_args()
    result = build_road_surface_components(
        args.input_dir, args.output_dir,
        tile_size_m=args.tile_size_m,
        maximum_tiles=args.maximum_tiles,
    )
    print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False))
    print(json.dumps(validate_road_surface_components(args.output_dir), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
