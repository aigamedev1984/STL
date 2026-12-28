import unittest

from scripts.research.inspect_usgs_2012_lidar import bounds_intersect, projected_ring_bounds, tile_url


class Usgs2012LidarInventoryTests(unittest.TestCase):
    def test_tile_url_is_stable_and_validates_range(self):
        self.assertTrue(tile_url(1).endswith("USGS_LPC_MO_STLOUIS_2012_000001.laz"))
        self.assertTrue(tile_url(99).endswith("USGS_LPC_MO_STLOUIS_2012_000099.laz"))
        for value in (0, 100, -1, True):
            with self.assertRaises(ValueError):
                tile_url(value)

    def test_selected_tile_numbers_are_validated_by_url_contract(self):
        self.assertTrue(tile_url(54).endswith("_000054.laz"))
        self.assertTrue(tile_url(55).endswith("_000055.laz"))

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


    def test_fetch_range_timeout_is_configurable(self):
        import inspect
        from scripts.research.inspect_laz_header import fetch_range
        self.assertIn("timeout_seconds", inspect.signature(fetch_range).parameters)

    def test_fetch_range_timeout_and_retry_controls_are_configurable(self):
        import inspect
        from scripts.research.inspect_laz_header import fetch_range
        parameters = inspect.signature(fetch_range).parameters
        self.assertEqual(parameters["timeout_seconds"].default, 60)
        self.assertEqual(parameters["max_attempts"].default, 4)

    def test_projected_ring_bounds_densifies_and_preserves_envelope(self):
        ring = [[0, 0], [2, 0], [2, 1], [0, 1], [0, 0]]
        bounds = projected_ring_bounds(ring, lambda x, y: (x, y), subdivisions=2)
        self.assertEqual(bounds, {"minX": 0.0, "minY": 0.0, "maxX": 2.0, "maxY": 1.0})

    def test_projected_ring_bounds_rejects_open_ring(self):
        with self.assertRaises(ValueError):
            projected_ring_bounds([[0, 0], [1, 0], [1, 1]], lambda x, y: (x, y))

    def test_bounds_do_not_intersect_when_separated(self):
        self.assertFalse(bounds_intersect(
            {"minX": 0, "minY": 0, "maxX": 1, "maxY": 1},
            {"minX": 1.01, "minY": 0, "maxX": 2, "maxY": 1},
        ))


if __name__ == "__main__":
    unittest.main()
