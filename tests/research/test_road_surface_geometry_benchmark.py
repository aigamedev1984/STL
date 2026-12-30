"""Correctness gates for the Stage 1 road-surface geometry benchmark."""
from __future__ import annotations

import unittest

from scripts.research.benchmark_road_surface_geometry import benchmark


class RoadSurfaceGeometryBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark()

    def test_all_fixtures_have_valid_deterministic_surfaces(self):
        for name, result in self.report["fixtures"].items():
            with self.subTest(fixture=name):
                self.assertTrue(result["union_valid"])
                self.assertTrue(result["deterministic_normalized_wkb"])
                self.assertGreater(result["union_area_m2"], 0)
                self.assertEqual(result["constrained"]["invalid_triangle_count"], 0)

    def test_constrained_triangulation_covers_surface_without_exterior_area(self):
        for name, result in self.report["fixtures"].items():
            with self.subTest(fixture=name):
                metrics = result["constrained"]
                self.assertGreater(metrics["triangle_count"], 0)
                self.assertLessEqual(metrics["outside_area_m2"], 1e-7)
                self.assertLessEqual(metrics["absolute_area_error_m2"], 1e-6)

    def test_hole_is_preserved_by_constrained_triangulation(self):
        result = self.report["fixtures"]["polygon_with_hole"]
        self.assertAlmostEqual(result["union_area_m2"], 976.0, places=7)
        self.assertLessEqual(result["constrained"]["outside_area_m2"], 1e-7)
        self.assertAlmostEqual(
            result["constrained"]["triangle_area_m2"], 976.0, places=6
        )

    def test_separate_parallel_corridors_remain_separate(self):
        result = self.report["fixtures"]["closely_spaced_parallel"]
        self.assertEqual(result["union_component_count"], 2)

    def test_unconstrained_triangulation_control_exposes_acute_boundary_failure(self):
        acute = self.report["fixtures"]["acute_junction"]
        self.assertGreater(
            acute["unconstrained_fully_contained"]["absolute_area_error_m2"], 1.0
        )
        self.assertLessEqual(acute["constrained"]["absolute_area_error_m2"], 1e-6)

    def test_real_osm_preview_junction_samples_preserve_source_topology(self):
        source = self.report["osm_preview_source"]
        self.assertEqual(source["license"], "ODbL-1.0")
        self.assertEqual(source["coordinate_reference"], "EPSG:6344")
        self.assertEqual(source["group_count"], 6)
        for index in range(1, 7):
            result = self.report["fixtures"][f"osm_preview_junction_{index}"]
            with self.subTest(junction=index):
                self.assertGreaterEqual(len(result["source_way_ids"]), 3)
                self.assertLessEqual(result["junction_position_spread_m"], 0.05)
                self.assertLessEqual(result["constrained"]["absolute_area_error_m2"], 1e-6)

    def test_iterative_union_matches_unary_union(self):
        for name, result in self.report["fixtures"].items():
            if name == "polygon_with_hole":
                continue
            with self.subTest(fixture=name):
                self.assertTrue(result["iterative_union_control"]["valid"])
                self.assertLessEqual(
                    result["iterative_union_control"]["symmetric_difference_area_m2"],
                    1e-7,
                )
                self.assertIn("constrained_triangulation", result["stage_timings_ms"])


if __name__ == "__main__":
    unittest.main()
