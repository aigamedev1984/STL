import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.research.derive_lidar_roof_candidates import resolve_overlapping_footprint_matches, select_analysis_records

SPATIAL_DEPENDENCIES_AVAILABLE = (
    importlib.util.find_spec("shapely") is not None
    and importlib.util.find_spec("pyproj") is not None
    and importlib.util.find_spec("scipy") is not None
)


class RoofExtractionSelectionTests(unittest.TestCase):
    def test_overlapping_points_are_assigned_to_smallest_footprint_once(self):
        assigned_points, assigned_footprints, duplicate_matches, overlapping_points = (
            resolve_overlapping_footprint_matches(
                [0, 0, 0, 1, 2, 2],
                [2, 1, 0, 2, 0, 1],
                [5.0, 5.0, 10.0],
            )
        )
        self.assertEqual(assigned_points, [0, 1, 2])
        # Points 0 and 2 have equal-area ties; stable index 0 wins both.
        self.assertEqual(assigned_footprints, [0, 2, 0])
        self.assertEqual(duplicate_matches, 3)
        self.assertEqual(overlapping_points, 2)

    def test_overlap_assignment_handles_empty_matches(self):
        self.assertEqual(
            resolve_overlapping_footprint_matches([], [], [1.0]),
            ([], [], 0, 0),
        )

    def test_overlap_assignment_rejects_mismatched_match_arrays(self):
        with self.assertRaises(ValueError):
            resolve_overlapping_footprint_matches([0], [], [1.0])

    def test_parts_replace_parent_footprints(self):
        buildings = [
            {"id": "parent-a", "geometry": b"parent-a"},
            {"id": "parent-b", "geometry": b"parent-b"},
        ]
        parts = [
            {"id": "part-a1", "building_id": "parent-a", "geometry": b"part-a1"},
            {"id": "part-a2", "building_id": "parent-a", "geometry": b"part-a2"},
        ]
        selected, parents_with_parts = select_analysis_records(buildings, parts)
        self.assertEqual(parents_with_parts, {"parent-a"})
        self.assertEqual(
            [(feature_type, record["id"]) for feature_type, record in selected],
            [("building", "parent-b"), ("building_part", "part-a1"), ("building_part", "part-a2")],
        )

    def test_parent_is_retained_when_no_part_geometry_exists(self):
        buildings = [{"id": "parent-a", "geometry": b"parent-a"}]
        parts = [{"id": "part-a1", "building_id": "parent-a", "geometry": None}]
        selected, parents_with_parts = select_analysis_records(buildings, parts)
        self.assertEqual(parents_with_parts, set())
        self.assertEqual([(kind, record["id"]) for kind, record in selected], [("building", "parent-a")])

    def test_direct_script_help_resolves_local_research_modules(self):
        script = Path(__file__).resolve().parents[2] / "scripts" / "research" / "derive_lidar_roof_candidates.py"
        result = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--point-summary", result.stdout)


@unittest.skipUnless(SPATIAL_DEPENDENCIES_AVAILABLE, "Install pinned LiDAR roof extraction research dependencies")
class RoofExtractionSpatialTests(unittest.TestCase):
    def test_numpy_overlap_assignment_uses_vectorized_stable_smallest_area(self):
        import numpy as np

        assigned_points, assigned_footprints, duplicate_matches, overlapping_points = (
            resolve_overlapping_footprint_matches(
                np.asarray([0, 0, 0, 1, 2, 2], dtype=np.int64),
                np.asarray([2, 1, 0, 2, 0, 1], dtype=np.int64),
                [5.0, 5.0, 10.0],
            )
        )
        self.assertEqual(assigned_points.tolist(), [0, 1, 2])
        self.assertEqual(assigned_footprints.tolist(), [0, 2, 0])
        self.assertEqual(duplicate_matches, 3)
        self.assertEqual(overlapping_points, 2)

    def test_ground_grid_reads_class_two_points_from_las_tile(self):
        import laspy
        import numpy as np
        import tempfile
        from pathlib import Path

        from scripts.research.derive_lidar_roof_candidates import build_ground_grid

        header = laspy.LasHeader(point_format=6, version="1.4")
        header.scales = np.asarray([0.001, 0.001, 0.001])
        header.offsets = np.asarray([0.0, 0.0, 0.0])
        las = laspy.LasData(header)
        las.x = np.asarray([0.5, 2.5, 0.5, 2.5, 1.5])
        las.y = np.asarray([0.5, 0.5, 2.5, 2.5, 1.5])
        las.z = np.asarray([10.0, 10.1, 10.2, 10.3, 99.0])
        las.classification = np.asarray([2, 2, 2, 2, 1], dtype=np.uint8)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ground-test.las"
            las.write(path)
            tree, ground_z, summary = build_ground_grid(
                [path],
                (0.0, 0.0, 4.0, 4.0),
                2.0,
                10000,
            )
        self.assertEqual(summary["groundPointCountUsed"], 4)
        self.assertEqual(summary["validGroundCellCount"], 4)
        self.assertEqual(len(ground_z), 4)
        self.assertIsNotNone(tree)

    def test_extract_footprint_returns_initializes_overlap_state_and_counts_unique_points(self):
        import laspy
        import numpy as np
        import tempfile
        from pathlib import Path
        from shapely.geometry import box

        from scripts.research.derive_lidar_roof_candidates import (
            build_ground_grid,
            extract_footprint_returns,
        )

        header = laspy.LasHeader(point_format=6, version="1.4")
        header.scales = np.asarray([0.001, 0.001, 0.001])
        header.offsets = np.asarray([0.0, 0.0, 0.0])
        las = laspy.LasData(header)
        las.x = np.asarray([0.5, 2.5, 0.5, 2.5, 1.0, 1.5, 2.0])
        las.y = np.asarray([0.5, 0.5, 2.5, 2.5, 1.0, 1.5, 2.0])
        las.z = np.asarray([10.0, 10.0, 10.0, 10.0, 20.0, 21.0, 22.0])
        las.classification = np.asarray([2, 2, 2, 2, 1, 1, 1], dtype=np.uint8)
        las.return_number = np.ones(7, dtype=np.uint8)
        footprint = {
            "analysisId": "building:test",
            "footprintAreaSquareMeters": 16.0,
            "sourceHeightMeters": 12.0,
            "sourceHeightUsableForComparison": True,
            "geometry": box(0.0, 0.0, 4.0, 4.0),
        }
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "roof-test.las"
            las.write(path)
            ground_tree, ground_z, _ = build_ground_grid(
                [path], (0.0, 0.0, 4.0, 4.0), 2.0, 10000
            )
            audit, summary = extract_footprint_returns(
                [path], [footprint], ground_tree, ground_z,
                (0.0, 0.0, 4.0, 4.0), 10000, 15.0
            )

        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["candidateFirstReturnClass1PointCount"], 3)
        self.assertEqual(summary["uniqueCandidatePointsInsideFootprints"], 3)
        self.assertEqual(summary["duplicatePointToFootprintMatches"], 0)
        self.assertEqual(summary["pointsMatchingMultipleFootprints"], 0)
        self.assertGreater(audit[0]["groundReferencedPointCount"], 0)

    def test_nearest_ground_idw_uses_valid_cells_and_respects_distance_limit(self):
        import numpy as np
        from scipy.spatial import cKDTree

        from scripts.research.derive_lidar_roof_candidates import interpolate_ground

        ground_xy = np.asarray([[0, 0], [2, 0], [0, 2], [2, 2]], dtype=np.float64)
        ground_z = np.asarray([10, 10, 10, 10], dtype=np.float64)
        tree = cKDTree(ground_xy)
        estimates, nearest, valid = interpolate_ground(
            tree,
            ground_z,
            np.asarray([[1, 1], [100, 100]], dtype=np.float64),
            max_distance_meters=5.0,
        )
        self.assertAlmostEqual(estimates[0], 10.0)
        self.assertAlmostEqual(nearest[0], 2 ** 0.5)
        self.assertTrue(valid[0])
        self.assertFalse(valid[1])

    def test_overture_parts_are_clipped_and_transformed_into_project_crs(self):
        from pyproj import Transformer
        from shapely import transform
        from shapely.geometry import Polygon, box

        from scripts.research.derive_lidar_roof_candidates import build_analysis_footprints

        parent = {
            "id": "parent-a",
            "has_parts": True,
            "height": 20.0,
            "geometry": Polygon([
                (-90.185, 38.624),
                (-90.184, 38.624),
                (-90.184, 38.625),
                (-90.185, 38.625),
            ]).wkb,
            "sources": [{"dataset": "OpenStreetMap", "record_id": "w1@1"}],
        }
        part = {
            "id": "part-a1",
            "building_id": "parent-a",
            "height": 18.0,
            "geometry": Polygon([
                (-90.185, 38.624),
                (-90.1845, 38.624),
                (-90.1845, 38.625),
                (-90.185, 38.625),
            ]).wkb,
            "sources": [{"dataset": "OpenStreetMap", "record_id": "w2@1"}],
        }
        transformer = Transformer.from_crs("EPSG:4326", "EPSG:6344", always_xy=True)
        extent = transform(
            box(-90.19, 38.62, -90.18, 38.63),
            transformer.transform,
            interleaved=False,
        )
        footprints, skipped, summary = build_analysis_footprints(
            [parent], [part], extent, transformer
        )
        self.assertEqual(len(footprints), 1)
        self.assertEqual(footprints[0]["analysisId"], "building_part:part-a1")
        self.assertGreater(footprints[0]["footprintAreaSquareMeters"], 0)
        self.assertEqual(skipped, [])
        self.assertEqual(summary["parentFeaturesWithParts"], 1)
        self.assertEqual(summary["parentFootprintsUsed"], 0)
        self.assertEqual(summary["buildingPartFootprintsUsed"], 1)


if __name__ == "__main__":
    unittest.main()
