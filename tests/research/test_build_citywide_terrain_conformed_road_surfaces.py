from __future__ import annotations

import gzip
import hashlib
import json
import struct
import unittest

from scripts.research.terrain_facet_conformance import TerrainGrid
from scripts.research.build_citywide_terrain_conformed_road_surfaces import (
    CitywideRoadTerrainConformanceError,
    _conform_ground_surface,
    _load_terrain,
    _separate_grade_surface,
    _validate_frame,
)


def _surface(grade="ground"):
    return {
        "surface_id": "tile:0:0/component:osm:way:1/part:0",
        "tile_id": "0:0",
        "grade_group_key": "ground:0",
        "grade_classification": grade,
        "source_corridor_ids": ["osm:way:1"],
        "status": "valid",
        # The road surface compiler serializes each triangle as a closed ring.
        "triangles": [[[0.1, 0.9], [0.9, 0.9], [0.1, 0.1], [0.1, 0.9]]],
    }


class CitywideRoadTerrainConformanceTests(unittest.TestCase):
    def test_ground_surface_is_split_and_conformed_to_exact_terrain_facets(self):
        terrain = TerrainGrid(2, 2, 0.0, 1.0, 1.0, 1.0, [4.0, 4.0, 4.0, 4.0])
        record, metrics = _conform_ground_surface(_surface(), terrain, 0.30)

        self.assertEqual(record["grade_classification"], "ground")
        self.assertEqual(record["status"], "valid")
        self.assertEqual(record["source_triangle_count"], 1)
        self.assertGreaterEqual(record["emitted_triangle_count"], 1)
        self.assertAlmostEqual(metrics["source_area_m2"], 0.32)
        self.assertAlmostEqual(metrics["emitted_area_m2"], 0.32)
        self.assertAlmostEqual(metrics["no_data_omitted_area_m2"], 0.0)
        self.assertAlmostEqual(metrics["outside_grid_omitted_area_m2"], 0.0)
        self.assertLessEqual(metrics["max_vertical_residual_m"], 0.01)
        self.assertTrue(
            all(
                abs(point[2] - 4.30) < 1e-9
                for triangle in record["triangles"]
                for point in triangle
            )
        )

    def test_ground_surface_accounts_for_nodata_without_interpolating(self):
        terrain = TerrainGrid(2, 2, 0.0, 1.0, 1.0, 1.0, [4.0, 4.0, 4.0, None])
        record, metrics = _conform_ground_surface(_surface(), terrain, 0.30)

        self.assertEqual(record["status"], "omitted_by_terrain_coverage")
        self.assertEqual(record["triangles"], [])
        self.assertAlmostEqual(metrics["source_area_m2"], 0.32)
        self.assertAlmostEqual(metrics["emitted_area_m2"], 0.0)
        self.assertAlmostEqual(metrics["no_data_omitted_area_m2"], 0.32)
        self.assertLessEqual(metrics["area_balance_error_m2"], 1e-10)

    def test_bridge_surface_remains_separate_and_is_not_draped_to_ground(self):
        record = _separate_grade_surface(_surface("bridge"))

        self.assertEqual(record["grade_classification"], "bridge")
        self.assertEqual(record["status"], "separate_grade_elevation_pending")
        self.assertNotIn("triangles", record)
        self.assertEqual(len(record["triangles_xy"]), 1)
        self.assertEqual(len(record["triangles_xy"][0]), 3)
        self.assertIn("do_not_drape_to_ground", record["elevation_policy"])

    def test_road_and_citywide_terrain_frame_requires_same_numeric_anchor_and_grid(self):
        road = {
            "coordinate_reference": {
                "projected": "EPSG:6344",
                "axis_order": ["east", "north"],
                "anchor_projected_m": [745068.2996751404, 4278870.558401982],
                "transform": {
                    "grid_manifest_sha256": "a" * 64,
                    "operation": "pinned operation",
                    "pyproj_version": "3.8.0",
                    "proj_version": "9.8.1",
                },
            }
        }
        terrain = {
            "coordinate_reference": {
                "horizontal": "EPSG:6344",
                "horizontal_axis_order": ["east", "north"],
            },
            "preview_frame": {
                "anchor_easting": 745068.2996751404,
                "anchor_northing": 4278870.558401982,
                "anchor_transform_grid_manifest_sha256": "a" * 64,
            },
        }
        result = _validate_frame(road, terrain)
        self.assertEqual(result["status"], "passed")
        self.assertAlmostEqual(result["anchor_delta_m"], 0.0)

        terrain["preview_frame"]["anchor_easting"] += 0.02
        with self.assertRaisesRegex(CitywideRoadTerrainConformanceError, "anchor delta"):
            _validate_frame(road, terrain)

    def test_terrain_loader_verifies_float32_hashes_and_nodata_count(self):
        values = [1.0, 2.0, 3.0, float("nan")]
        raw = struct.pack("<4f", *values)
        compressed = gzip.compress(raw, mtime=0)
        with self.subTest("terrain assets"):
            import tempfile
            from pathlib import Path

            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "terrain-citywide.bin.gz").write_bytes(compressed)
                header = {
                    "width": 2,
                    "height": 2,
                    "origin_east": 10.0,
                    "origin_north": 20.0,
                    "spacing_east": 5.0,
                    "spacing_north": 5.0,
                    "data_bytes": len(raw),
                    "data_sha256": hashlib.sha256(raw).hexdigest(),
                    "data_gzip_sha256": hashlib.sha256(compressed).hexdigest(),
                    "no_data_count": 1,
                    "coordinate_reference": {
                        "horizontal": "EPSG:6344",
                        "horizontal_axis_order": ["east", "north"],
                        "vertical": "EPSG:5703",
                        "vertical_units": "metres",
                    },
                }
                header_path = root / "terrain-citywide.json"
                header_path.write_text(json.dumps(header), encoding="utf-8")

                grid, loaded_header, header_hash, binary_hash = _load_terrain(root)
                self.assertEqual(grid.elevations, (1.0, 2.0, 3.0, None))
                self.assertEqual(loaded_header["no_data_count"], 1)
                self.assertEqual(header_hash, hashlib.sha256(header_path.read_bytes()).hexdigest())
                self.assertEqual(binary_hash, hashlib.sha256(compressed).hexdigest())

    def test_terrain_loader_rejects_corrupt_binary_checksum(self):
        import tempfile
        from pathlib import Path

        raw = struct.pack("<4f", 1.0, 2.0, 3.0, 4.0)
        compressed = gzip.compress(raw, mtime=0)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "terrain-citywide.bin.gz").write_bytes(compressed)
            header = {
                "width": 2,
                "height": 2,
                "origin_east": 0.0,
                "origin_north": 1.0,
                "spacing_east": 1.0,
                "spacing_north": 1.0,
                "data_bytes": len(raw),
                "data_sha256": "0" * 64,
                "data_gzip_sha256": hashlib.sha256(compressed).hexdigest(),
                "no_data_count": 0,
                "coordinate_reference": {
                    "horizontal": "EPSG:6344",
                    "horizontal_axis_order": ["east", "north"],
                    "vertical": "EPSG:5703",
                    "vertical_units": "metres",
                },
            }
            (root / "terrain-citywide.json").write_text(json.dumps(header), encoding="utf-8")
            with self.assertRaisesRegex(CitywideRoadTerrainConformanceError, "uncompressed checksum"):
                _load_terrain(root)


if __name__ == "__main__":
    unittest.main()
