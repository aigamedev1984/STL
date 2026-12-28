"""Deterministic 3D geometry clipping primitives for owner-tile payloads.

This module is a research-stage geometry primitive. It does not alter feature
ownership or publish a tile manifest.
"""
from __future__ import annotations

from typing import Any

from shapely import force_2d
from shapely.geometry import GeometryCollection, MultiLineString, MultiPoint, MultiPolygon, box, mapping, shape
from shapely.ops import unary_union


class GeometryClipError(ValueError):
    """Raised when a source geometry cannot be safely clipped."""


def _parts_of_dimension(geometry: Any, dimension: int) -> list[Any]:
    if geometry.is_empty:
        return []
    if geometry.geom_type == "GeometryCollection":
        parts: list[Any] = []
        for child in geometry.geoms:
            parts.extend(_parts_of_dimension(child, dimension))
        return parts
    if dimension == 2 and geometry.geom_type in {"Polygon", "MultiPolygon"}:
        return list(geometry.geoms) if geometry.geom_type == "MultiPolygon" else [geometry]
    if dimension == 1 and geometry.geom_type in {"LineString", "LinearRing", "MultiLineString"}:
        return list(geometry.geoms) if geometry.geom_type == "MultiLineString" else [geometry]
    if dimension == 0 and geometry.geom_type in {"Point", "MultiPoint"}:
        return list(geometry.geoms) if geometry.geom_type == "MultiPoint" else [geometry]
    return []


def clip_geometry_to_tile(geometry_json: dict[str, Any], bounds: list[float]) -> dict[str, Any] | None:
    """Clip a 3D GeoJSON geometry to [minE,minN,maxE,maxN], preserving interpolated Z.

    Lower-dimensional boundary-only contacts are discarded. The caller must
    apply the canonical half-open point ownership rule separately.
    """
    if not isinstance(bounds, list) or len(bounds) != 4:
        raise GeometryClipError("tile bounds must be [minE,minN,maxE,maxN]")
    try:
        min_e, min_n, max_e, max_n = (float(value) for value in bounds)
    except (TypeError, ValueError) as exc:
        raise GeometryClipError("tile bounds must contain finite numbers") from exc
    if not all(map(lambda value: value == value and abs(value) != float("inf"), (min_e, min_n, max_e, max_n))):
        raise GeometryClipError("tile bounds must contain finite numbers")
    if min_e >= max_e or min_n >= max_n:
        raise GeometryClipError("tile bounds must have positive width and height")
    try:
        source = shape(geometry_json)
    except Exception as exc:
        raise GeometryClipError(f"invalid source geometry: {exc}") from exc
    if source.is_empty or not source.is_valid or not source.has_z:
        raise GeometryClipError("source geometry must be valid, non-empty, and 3D")
    if source.geom_type not in {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon"}:
        raise GeometryClipError(f"unsupported source geometry type: {source.geom_type}")
    dimension = 0 if source.geom_type in {"Point", "MultiPoint"} else 1 if source.geom_type in {"LineString", "MultiLineString"} else 2
    clipped = source.intersection(box(min_e, min_n, max_e, max_n))
    parts = _parts_of_dimension(clipped, dimension)
    if not parts:
        return None
    if dimension == 1:
        parts = [part for part in parts if part.length > 0]
    elif dimension == 2:
        parts = [part for part in parts if part.area > 0]
    if not parts:
        return None
    if any(not part.has_z for part in parts):
        raise GeometryClipError("clipping produced a fragment without interpolated Z values")
    # Do not call GEOS normalize() on 3D geometries: ring reordering can leave
    # interpolated Z values attached to the wrong XY vertices. Keep each clipped
    # part's coordinate order and sort only whole parts for deterministic output.
    parts = sorted(parts, key=lambda part: (part.bounds, part.wkb_hex))
    if dimension == 2:
        result = parts[0] if len(parts) == 1 else MultiPolygon(parts)
    elif dimension == 1:
        result = parts[0] if len(parts) == 1 else MultiLineString(parts)
    else:
        result = parts[0] if len(parts) == 1 else MultiPoint(parts)
    return mapping(result)


def validate_fragment_partition(source_geometry: dict[str, Any], fragments: list[dict[str, Any]], tolerance: float = 1e-8) -> dict[str, float]:
    """Check that 2D fragment union reconstructs source coverage without gaps/overlaps."""
    if not fragments:
        raise GeometryClipError("at least one fragment is required")
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or tolerance < 0:
        raise GeometryClipError("tolerance must be a non-negative number")
    source = shape(source_geometry)
    pieces = [shape(fragment) for fragment in fragments]
    if not source.is_valid or source.is_empty or any(not item.is_valid or item.is_empty for item in pieces):
        raise GeometryClipError("source and fragments must be valid and non-empty")
    source_2d = force_2d(source)
    union_2d = force_2d(unary_union(pieces))
    difference = source_2d.symmetric_difference(union_2d)
    dimension = 0 if source.geom_type in {"Point", "MultiPoint"} else 1 if source.geom_type in {"LineString", "MultiLineString"} else 2
    error = 0.0 if dimension == 0 and source_2d.equals(union_2d) else difference.length if dimension == 1 else difference.area
    overlap_error = 0.0
    for index, first in enumerate(pieces):
        for second in pieces[index + 1:]:
            overlap = force_2d(first).intersection(force_2d(second))
            overlap_error += 1.0 if dimension == 0 and not overlap.is_empty else overlap.length if dimension == 1 else overlap.area
    if error > tolerance:
        raise GeometryClipError(f"fragment union does not reconstruct source coverage; error={error}")
    if overlap_error > tolerance:
        raise GeometryClipError(f"fragments overlap beyond tolerance; overlap={overlap_error}")
    return {"coverage_error": float(error), "overlap_error": float(overlap_error), "fragment_count": float(len(fragments))}
