from __future__ import annotations

import unittest

from scripts.research.audit_preview_terrain_nodata import connected_components


class PreviewTerrainNoDataAuditTests(unittest.TestCase):
    def test_connected_components_uses_eight_neighbor_connectivity_and_orders_largest_first(self):
        width, height = 5, 4
        mask = [False] * (width * height)
        for row, col in ((0, 0), (1, 1), (1, 2), (2, 2), (3, 4)):
            mask[row * width + col] = True

        components = connected_components(mask, width, height)

        self.assertEqual([item["pixel_count"] for item in components], [4, 1])
        self.assertEqual(components[0]["row_min"], 0)
        self.assertEqual(components[0]["row_max"], 2)
        self.assertEqual(components[0]["col_min"], 0)
        self.assertEqual(components[0]["col_max"], 2)
        self.assertTrue(components[0]["touches_grid_edge"])
        self.assertTrue(components[1]["touches_grid_edge"])

    def test_connected_components_identifies_interior_voids(self):
        width, height = 5, 5
        mask = [False] * (width * height)
        mask[2 * width + 2] = True

        components = connected_components(mask, width, height)

        self.assertEqual(len(components), 1)
        self.assertEqual(components[0]["pixel_count"], 1)
        self.assertFalse(components[0]["touches_grid_edge"])

    def test_connected_components_rejects_invalid_dimensions(self):
        with self.assertRaisesRegex(ValueError, "dimensions"):
            connected_components([True], 2, 2)


if __name__ == "__main__":
    unittest.main()
