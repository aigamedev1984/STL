import unittest
import numpy as np
from shapely import STRtree
from shapely.geometry import box

from scripts.research.refine_fema_residential_candidates import classify_candidate_geometry


class CandidateGeometryTests(unittest.TestCase):
    def classify(self, sources):
        geometries = np.asarray([item[1] for item in sources], dtype=object)
        return classify_candidate_geometry(
            box(0, 0, 10, 10),
            geometries,
            STRtree(geometries),
            [item[0] for item in sources],
            [item[2] for item in sources],
        )

    def test_exact_duplicate(self):
        result = self.classify([("same", box(0, 0, 10, 10), "microsoft")])
        self.assertEqual(result["gap_review_class"], "strong_duplicate")
        self.assertEqual(result["best_existing_footprint_iou"], 1.0)

    def test_possible_overlap(self):
        result = self.classify([("overlap", box(5, 0, 15, 10), "osm")])
        self.assertEqual(result["gap_review_class"], "possible_overlap_review")
        self.assertEqual(result["best_existing_candidate_coverage"], 0.5)

    def test_near_adjacent_bands(self):
        self.assertEqual(self.classify([("a", box(10.5, 0, 20.5, 10), "osm")])["gap_review_class"], "near_adjacent_under_1m")
        self.assertEqual(self.classify([("b", box(12, 0, 22, 10), "osm")])["gap_review_class"], "near_adjacent_1_to_5m")
        self.assertEqual(self.classify([("c", box(17, 0, 27, 10), "osm")])["gap_review_class"], "gap_candidate_5_to_10m")

    def test_no_source_within_search_distance(self):
        result = self.classify([("far", box(25, 0, 35, 10), "microsoft")])
        self.assertEqual(result["gap_review_class"], "gap_candidate_over_10m")
        self.assertIsNone(result["nearest_existing_footprint_distance_m"])

    def test_invalid_candidate_is_rejected(self):
        with self.assertRaises(ValueError):
            classify_candidate_geometry(box(0, 0, 0, 0), np.asarray([], dtype=object), STRtree([]), [], [])


if __name__ == "__main__":
    unittest.main()
