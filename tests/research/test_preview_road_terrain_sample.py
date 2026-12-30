import pytest

from scripts.research.validate_preview_road_terrain_sample import build_real_preview_sample


def test_real_st_louis_preview_roads_conform_to_checked_in_terrain():
    result = build_real_preview_sample(max_segments=128)
    assert result["status"] == "passed"
    assert result["road_segment_count"] == 128
    assert result["emitted_triangle_count"] >= result["source_triangle_count"]
    assert result["coverage_ratio"] == pytest.approx(1.0, abs=1e-7)
    assert result["max_vertical_residual_m"] <= 0.01
