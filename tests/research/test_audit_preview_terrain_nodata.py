from __future__ import annotations

from scripts.research.audit_preview_terrain_nodata import connected_components


def test_connected_components_uses_eight_neighbor_connectivity_and_orders_largest_first():
    width, height = 5, 4
    mask = [False] * (width * height)
    for row, col in ((0, 0), (1, 1), (1, 2), (2, 2), (3, 4)):
        mask[row * width + col] = True

    components = connected_components(mask, width, height)

    assert [item["pixel_count"] for item in components] == [4, 1]
    assert components[0]["row_min"] == 0
    assert components[0]["row_max"] == 2
    assert components[0]["col_min"] == 0
    assert components[0]["col_max"] == 2
    assert components[0]["touches_grid_edge"] is True
    assert components[1]["touches_grid_edge"] is True


def test_connected_components_identifies_interior_voids():
    width, height = 5, 5
    mask = [False] * (width * height)
    mask[2 * width + 2] = True

    components = connected_components(mask, width, height)

    assert len(components) == 1
    assert components[0]["pixel_count"] == 1
    assert components[0]["touches_grid_edge"] is False


def test_connected_components_rejects_invalid_dimensions():
    try:
        connected_components([True], 2, 2)
    except ValueError as error:
        assert "dimensions" in str(error)
    else:
        raise AssertionError("invalid mask dimensions should fail closed")
