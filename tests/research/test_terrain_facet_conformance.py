import math
import pytest

from scripts.research.terrain_facet_conformance import TerrainGrid, conform_triangle


def area_xy(triangle):
    (ax, ay, _), (bx, by, _), (cx, cy, _) = triangle
    return abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) * 0.5


def test_flat_terrain_preserves_road_triangle_area_and_clearance():
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [4, 4, 4, 4])
    source = ((0.1, 0.9), (0.9, 0.9), (0.1, 0.1))
    result = conform_triangle(source, grid, 0.3)
    assert result
    assert sum(area_xy(t) for t in result) == pytest.approx(0.32)
    assert all(p[2] == pytest.approx(4.3) for tri in result for p in tri)


def test_road_triangle_is_split_at_terrain_cell_diagonal():
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0, 0, 0, 10])
    source = ((-0.2, 1.2), (1.2, 1.2), (0.5, -0.2))
    result = conform_triangle(source, grid, 0.3)
    assert len(result) >= 2
    for tri in result:
        diagonal_values = [p[0] + (1 - p[1]) - 1 for p in tri]
        assert min(diagonal_values) >= -1e-8 or max(diagonal_values) <= 1e-8


def test_non_planar_saddle_uses_rendered_piecewise_triangles_not_bilinear():
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0, 0, 0, 10])
    # This road triangle is wholly inside the second terrain facet.
    source = ((0.75, 0.25), (0.95, 0.25), (0.75, 0.05))
    result = conform_triangle(source, grid, 0)
    assert len(result) == 1
    # On the second facet, z = 10 * (col + row - 1).
    for east, north, height in result[0]:
        assert height == pytest.approx(10 * (east - north))


def test_no_data_facet_is_not_interpolated():
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0, 0, 0, None])
    # This triangle lies wholly in the second facet, which includes the
    # bottom-right NoData sample. The first facet remains independently valid.
    source = ((0.7, 0.3), (0.9, 0.3), (0.7, 0.1))
    result = conform_triangle(source, grid)
    assert result == ()


def test_rejects_invalid_grid_and_road_coordinates():
    with pytest.raises(ValueError):
        TerrainGrid(1, 2, 0, 1, 1, 1, [0, 0])
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0, 0, 0, 0])
    with pytest.raises(ValueError):
        conform_triangle(((0, 0), (math.inf, 0), (0, 1)), grid)



def test_projected_city_coordinates_preserve_small_polygon_area():
    # EPSG:6344 coordinates are large in magnitude. A 18 m by 18 m
    # right triangle must retain its exact horizontal area after clipping.
    east = 600_000.0
    north = 4_300_000.0
    grid = TerrainGrid(3, 3, east, north, 10, 10, [2.0] * 9)
    source = ((east + 1, north - 1), (east + 19, north - 1), (east + 1, north - 19))
    result = conform_triangle(source, grid, 0.25)
    assert result
    assert sum(area_xy(t) for t in result) == pytest.approx(162.0, abs=1e-8)
    assert all(p[2] == pytest.approx(2.25) for tri in result for p in tri)


def test_triangle_crossing_multiple_cells_preserves_covered_area():
    grid = TerrainGrid(4, 4, 100, 300, 10, 10, [float(i % 7) for i in range(16)])
    source = ((101, 299), (129, 299), (101, 271))
    result = conform_triangle(source, grid, 0.3)
    assert len(result) >= 8
    assert sum(area_xy(t) for t in result) == pytest.approx(392.0, abs=1e-8)


def test_exact_grid_edge_boundary_does_not_duplicate_positive_area():
    grid = TerrainGrid(3, 3, 0, 20, 10, 10, [0.0] * 9)
    # The road triangle's west edge lies exactly on the shared x=10 grid line.
    source = ((10, 19), (19, 19), (10, 11))
    result = conform_triangle(source, grid, 0.3)
    assert result
    assert sum(area_xy(t) for t in result) == pytest.approx(36.0, abs=1e-8)


def test_runtime_nodata_rule_omits_both_facets_of_partial_cell():
    # terrainPreview.ts omits the entire cell if any of its four corners is
    # NoData. The road lies in the otherwise-valid first facet.
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0.0, 0.0, 0.0, None])
    source = ((0.1, 0.9), (0.4, 0.9), (0.1, 0.6))
    assert conform_triangle(source, grid) == ()


def test_coverage_report_accounts_for_partial_no_data_cell_without_hiding_area():
    from scripts.research.terrain_facet_conformance import conform_triangle_with_coverage

    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0.0, 0.0, 0.0, None])
    # The source triangle covers the complete cell. Runtime omits both facets.
    source = ((0.0, 1.0), (1.0, 1.0), (0.0, 0.0))
    triangles, report = conform_triangle_with_coverage(source, grid)
    assert triangles == ()
    assert report.source_area_m2 == pytest.approx(0.5)
    assert report.emitted_area_m2 == pytest.approx(0.0)
    assert report.no_data_area_m2 == pytest.approx(0.5)
    assert report.outside_grid_area_m2 == pytest.approx(0.0)
    assert report.area_balance_error_m2 < 1e-10


def test_coverage_report_separates_outside_grid_area_from_valid_emission():
    from scripts.research.terrain_facet_conformance import conform_triangle_with_coverage

    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [2.0, 2.0, 2.0, 2.0])
    source = ((-0.5, 1.0), (0.5, 1.0), (-0.5, 0.0))
    triangles, report = conform_triangle_with_coverage(source, grid)
    assert triangles
    assert report.source_area_m2 == pytest.approx(0.5)
    assert report.emitted_area_m2 == pytest.approx(0.125)
    assert report.no_data_area_m2 == pytest.approx(0.0)
    assert report.outside_grid_area_m2 == pytest.approx(0.375)
    assert report.area_balance_error_m2 < 1e-10


def test_coverage_report_partitions_mixed_valid_no_data_and_outside_area():
    from scripts.research.terrain_facet_conformance import conform_triangle_with_coverage

    grid = TerrainGrid(4, 2, 0, 1, 1, 1, [
        0.0, 0.0, 0.0, 0.0,
        0.0, 0.0, None, 0.0,
    ])
    source = ((-0.5, 1.0), (2.5, 1.0), (-0.5, 0.0))
    _, report = conform_triangle_with_coverage(source, grid)
    assert report.source_area_m2 == pytest.approx(1.5)
    assert report.emitted_area_m2 > 0
    assert report.no_data_area_m2 > 0
    assert report.outside_grid_area_m2 > 0
    assert report.source_area_m2 == pytest.approx(
        report.emitted_area_m2 + report.no_data_area_m2 + report.outside_grid_area_m2,
        abs=1e-9,
    )
    assert report.area_balance_error_m2 < 1e-9
