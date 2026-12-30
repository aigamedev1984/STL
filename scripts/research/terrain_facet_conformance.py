"""Exact road-triangle clipping against rendered terrain grid facets."""
from __future__ import annotations
from dataclasses import dataclass
from math import floor, isfinite
from typing import Sequence

Point2 = tuple[float, float]
Point3 = tuple[float, float, float]
Triangle2 = tuple[Point2, Point2, Point2]
Triangle3 = tuple[Point3, Point3, Point3]
_EPS = 1e-10


@dataclass(frozen=True)
class TerrainGrid:
    width: int
    height: int
    origin_east: float
    origin_north: float
    spacing_east: float
    spacing_north: float
    elevations: Sequence[float | None]

    def __post_init__(self) -> None:
        if self.width < 2 or self.height < 2 or len(self.elevations) != self.width * self.height:
            raise ValueError("terrain dimensions or elevation count are invalid")
        if not all(isfinite(v) for v in (self.origin_east, self.origin_north, self.spacing_east, self.spacing_north)) or self.spacing_east <= 0 or self.spacing_north <= 0:
            raise ValueError("terrain origin and positive spacing must be finite")
        if any(v is not None and not isfinite(v) for v in self.elevations):
            raise ValueError("terrain elevations must be finite or None")

    def vertex(self, col: int, row: int) -> tuple[Point2, float | None]:
        return ((self.origin_east + col * self.spacing_east,
                 self.origin_north - row * self.spacing_north),
                self.elevations[row * self.width + col])


def _cross(a: Point2, b: Point2, p: Point2) -> float:
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _signed_area(poly: Sequence[Point2]) -> float:
    # Translate to a local origin before the shoelace sum. Projected city
    # coordinates can be hundreds of kilometres from zero; subtracting large
    # absolute-coordinate products needlessly loses low-order precision.
    if len(poly) < 3:
        return 0.0
    origin_x, origin_y = poly[0]
    return 0.5 * sum(
        (poly[i][0] - origin_x) * (poly[(i + 1) % len(poly)][1] - origin_y)
        - (poly[(i + 1) % len(poly)][0] - origin_x) * (poly[i][1] - origin_y)
        for i in range(len(poly))
    )


def _clip_convex(subject: Sequence[Point2], clip: Sequence[Point2]) -> list[Point2]:
    output = list(subject)
    orientation = 1.0 if _signed_area(clip) >= 0 else -1.0
    for i, edge_a in enumerate(clip):
        edge_b = clip[(i + 1) % len(clip)]
        source, output = output, []
        if not source:
            break
        previous = source[-1]
        previous_value = orientation * _cross(edge_a, edge_b, previous)
        for current in source:
            current_value = orientation * _cross(edge_a, edge_b, current)
            if (previous_value >= -_EPS) != (current_value >= -_EPS):
                denominator = previous_value - current_value
                if abs(denominator) > _EPS:
                    t = previous_value / denominator
                    output.append((previous[0] + t * (current[0] - previous[0]), previous[1] + t * (current[1] - previous[1])))
            if current_value >= -_EPS:
                output.append(current)
            previous, previous_value = current, current_value
    cleaned: list[Point2] = []
    for p in output:
        if not cleaned or (p[0] - cleaned[-1][0]) ** 2 + (p[1] - cleaned[-1][1]) ** 2 > _EPS ** 2:
            cleaned.append(p)
    if len(cleaned) > 1 and (cleaned[0][0] - cleaned[-1][0]) ** 2 + (cleaned[0][1] - cleaned[-1][1]) ** 2 <= _EPS ** 2:
        cleaned.pop()
    return cleaned


def _plane_height(point: Point2, facet: Sequence[tuple[Point2, float]]) -> float:
    (a, za), (b, zb), (c, zc) = facet
    denominator = _cross(a, b, c)
    if abs(denominator) <= _EPS:
        raise ValueError("terrain facet is degenerate")
    wa = _cross(b, c, point) / denominator
    wb = _cross(c, a, point) / denominator
    return wa * za + wb * zb + (1.0 - wa - wb) * zc


@dataclass(frozen=True)
class ConformanceCoverage:
    source_area_m2: float
    emitted_area_m2: float
    no_data_area_m2: float
    outside_grid_area_m2: float
    area_balance_error_m2: float
    emitted_triangle_count: int


def conform_triangle_with_coverage(
    triangle: Triangle2,
    terrain: TerrainGrid,
    clearance: float = 0.30,
) -> tuple[tuple[Triangle3, ...], ConformanceCoverage]:
    """Conform one source triangle and account for every square metre.

    The source footprint is partitioned into emitted terrain-covered area,
    terrain cells omitted by the runtime NoData rule, and area outside the
    available terrain grid. Any unexplained area-balance error is reported.
    """
    if not isfinite(clearance) or clearance < 0:
        raise ValueError("clearance must be finite and non-negative")
    if len(triangle) != 3 or any(not isfinite(v) for p in triangle for v in p):
        raise ValueError("road triangle must contain three finite 2D points")
    source_area = abs(_signed_area(triangle))
    if source_area <= _EPS:
        return (), ConformanceCoverage(source_area, 0.0, 0.0, 0.0, 0.0, 0)

    cols = [(p[0] - terrain.origin_east) / terrain.spacing_east for p in triangle]
    rows = [(terrain.origin_north - p[1]) / terrain.spacing_north for p in triangle]
    c0, c1 = max(0, floor(min(cols))), min(terrain.width - 2, floor(max(cols)))
    r0, r1 = max(0, floor(min(rows))), min(terrain.height - 2, floor(max(rows)))
    result: list[Triangle3] = []
    inside_grid_area = 0.0
    no_data_area = 0.0
    emitted_area = 0.0

    if c0 <= c1 and r0 <= r1:
        for row in range(r0, r1 + 1):
            for col in range(c0, c1 + 1):
                tl, ztl = terrain.vertex(col, row)
                tr, ztr = terrain.vertex(col + 1, row)
                bl, zbl = terrain.vertex(col, row + 1)
                br, zbr = terrain.vertex(col + 1, row + 1)
                facets = (
                    ((tl, ztl), (bl, zbl), (tr, ztr)),
                    ((tr, ztr), (bl, zbl), (br, zbr)),
                )
                cell_has_nodata = any(z is None for z in (ztl, ztr, zbl, zbr))
                for facet in facets:
                    polygon = _clip_convex(triangle, tuple(p for p, _ in facet))
                    facet_area = abs(_signed_area(polygon)) if len(polygon) >= 3 else 0.0
                    if facet_area <= _EPS:
                        continue
                    inside_grid_area += facet_area
                    if cell_has_nodata:
                        no_data_area += facet_area
                        continue
                    typed_facet = tuple((p, float(z)) for p, z in facet)
                    anchor = polygon[0]
                    for i in range(1, len(polygon) - 1):
                        points = (anchor, polygon[i], polygon[i + 1])
                        piece_area = abs(_signed_area(points))
                        if piece_area <= _EPS:
                            continue
                        result.append(tuple(
                            (x, y, _plane_height((x, y), typed_facet) + clearance)
                            for x, y in points
                        ))
                        emitted_area += piece_area

    outside_area = max(0.0, source_area - inside_grid_area)
    balance_error = abs(source_area - emitted_area - no_data_area - outside_area)
    report = ConformanceCoverage(
        source_area_m2=source_area,
        emitted_area_m2=emitted_area,
        no_data_area_m2=no_data_area,
        outside_grid_area_m2=outside_area,
        area_balance_error_m2=balance_error,
        emitted_triangle_count=len(result),
    )
    return tuple(result), report


def conform_triangle(
    triangle: Triangle2,
    terrain: TerrainGrid,
    clearance: float = 0.30,
) -> tuple[Triangle3, ...]:
    """Compatibility wrapper returning only emitted triangles.

    New production callers should use conform_triangle_with_coverage so
    NoData and outside-grid omissions cannot be silently discarded.
    """
    triangles, _ = conform_triangle_with_coverage(triangle, terrain, clearance)
    return triangles
