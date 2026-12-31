from __future__ import annotations

import unittest
from collections import defaultdict

from scripts.research.validate_road_surface_tile_seams import (
    compare_boundary_segments,
    _extract_tile_boundary_edges,
)


class RoadSurfaceTileSeamTests(unittest.TestCase):
    def test_identical_boundary_segments_pass(self):
        result = compare_boundary_segments(
            [(0.0, 5.0, 10.0, 11.0)],
            [(0.0, 5.0, 10.0, 11.0)],
        )
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["mismatch_interval_count"], 0)

    def test_different_triangulation_subdivision_passes(self):
        result = compare_boundary_segments(
            [(0.0, 4.0, 2.0, 6.0)],
            [(0.0, 2.0, 2.0, 4.0), (2.0, 4.0, 4.0, 6.0)],
        )
        self.assertEqual(result["status"], "passed")
        self.assertAlmostEqual(result["max_vertical_residual_m"], 0.0)

    def test_missing_boundary_coverage_fails(self):
        result = compare_boundary_segments(
            [(0.0, 5.0, 2.0, 2.0)],
            [(0.0, 3.0, 2.0, 2.0)],
        )
        self.assertEqual(result["status"], "failed")
        self.assertGreater(result["unmatched_boundary_length_m"], 1.9)

    def test_vertical_discontinuity_fails(self):
        result = compare_boundary_segments(
            [(0.0, 5.0, 2.0, 2.0)],
            [(0.0, 5.0, 2.03, 2.03)],
        )
        self.assertEqual(result["status"], "failed")
        self.assertGreater(result["max_vertical_residual_m"], 0.01)

    def test_reversed_duplicate_and_sub_centimetre_sliver_are_ignored(self):
        result = compare_boundary_segments(
            [
                (0.0, 5.0, 10.0, 11.0),
                (5.0001, 0.0001, 11.0001, 10.0001),
                (4.9999, 5.0001, 11.0, 11.0),
            ],
            [(0.0, 5.0, 10.0, 11.0)],
        )
        self.assertEqual(result["status"], "passed")

    def test_threejs_negative_north_is_converted_to_projected_north(self):
        tile = {
            "tile_x": 0,
            "tile_y": 0,
            "bounds_local_m": [0.0, 0.0, 500.0, 500.0],
            "vertex_count": 3,
        }
        payload = {
            "positions_east_up_minus_north": [
                500.0, 5.0, -100.0,
                500.0, 6.0, -110.0,
                490.0, 5.5, -105.0,
            ],
            "surfaces": [{"start_vertex": 0, "vertex_count": 3}],
        }
        edges = defaultdict(set)
        _extract_tile_boundary_edges(tile, payload, edges)
        self.assertEqual(len(edges[(0, 0, "E")]), 1)
        segment = next(iter(edges[(0, 0, "E")]))
        self.assertEqual(segment, (100.0, 110.0, 5.0, 6.0))


if __name__ == "__main__":
    unittest.main()
