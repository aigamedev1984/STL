import importlib.util
import unittest

from scripts.research.inspect_ngs_control_lidar import (
    build_controls,
    select_tiles_for_controls,
    summarize_control_samples,
    tile_id_from_vpc_id,
    tile_intersects_control,
)


class NgsControlLidarSelectionTests(unittest.TestCase):
    def test_tile_id_is_extracted_from_vpc_resource_id(self):
        self.assertEqual(
            tile_id_from_vpc_id("USGS_LPC_MO_Saint_Louis_Lidar_2017_B17_7433_4277"),
            "7433_4277",
        )
        with self.assertRaises(ValueError):
            tile_id_from_vpc_id("unexpected-tile-name")

    def test_tile_intersection_uses_projected_bbox_and_search_radius(self):
        bbox = [100.0, 200.0, 0.0, 200.0, 300.0, 100.0]
        self.assertTrue(tile_intersects_control(bbox, 95.0, 250.0, 10.0))
        self.assertFalse(tile_intersects_control(bbox, 250.0, 250.0, 10.0))
        with self.assertRaises(ValueError):
            tile_intersects_control([0.0, 0.0], 1.0, 1.0, 1.0)

    def test_build_controls_joins_ncat_transforms_to_datasheet_metadata(self):
        controls = build_controls(
            {
                "transformations": [
                    {
                        "pid": "JC0188",
                        "targetDatum": "NAD83(2011)",
                        "utmZone": 15,
                        "eastingMeters": 745052.345,
                        "northingMeters": 4278828.094,
                        "sourceDatum": "NAD83(1986)",
                    },
                    {
                        "pid": "BAD",
                        "targetDatum": "NAD83(1986)",
                        "utmZone": 15,
                        "eastingMeters": 0,
                        "northingMeters": 0,
                    },
                ]
            },
            {
                "records": [
                    {
                        "pid": "JC0188",
                        "designation": "A 311",
                        "horizontalEstimatedAccuracyMeters": 3,
                        "orthometricHeightMeters": 136.310,
                        "verticalDatum": "NAVD 88",
                    }
                ]
            },
        )
        self.assertEqual(len(controls), 1)
        self.assertEqual(controls[0]["pid"], "JC0188")
        self.assertEqual(controls[0]["eastingMeters"], 745052.345)
        self.assertEqual(controls[0]["orthometricHeightMeters"], 136.310)
        self.assertEqual(controls[0]["horizontalPositionAccuracy"], 3)

    @unittest.skipIf(importlib.util.find_spec("numpy") is None, "NumPy is installed in the isolated LiDAR test environment")
    def test_point_summary_reports_nearest_highest_and_vertical_matches(self):
        import numpy as np

        control = {
            "pid": "JC0188",
            "designation": "A 311",
            "eastingMeters": 0.0,
            "northingMeters": 0.0,
            "orthometricHeightMeters": 100.0,
            "verticalDatum": "NAVD 88",
        }
        samples = {
            "x": [np.asarray([0.0, 0.5, 2.0])],
            "y": [np.asarray([0.0, 0.0, 0.0])],
            "z": [np.asarray([100.1, 100.3, 105.0])],
            "classification": [np.asarray([2, 1, 1], dtype=np.uint8)],
            "returnNumber": [np.asarray([1, 1, 1], dtype=np.uint8)],
            "tileIds": ["7448_4278"],
        }
        result = summarize_control_samples(control, samples)
        self.assertEqual(result["status"], "point_returns_found")
        radius_one = result["searchRadii"][0]
        self.assertEqual(radius_one["pointCount"], 2)
        self.assertEqual(radius_one["nearestPoint"]["distanceMeters"], 0.0)
        self.assertEqual(radius_one["highestPoint"]["zMeters"], 100.3)
        self.assertEqual(radius_one["highestFirstReturnPoint"]["zMeters"], 100.3)
        self.assertEqual(radius_one["firstReturnZMeters"]["count"], 2)
        self.assertEqual(
            radius_one["verticalBenchmarkComparison"]["countsWithinTolerance"]["0.1"]["class2"],
            1,
        )

    def test_selects_arch_and_courthouse_tiles_but_not_uncovered_spire(self):
        vpc_tiles = [
            {
                "id": "USGS_LPC_MO_Saint_Louis_Lidar_2017_B17_7448_4278",
                "dataUrl": "https://example.test/7448_4278.laz",
                "projectedBbox": [744885, 4278746, 115, 745818, 4280246, 328],
            },
            {
                "id": "USGS_LPC_MO_Saint_Louis_Lidar_2017_B17_7433_4278",
                "dataUrl": "https://example.test/7433_4278.laz",
                "projectedBbox": [743385, 4278746, 76, 744885, 4280246, 325],
            },
            {
                "id": "USGS_LPC_MO_Saint_Louis_Lidar_2017_B17_7433_4277",
                "dataUrl": "https://example.test/7433_4277.laz",
                "projectedBbox": [743385, 4277246, 118, 744885, 4278746, 227],
            },
        ]
        inventory_tiles = [
            {"id": "7448_4278", "downloadBytes": 10, "pointCount": 100, "sha256": "a"},
            {"id": "7433_4278", "downloadBytes": 20, "pointCount": 200, "sha256": "b"},
            {"id": "7433_4277", "downloadBytes": 30, "pointCount": 300, "sha256": "c"},
        ]
        controls = [
            {"pid": "JC0188", "eastingMeters": 745052, "northingMeters": 4278828},
            {"pid": "JC1598", "eastingMeters": 744682, "northingMeters": 4278988},
            {"pid": "JC1590", "eastingMeters": 743332, "northingMeters": 4277472},
        ]
        selected, coverage = select_tiles_for_controls(vpc_tiles, inventory_tiles, controls, 20.0)
        self.assertEqual({item["id"] for item in selected}, {"7448_4278", "7433_4278"})
        self.assertEqual(coverage["JC0188"], ["7448_4278"])
        self.assertEqual(coverage["JC1598"], ["7433_4278"])
        self.assertEqual(coverage["JC1590"], [])


if __name__ == "__main__":
    unittest.main()
