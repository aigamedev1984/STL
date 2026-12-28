import unittest

from scripts.research.inspect_usgs_2012_lidar import bounds_intersect, tile_url


class Usgs2012LidarInventoryTests(unittest.TestCase):
    def test_tile_url_is_stable_and_validates_range(self):
        self.assertTrue(tile_url(1).endswith("USGS_LPC_MO_STLOUIS_2012_000001.laz"))
        self.assertTrue(tile_url(99).endswith("USGS_LPC_MO_STLOUIS_2012_000099.laz"))
        for value in (0, 100, -1, True):
            with self.assertRaises(ValueError):
                tile_url(value)

    def test_bounds_intersect_inclusive_at_shared_edge(self):
        a = {"minX": 0, "minY": 0, "maxX": 10, "maxY": 10}
        b = {"minX": 10, "minY": 2, "maxX": 20, "maxY": 8}
        self.assertTrue(bounds_intersect(a, b))

    def test_bounds_reject_inverted_or_non_finite_values(self):
        with self.assertRaises(ValueError):
            bounds_intersect(
                {"minX": 2, "minY": 0, "maxX": 1, "maxY": 1},
                {"minX": 0, "minY": 0, "maxX": 1, "maxY": 1},
            )
        with self.assertRaises(ValueError):
            bounds_intersect(
                {"minX": 0, "minY": 0, "maxX": float("inf"), "maxY": 1},
                {"minX": 0, "minY": 0, "maxX": 1, "maxY": 1},
            )

    def test_bounds_do_not_intersect_when_separated(self):
        self.assertFalse(bounds_intersect(
            {"minX": 0, "minY": 0, "maxX": 1, "maxY": 1},
            {"minX": 1.01, "minY": 0, "maxX": 2, "maxY": 1},
        ))


if __name__ == "__main__":
    unittest.main()
