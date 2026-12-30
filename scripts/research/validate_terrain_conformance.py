"""Independent validation of road triangles against the rendered terrain facets.

This module deliberately does not call the clipper's clipping or plane-height
helpers. It reconstructs cell/facet ownership from emitted XYZ triangles and
the source terrain grid so a shared bug cannot make compilation and validation
agree accidentally.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, isnan
from typing import Iterable, Sequence

from scripts.research.terrain_facet_conformance import TerrainGrid, Triangle3


@dataclass(frozen=True)
class ConformanceReport:
    triangle_count: int
    horizontal_area_m2: float
    max_vertical_residual_m: float
    p95_vertical_residual_m: float
    p99_vertical_residual_m: float
    invalid_triangle_count: int
    max_clearance_error_m: float


def normalize_float32_nodata(values: Iterable[float]) -> tuple[float | None, ...]:
    """Translate runtime Float32 NaN NoData sentinels to the IR's None value."""
    normalized: list[float | None] = []
    for value in values:
        numeric = float(value)
        if isnan(numeric):
            normalized.append(None)
        elif not isfinite(numeric):
            raise ValueError("terrain Float32 data contains infinity")
        else:
            normalized.append(numeric)
    return tuple(normalized)


def _cross(a: tuple[float, float], b: tuple[float, float],
           p: tuple[float, float]) -> float:
    return ((b[0] - a[0]) * (p[1] - a[1])
            - (b[1] - a[1]) * (p[0] - a[0]))


def _height(point: tuple[float, float],
            facet: Sequence[tuple[tuple[float, float], float]]) -> float:
    (a, za), (b, zb), (c, zc) = facet
    denominator = _cross(a, b, c)
    if abs(denominator) < 1e-14:
        raise ValueError("terrain facet is degenerate")
    wa = _cross(b, c, point) / denominator
    wb = _cross(c, a, point) / denominator
    wc = 1.0 - wa - wb
    return wa * za + wb * zb + wc * zc



def _inside_triangle(point: tuple[float, float],
                     triangle: Sequence[tuple[tuple[float, float], float]],
                     tolerance: float) -> bool:
    a, b, c = (vertex[0] for vertex in triangle)
    denominator = _cross(a, b, c)
    if abs(denominator) < 1e-14:
        return False
    wa = _cross(b, c, point) / denominator
    wb = _cross(c, a, point) / denominator
    wc = 1.0 - wa - wb
    return min(wa, wb, wc) >= -tolerance

def _area(triangle: Triangle3) -> float:
    a, b, c = triangle
    return abs((b[0] - a[0]) * (c[1] - a[1])
               - (b[1] - a[1]) * (c[0] - a[0])) * 0.5


def validate_conformed_triangles(
    triangles: Sequence[Triangle3],
    terrain: TerrainGrid,
    clearance: float = 0.30,
    vertical_tolerance_m: float = 0.01,
    horizontal_tolerance_m: float = 1e-7,
) -> ConformanceReport:
    """Independently check facet containment and vertex height residuals.

    Raises ValueError on any non-finite, degenerate, out-of-grid, NoData,
    cross-cell, cross-diagonal, or vertically non-conforming triangle.
    """
    if not isfinite(clearance) or clearance < 0:
        raise ValueError("clearance must be finite and non-negative")
    if not isfinite(vertical_tolerance_m) or vertical_tolerance_m < 0:
        raise ValueError("vertical tolerance must be finite and non-negative")
    if not isfinite(horizontal_tolerance_m) or horizontal_tolerance_m < 0:
        raise ValueError("horizontal tolerance must be finite and non-negative")

    residuals: list[float] = []
    total_area = 0.0
    for index, triangle in enumerate(triangles):
        if len(triangle) != 3 or any(not isfinite(v) for point in triangle for v in point):
            raise ValueError(f"triangle {index} contains invalid coordinates")
        area = _area(triangle)
        if area <= 1e-12:
            raise ValueError(f"triangle {index} is degenerate")
        total_area += area

        centroid_east = sum(point[0] for point in triangle) / 3.0
        centroid_north = sum(point[1] for point in triangle) / 3.0
        col_f = (centroid_east - terrain.origin_east) / terrain.spacing_east
        row_f = (terrain.origin_north - centroid_north) / terrain.spacing_north
        col, row = int(col_f // 1), int(row_f // 1)
        if col < 0 or row < 0 or col >= terrain.width - 1 or row >= terrain.height - 1:
            raise ValueError(f"triangle {index} centroid lies outside terrain grid")

        fx, fy = col_f - col, row_f - row
        facet_b = fx + fy > 1.0
        tl, ztl = terrain.vertex(col, row)
        tr, ztr = terrain.vertex(col + 1, row)
        bl, zbl = terrain.vertex(col, row + 1)
        br, zbr = terrain.vertex(col + 1, row + 1)
        if any(z is None for z in (ztl, ztr, zbl, zbr)):
            raise ValueError(f"triangle {index} overlaps a NoData terrain cell")
        facets = (
            ((tl, float(ztl)), (bl, float(zbl)), (tr, float(ztr))),
            ((tr, float(ztr)), (bl, float(zbl)), (br, float(zbr))),
        )
        facet = facets[1 if facet_b else 0]

        for point in triangle:
            point_col = (point[0] - terrain.origin_east) / terrain.spacing_east
            point_row = (terrain.origin_north - point[1]) / terrain.spacing_north
            if (point_col < col - horizontal_tolerance_m / terrain.spacing_east
                    or point_col > col + 1 + horizontal_tolerance_m / terrain.spacing_east
                    or point_row < row - horizontal_tolerance_m / terrain.spacing_north
                    or point_row > row + 1 + horizontal_tolerance_m / terrain.spacing_north):
                raise ValueError(f"triangle {index} crosses a terrain cell boundary")
            barycentric_tolerance = horizontal_tolerance_m / min(
                terrain.spacing_east, terrain.spacing_north
            )
            if not _inside_triangle(
                (point[0], point[1]), facet, barycentric_tolerance
            ):
                raise ValueError(f"triangle {index} crosses a terrain cell diagonal or facet boundary")
            expected = _height((point[0], point[1]), facet) + clearance
            residual = abs(point[2] - expected)
            residuals.append(residual)
            if residual > vertical_tolerance_m:
                raise ValueError(
                    f"triangle {index} vertical residual {residual:.9f} m "
                    f"exceeds {vertical_tolerance_m:.9f} m"
                )

    ordered = sorted(residuals)
    def percentile(p: float) -> float:
        if not ordered:
            return 0.0
        position = (len(ordered) - 1) * p
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        fraction = position - lower
        return ordered[lower] * (1 - fraction) + ordered[upper] * fraction

    maximum = ordered[-1] if ordered else 0.0
    return ConformanceReport(
        triangle_count=len(triangles),
        horizontal_area_m2=total_area,
        max_vertical_residual_m=maximum,
        p95_vertical_residual_m=percentile(0.95),
        p99_vertical_residual_m=percentile(0.99),
        invalid_triangle_count=0,
        max_clearance_error_m=maximum,
    )
