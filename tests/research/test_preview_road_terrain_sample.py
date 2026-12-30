import pytest

from scripts.research.validate_preview_road_terrain_sample import build_real_preview_sample


def test_real_st_louis_preview_roads_conform_and_account_for_all_source_area():
    result = build_real_preview_sample(max_segments=128)
    assert result["status"] == "passed"
    assert result["road_segment_count"] == 128
    assert result["emitted_triangle_count"] >= result["source_triangle_count"]
    assert result["coverage_ratio"] <= 1.0 + 1e-7
    assert result["no_data_omitted_area_m2"] >= 0.0
    assert result["outside_grid_omitted_area_m2"] >= 0.0
    assert result["accounted_area_m2"] == pytest.approx(
        result["source_area_m2"], abs=1e-7
    )
    assert result["area_balance_error_m2"] <= 1e-7
    assert result["max_vertical_residual_m"] <= 0.01
    assert result["coordinate_frame_validation"]["status"] == "passed"
    assert result["coordinate_frame_validation"]["anchor_delta_m"] == 0.0
