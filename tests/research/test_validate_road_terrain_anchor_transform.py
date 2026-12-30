from __future__ import annotations

import hashlib
import unittest
from pathlib import Path
from unittest.mock import patch

import pyproj

from scripts.research import validate_road_terrain_anchor_transform as validator


class FakeTransformer:
    description = "shared pinned CRS84 to EPSG:6344 operation"
    accuracy = 2.0

    @staticmethod
    def transform(longitude, latitude, errcheck=True):
        return 745068.2996751404, 4278870.558401982


class RoadTerrainAnchorTransformTests(unittest.TestCase):
    def setUp(self):
        self.grid_dir = Path("fake-pinned-grid-directory")
        grid_manifest = Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json"
        self.grid_sha = hashlib.sha256(grid_manifest.read_bytes()).hexdigest()
        self.road_document = {
            "coordinate_reference": {
                "anchor_projected_m": [745068.2996751404, 4278870.558401982],
                "transform": {
                    "mode": "pinned_nadcon5_shared_coordinate_operation",
                    "operation": FakeTransformer.description,
                    "grid_manifest_sha256": self.grid_sha,
                    "pyproj_version": pyproj.__version__,
                    "proj_version": pyproj.proj_version_str,
                },
            }
        }

    def test_matching_numeric_anchor_and_transform_provenance_pass(self):
        with patch.object(validator, "build_transform", return_value=(FakeTransformer(), None)) as build:
            report = validator.validate_road_terrain_anchor_transform(self.road_document, self.grid_dir)
        build.assert_called_once_with("OGC:CRS84", grid_dir=str(self.grid_dir))
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["anchor_delta_m"], 0.0)
        self.assertEqual(report["anchor_evidence"], "numeric_reconstruction_using_terrain_build_transform")

    def test_anchor_mismatch_fails_closed(self):
        self.road_document["coordinate_reference"]["anchor_projected_m"][0] += 0.02
        with patch.object(validator, "build_transform", return_value=(FakeTransformer(), None)):
            with self.assertRaisesRegex(validator.RoadTerrainAnchorError, "differ"):
                validator.validate_road_terrain_anchor_transform(self.road_document, self.grid_dir)

    def test_operation_mismatch_fails_closed(self):
        self.road_document["coordinate_reference"]["transform"]["operation"] = "different operation"
        with patch.object(validator, "build_transform", return_value=(FakeTransformer(), None)):
            with self.assertRaisesRegex(validator.RoadTerrainAnchorError, "operation"):
                validator.validate_road_terrain_anchor_transform(self.road_document, self.grid_dir)

    def test_unpinned_road_ir_fails_closed(self):
        self.road_document["coordinate_reference"]["transform"]["mode"] = "legacy_unpinned_test_compatibility"
        with patch.object(validator, "build_transform", return_value=(FakeTransformer(), None)):
            with self.assertRaisesRegex(validator.RoadTerrainAnchorError, "pinned"):
                validator.validate_road_terrain_anchor_transform(self.road_document, self.grid_dir)


if __name__ == "__main__":
    unittest.main()
