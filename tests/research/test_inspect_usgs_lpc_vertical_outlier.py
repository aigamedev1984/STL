import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.research.inspect_usgs_lpc_vertical_outlier import (
    _find_tile_in_directory_tree,
    _select_preview_source_tile,
    _select_tile,
    _statistics,
    _tile_id_from_outliers,
)


class USGSLidarPointCloudOutlierTests(unittest.TestCase):
    def test_derives_tile_id_from_pinned_opr_outlier_records(self):
        outliers = [
            {"tile": "USGS_OPR_IL_HicksDome_FluorsparDistrict_2019_D19_2293_7150.tif"},
            {"tile": "USGS_OPR_IL_HicksDome_FluorsparDistrict_2019_D19_2293_7150.tif"},
        ]
        self.assertEqual(_tile_id_from_outliers(outliers), "2293_7150")

    def test_rejects_outliers_spanning_multiple_opr_tiles(self):
        with self.assertRaisesRegex(ValueError, "one OPR tile"):
            _tile_id_from_outliers([
                {"tile": "source_2293_7150.tif"},
                {"tile": "source_2293_7170.tif"},
            ])

    def test_selects_exact_matching_laz_tile(self):
        files = [
            {"name": "USGS_LPC_project_2293_7130.laz", "url": "https://example.test/a"},
            {"name": "USGS_LPC_project_2293_7150.laz", "url": "https://example.test/b"},
            {"name": "USGS_LPC_project_2293_7150.xml", "url": "https://example.test/c"},
        ]
        self.assertEqual(_select_tile(files, "2293_7150")["url"], "https://example.test/b")

    def test_rejects_ambiguous_laz_tile_listing(self):
        with self.assertRaisesRegex(ValueError, "found"):
            _select_tile([
                {"name": "project_a_2293_7150.laz", "url": "https://example.test/a"},
                {"name": "project_b_2293_7150.laz", "url": "https://example.test/b"},
            ], "2293_7150")

    def test_searches_nested_lpc_directories_for_the_tile(self):
        pages = {
            "https://example.test/root/": b'<html><a href="LAZ/">LAZ</a></html>',
            "https://example.test/root/LAZ/": b'<html><a href="USGS_LPC_project_2293_7150.laz">tile</a></html>',
        }
        with patch(
            "scripts.research.inspect_usgs_lpc_vertical_outlier._request_directory_bytes",
            side_effect=lambda url, limit: pages[url],
        ):
            tile, visited = _find_tile_in_directory_tree(
                "https://example.test/root/", "2293_7150"
            )
        self.assertEqual(tile["name"], "USGS_LPC_project_2293_7150.laz")
        self.assertEqual(len(visited), 2)

    def test_selects_2017_vpc_tile_containing_all_outlier_nodes(self):
        with tempfile.TemporaryDirectory() as directory:
            inventory_path = Path(directory) / "inventory.json"
            inventory_path.write_text(json.dumps({
                "candidateResourceInspections": [{
                    "vpcInventory": {
                        "intersectingTiles": [
                            {
                                "id": "wrong",
                                "projectedBbox": [0, 0, 0, 500, 500, 100],
                            },
                            {
                                "id": "USGS_LPC_MO_7448_4278",
                                "dataUrl": "https://example.test/7448_4278.laz",
                                "availability": {"contentLength": "1234"},
                                "projectedBbox": [1000, 2000, 0, 2000, 3000, 200],
                            },
                        ]
                    }
                }]
            }), encoding="utf-8")
            selected = _select_preview_source_tile(
                inventory_path,
                [
                    {"local_east_m": 10.0, "local_north_m": 20.0},
                    {"local_east_m": 15.0, "local_north_m": 25.0},
                ],
                {"preview_frame": {"anchor_easting": 1000.0, "anchor_northing": 2000.0}},
            )
        self.assertEqual(selected["id"], "USGS_LPC_MO_7448_4278")

    def test_rejects_outlier_nodes_spanning_2017_source_tiles(self):
        with tempfile.TemporaryDirectory() as directory:
            inventory_path = Path(directory) / "inventory.json"
            inventory_path.write_text(json.dumps({
                "candidateResourceInspections": [{
                    "vpcInventory": {
                        "intersectingTiles": [
                            {"id": "tile_a", "projectedBbox": [0, 0, 0, 10, 10, 100]},
                            {"id": "tile_b", "projectedBbox": [10, 0, 0, 20, 10, 100]},
                        ]
                    }
                }]
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "one pinned 2017 source LAZ tile"):
                _select_preview_source_tile(
                    inventory_path,
                    [
                        {"local_east_m": 1.0, "local_north_m": 1.0},
                        {"local_east_m": 15.0, "local_north_m": 1.0},
                    ],
                    {"preview_frame": {"anchor_easting": 0.0, "anchor_northing": 0.0}},
                )

    def test_reports_elevation_distribution(self):
        stats = _statistics([129.0, 130.0, 131.0])
        self.assertEqual(stats["count"], 3)
        self.assertEqual(stats["median_m"], 130.0)
        self.assertEqual(stats["minimum_m"], 129.0)
        self.assertEqual(stats["maximum_m"], 131.0)


if __name__ == "__main__":
    unittest.main()
