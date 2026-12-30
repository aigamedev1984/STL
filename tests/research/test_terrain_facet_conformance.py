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
