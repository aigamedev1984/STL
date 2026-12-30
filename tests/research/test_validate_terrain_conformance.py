import math

import pytest

from scripts.research.terrain_facet_conformance import TerrainGrid, conform_triangle
from scripts.research.validate_terrain_conformance import (
    normalize_float32_nodata,
    validate_conformed_triangles,
)


def test_independent_validator_accepts_facet_split_output_and_reports_residuals():
    grid = TerrainGrid(3, 3, 0, 2, 1, 1, [0.0, 1.0, 2.0, 2.0, 3.0, 4.0, 4.0, 5.0, 6.0])
    source = ((0.1, 1.9), (1.8, 1.9), (0.1, 0.2))
    output = conform_triangle(source, grid, 0.3)
    report = validate_conformed_triangles(output, grid, 0.3)
    assert report.triangle_count == len(output)
    assert report.horizontal_area_m2 == pytest.approx(1.445)
    assert report.max_vertical_residual_m < 1e-10
    assert report.p95_vertical_residual_m < 1e-10


def test_validator_rejects_vertical_error_not_reported_by_compiler():
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0.0, 0.0, 0.0, 10.0])
    output = conform_triangle(((0.1, 0.9), (0.4, 0.9), (0.1, 0.6)), grid)
    corrupted = (output[0][:2] + ((output[0][2][0], output[0][2][1], output[0][2][2] + 0.05),),)
    with pytest.raises(ValueError, match="vertical residual"):
        validate_conformed_triangles(corrupted, grid)


def test_validator_rejects_triangle_crossing_terrain_diagonal():
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0.0, 0.0, 0.0, 10.0])
    crossing = (((0.1, 0.9, 0.3), (0.9, 0.1, 0.3), (0.1, 0.1, 0.3)),)
    with pytest.raises(ValueError, match="diagonal"):
        validate_conformed_triangles(crossing, grid)


def test_validator_rejects_no_data_and_degenerate_triangles():
    grid = TerrainGrid(2, 2, 0, 1, 1, 1, [0.0, 0.0, 0.0, None])
    triangle = (((0.7, 0.3, 0.3), (0.9, 0.3, 0.3), (0.7, 0.1, 0.3)),)
    with pytest.raises(ValueError, match="NoData"):
        validate_conformed_triangles(triangle, grid)
    with pytest.raises(ValueError, match="degenerate"):
        validate_conformed_triangles((((0, 0, 0), (1, 1, 1), (2, 2, 2)),), grid)


def test_float32_nan_nodata_is_normalized_but_infinity_is_rejected():
    assert normalize_float32_nodata([1.0, math.nan, 2.0]) == (1.0, None, 2.0)
    with pytest.raises(ValueError, match="infinity"):
        normalize_float32_nodata([0.0, math.inf])

def test_runtime_preview_local_frame_float32_quantization_is_below_one_millimetre():
    import struct

    def f32(value):
        return struct.unpack("<f", struct.pack("<f", value))[0]

    # The checked-in terrain preview uses a local frame around +/-1,100 m,
    # not absolute UTM coordinates. Verify all three position axes and the
    # base-adjusted elevation remain sub-millimetre after BufferAttribute storage.
    samples = (-1100.0, -995.4543, -8.5 - 17.5845, 0.0, 1080.464, 1100.0)
    maximum_error = max(abs(f32(value) - value) for value in samples)
    assert maximum_error < 0.001
