from __future__ import annotations

import unittest

from scripts.world.tile_lod_selection import TileLODSelectionError, select_tile_lod


LEVELS = [
    {"lod_id": "lod0", "tolerance_m": 0.0},
    {"lod_id": "lod1", "tolerance_m": 0.5},
    {"lod_id": "lod2", "tolerance_m": 2.0},
    {"lod_id": "lod3", "tolerance_m": 8.0},
]


class TileLODSelectionTests(unittest.TestCase):
    def select(self, distance, **kwargs):
        options = dict(camera_distance_m=distance, viewport_height_px=1000,
                       vertical_fov_degrees=90, max_screen_error_px=2.0)
        options.update(kwargs)
        return select_tile_lod(LEVELS, **options)

    def test_selects_coarsest_lod_within_pixel_error_budget(self):
        self.assertEqual(self.select(1000)["selected_lod_id"], "lod2")
        self.assertEqual(self.select(2000)["selected_lod_id"], "lod3")

    def test_close_camera_requires_finer_geometry(self):
        self.assertEqual(self.select(100)["selected_lod_id"], "lod0")
        self.assertEqual(self.select(200)["selected_lod_id"], "lod1")

    def test_coarsening_requires_hysteresis_margin(self):
        held = self.select(2000, previous_lod_id="lod2")
        self.assertEqual(held["selected_lod_id"], "lod2")
        self.assertEqual(held["reason"], "held_previous_lod_with_hysteresis")
        coarsened = self.select(2300, previous_lod_id="lod2")
        self.assertEqual(coarsened["selected_lod_id"], "lod3")
        self.assertEqual(coarsened["reason"], "coarsened_with_hysteresis_margin")

    def test_refinement_waits_until_previous_lod_exceeds_outer_threshold(self):
        held = self.select(1900, previous_lod_id="lod3")
        self.assertEqual(held["selected_lod_id"], "lod3")
        refined = self.select(1800, previous_lod_id="lod3")
        self.assertEqual(refined["selected_lod_id"], "lod2")
        self.assertEqual(refined["reason"], "refined_after_error_threshold")

    def test_equal_or_single_level_policy_is_deterministic(self):
        result = select_tile_lod([{"lod_id": "only", "tolerance_m": 0.0}],
            camera_distance_m=1, viewport_height_px=100, vertical_fov_degrees=60,
            max_screen_error_px=1)
        self.assertEqual(result["selected_lod_id"], "only")

    def test_rejects_invalid_camera_and_screen_inputs(self):
        for options in [
            {"camera_distance_m": 0}, {"viewport_height_px": 0},
            {"vertical_fov_degrees": 179}, {"max_screen_error_px": -1},
            {"hysteresis_ratio": 1.0},
        ]:
            with self.subTest(options=options), self.assertRaises(TileLODSelectionError):
                self.select(100, **options)

    def test_rejects_invalid_lod_levels_and_previous_state(self):
        with self.assertRaises(TileLODSelectionError):
            select_tile_lod([], camera_distance_m=100, viewport_height_px=1000,
                vertical_fov_degrees=90, max_screen_error_px=2)
        with self.assertRaises(TileLODSelectionError):
            select_tile_lod([{"lod_id": "lod1", "tolerance_m": 1},
                             {"lod_id": "lod0", "tolerance_m": 0}],
                camera_distance_m=100, viewport_height_px=1000,
                vertical_fov_degrees=90, max_screen_error_px=2)
        with self.assertRaises(TileLODSelectionError):
            self.select(100, previous_lod_id="unknown")


if __name__ == "__main__":
    unittest.main()
