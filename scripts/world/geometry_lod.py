"""Deterministic, topology-preserving geometry LOD preparation.

Simplify each complete source feature before tile clipping. Never simplify
individual tile fragments independently: doing so can move seam vertices and
create cracks between neighboring tiles.
"""
from __future__ import annotations

import math
from typing import Any

from shapely.geometry import shape, mapping


class GeometryLODError(ValueError):
    """Raised when an LOD cannot safely represent its source geometry."""


# Geographic identity is important across the playable city. These are
# deliberately conservative simplification bounds for source roads and
# building footprints alike; LOD may reduce redundant vertices but must not
# materially reshape streets, intersections, blocks, or building outlines.
DEFAULT_LOD_LEVELS = (
    {"lod_id": "lod0", "tolerance_m": 0.0},
    {"lod_id": "lod1", "tolerance_m": 0.1},
    {"lod_id": "lod2", "tolerance_m": 0.25},
    {"lod_id": "lod3", "tolerance_m": 0.5},
)


def _vertex_count(geometry: Any) -> int:
    kind = geometry.geom_type
    if kind == "Point":
        return 1
    if kind == "MultiPoint":
        return len(geometry.geoms)
    if kind in {"LineString", "LinearRing"}:
        return len(geometry.coords)
    if kind == "MultiLineString":
        return sum(len(part.coords) for part in geometry.geoms)
    if kind == "Polygon":
        return len(geometry.exterior.coords) + sum(len(ring.coords) for ring in geometry.interiors)
    if kind == "MultiPolygon":
        return sum(_vertex_count(part) for part in geometry.geoms)
    raise GeometryLODError(f"unsupported geometry type: {kind}")


def generate_geometry_lods(geometry_json: dict[str, Any],
                           levels: tuple[dict[str, Any], ...] = DEFAULT_LOD_LEVELS) -> list[dict[str, Any]]:
    """Return deterministic whole-feature LODs with bounded 2D Hausdorff error."""
    try:
        source = shape(geometry_json)
    except Exception as exc:
        raise GeometryLODError(f"invalid source geometry: {exc}") from exc
    if source.is_empty or not source.is_valid or not source.has_z:
        raise GeometryLODError("source geometry must be valid, non-empty, and 3D")
    if source.geom_type not in {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon"}:
        raise GeometryLODError(f"unsupported source geometry type: {source.geom_type}")
    if not isinstance(levels, (tuple, list)) or not levels:
        raise GeometryLODError("LOD levels must be a non-empty sequence")
    seen_ids: set[str] = set()
    seen_tolerances: set[float] = set()
    prepared = []
    previous = -1.0
    for index, level in enumerate(levels):
        if not isinstance(level, dict):
            raise GeometryLODError(f"LOD level {index} must be an object")
        lod_id, tolerance = level.get("lod_id"), level.get("tolerance_m")
        if not isinstance(lod_id, str) or not lod_id.strip() or lod_id in seen_ids:
            raise GeometryLODError(f"LOD level {index} has a missing or duplicate lod_id")
        if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or not math.isfinite(tolerance) or tolerance < 0:
            raise GeometryLODError(f"LOD level {lod_id} tolerance must be finite and non-negative")
        tolerance = float(tolerance)
        if tolerance in seen_tolerances or tolerance < previous:
            raise GeometryLODError("LOD tolerances must be unique and monotonically non-decreasing")
        seen_ids.add(lod_id)
        seen_tolerances.add(tolerance)
        previous = tolerance
        prepared.append((lod_id, tolerance))

    source_vertices = _vertex_count(source)
    result = []
    for lod_id, tolerance in prepared:
        candidate = source if tolerance == 0 else source.simplify(tolerance, preserve_topology=True)
        if candidate.is_empty or not candidate.is_valid or not candidate.has_z:
            raise GeometryLODError(f"{lod_id} simplified geometry is empty, invalid, or lost Z")
        if candidate.geom_type != source.geom_type:
            raise GeometryLODError(f"{lod_id} changed geometry type from {source.geom_type} to {candidate.geom_type}")
        distance = float(source.hausdorff_distance(candidate))
        if not math.isfinite(distance) or distance > tolerance + max(1e-9, tolerance * 1e-9):
            raise GeometryLODError(f"{lod_id} exceeds its Hausdorff error budget: {distance}m > {tolerance}m")
        result.append({
            "lod_id": lod_id,
            "tolerance_m": tolerance,
            "source_vertex_count": source_vertices,
            "output_vertex_count": _vertex_count(candidate),
            "hausdorff_distance_m": distance,
            "geometry": mapping(candidate),
        })
    return result
