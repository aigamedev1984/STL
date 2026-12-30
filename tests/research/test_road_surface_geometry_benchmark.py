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
            result["constrained"]["triangle_area_m2"], 984.0, places=6
        )

    def test_separate_parallel_corridors_remain_separate(self):
        result = self.report["fixtures"]["closely_spaced_parallel"]
        self.assertEqual(result["union_component_count"], 2)

    def test_unconstrained_triangulation_is_measured_as_a_control(self):
        for result in self.report["fixtures"].values():
            self.assertIn("unconstrained_fully_contained", result)
            self.assertGreaterEqual(
                result["unconstrained_fully_contained"]["triangle_count"], 0
            )


if __name__ == "__main__":
    unittest.main()
