import copy
import pytest

from scripts.research.validate_terrain_road_frame import (
    TerrainRoadFrameError,
    validate_local_frame_contract,
)


def preview_documents():
    anchor = {
        "longitude": -90.184914,
        "latitude": 38.624523,
        "name": "Gateway Arch site-level locator",
        "source": "Library of Congress HAER MO-40",
        "source_url": "https://www.loc.gov/item/mo1124/",
    }
    road = {
        "coordinate_reference": {
            "projected": "EPSG:6344",
            "axis_order": ["east", "north"],
        },
        "preview_frame": {"anchor": anchor},
    }
    terrain = {
        "coordinate_reference": {
            "horizontal": "EPSG:6344",
            "horizontal_axis_order": ["east", "north"],
        },
        "preview_frame": {
            "anchor": anchor,
            "anchor_easting": 745000.0,
            "anchor_northing": 4280000.0,
        },
    }
    return road, terrain


def test_preview_road_and_terrain_share_anchor_provenance_and_axis_order():
    road, terrain = preview_documents()
    result = validate_local_frame_contract(road, terrain)
    assert result["status"] == "passed"
    assert result["anchor_delta_m"] == 0.0


def test_ir_numeric_anchor_must_match_terrain_header_within_one_centimetre():
    _, terrain = preview_documents()
    road = {
        "coordinate_reference": {
            "projected": "EPSG:6344",
            "axis_order": ["east", "north"],
            "anchor_projected_m": [745000.005, 4280000.0],
        }
    }
    assert validate_local_frame_contract(road, terrain)["status"] == "passed"
    road["coordinate_reference"]["anchor_projected_m"][0] += 0.02
    with pytest.raises(TerrainRoadFrameError, match="origins differ"):
        validate_local_frame_contract(road, terrain)


def test_frame_validator_rejects_wrong_crs_axis_or_anchor_identity():
    road, terrain = preview_documents()
    wrong_crs = copy.deepcopy(road)
    wrong_crs["coordinate_reference"]["projected"] = "EPSG:26915"
    with pytest.raises(TerrainRoadFrameError, match="EPSG:6344"):
        validate_local_frame_contract(wrong_crs, terrain)

    wrong_axis = copy.deepcopy(road)
    wrong_axis["coordinate_reference"]["axis_order"] = ["north", "east"]
    with pytest.raises(TerrainRoadFrameError, match="axis order"):
        validate_local_frame_contract(wrong_axis, terrain)

    wrong_anchor = copy.deepcopy(road)
    wrong_anchor["preview_frame"]["anchor"]["name"] = "different anchor"
    with pytest.raises(TerrainRoadFrameError, match="anchor provenance"):
        validate_local_frame_contract(wrong_anchor, terrain)
