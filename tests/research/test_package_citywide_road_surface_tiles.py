from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.package_citywide_road_surface_tiles import (
    RoadSurfaceTilePackageError,
    build_citywide_road_surface_tile_package,
    validate_citywide_road_surface_tile_package,
    _canonical,
)


def _asset(path: Path, records: list[dict]) -> dict:
    raw = b"".join(_canonical(record) + b"\n" for record in records)
    compressed = gzip.compress(raw, mtime=0)
    path.write_bytes(compressed)
    return {
        "path": path.name,
        "record_count": len(records),
        "bytes": len(compressed),
        "sha256": hashlib.sha256(compressed).hexdigest(),
        "uncompressed_bytes": len(raw),
        "uncompressed_sha256": hashlib.sha256(raw).hexdigest(),
    }


class CitywideRoadSurfaceTilePackageTests(unittest.TestCase):
    def _source(self, root: Path) -> Path:
        root.mkdir(parents=True, exist_ok=True)
        ground = [{
            "surface_id": "tile:0:0/component:osm:way:1/part:0",
            "tile_id": "0:0",
            "grade_group_key": "ground:0",
            "grade_classification": "ground",
            "source_corridor_ids": ["osm:way:1"],
            "status": "valid",
            "source_triangle_count": 1,
            "emitted_triangle_count": 1,
            "triangles": [[[10.0, 10.0, 4.3], [20.0, 10.0, 4.3], [10.0, 20.0, 4.3]]],
        }]
        separate = [{
            "surface_id": "tile:0:0/component:osm:way:2/part:0",
            "tile_id": "0:0",
            "grade_group_key": "bridge:1",
            "grade_classification": "bridge",
            "source_corridor_ids": ["osm:way:2"],
            "status": "separate_grade_elevation_pending",
            "triangles_xy": [[[1.0, 1.0], [2.0, 1.0], [1.0, 2.0]]],
        }]
        ground_asset = _asset(root / "ground-surfaces.jsonl.gz", ground)
        separate_asset = _asset(root / "separate-grade-surfaces.jsonl.gz", separate)
        manifest = {
            "type": "STLCitywideTerrainConformedRoadSurfaceResearchPackage",
            "status": "passed",
            "coordinate_frame_validation": {
                "status": "passed",
                "anchor_projected_m": [745000.0, 4278000.0],
            },
            "source": {
                "terrain_header_sha256": "a" * 64,
                "terrain_binary_gzip_sha256": "b" * 64,
            },
            "summary": {
                "ground_surface_count": 1,
                "separate_grade_surface_count": 1,
                "emitted_ground_triangle_count": 1,
                "source_ground_area_m2": 50.0,
                "emitted_ground_area_m2": 50.0,
                "ground_coverage_complete": True,
                "outside_grid_omitted_area_m2": 0.0,
            },
            "assets": {
                "ground_surfaces": ground_asset,
                "separate_grade_surfaces": separate_asset,
            },
        }
        manifest["manifest_sha256"] = hashlib.sha256(_canonical(manifest) + b"\n").hexdigest()
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return root

    def test_packages_ground_triangles_into_hashed_500m_tiles_and_preserves_separate_grade(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self._source(root / "source")
            output = root / "package"
            result = build_citywide_road_surface_tile_package(source, output)
            validation = validate_citywide_road_surface_tile_package(output)

            self.assertEqual(result["status"], "passed")
            self.assertEqual(validation["status"], "passed")
            self.assertEqual(validation["summary"]["tile_count"], 1)
            self.assertEqual(validation["summary"]["triangle_count"], 1)
            self.assertEqual(validation["summary"]["source_corridor_count"], 1)
            manifest = json.loads((output / "manifest.json").read_text())
            self.assertEqual(manifest["tiles"][0]["tile_id"], "road-surfaces/0/0")
            self.assertTrue((output / "separate-grade-surfaces.jsonl.gz").is_file())
            self.assertEqual(manifest["separate_grade_asset"]["record_count"], 1)

    def test_preserves_fully_terrain_omitted_surfaces_in_auditable_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self._source(root / "source")
            omitted = {
                "surface_id": "tile:0:0/component:osm:way:3/part:0",
                "tile_id": "0:0",
                "grade_group_key": "ground:0",
                "grade_classification": "ground",
                "source_corridor_ids": ["osm:way:3"],
                "status": "omitted_by_terrain_coverage",
                "source_triangle_count": 1,
                "emitted_triangle_count": 0,
                "source_area_m2": 25.0,
                "emitted_area_m2": 0.0,
                "no_data_omitted_area_m2": 0.0,
                "outside_grid_omitted_area_m2": 25.0,
                "area_balance_error_m2": 0.0,
                "triangles": [],
            }
            ground_path = source / "ground-surfaces.jsonl.gz"
            ground = [
                {
                    "surface_id": "tile:0:0/component:osm:way:1/part:0",
                    "tile_id": "0:0",
                    "grade_group_key": "ground:0",
                    "grade_classification": "ground",
                    "source_corridor_ids": ["osm:way:1"],
                    "status": "valid",
                    "source_triangle_count": 1,
                    "emitted_triangle_count": 1,
                    "triangles": [[[10.0, 10.0, 4.3], [20.0, 10.0, 4.3], [10.0, 20.0, 4.3]]],
                },
                omitted,
            ]
            descriptor = _asset(ground_path, ground)
            manifest_path = source / "manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["assets"]["ground_surfaces"] = descriptor
            manifest["summary"]["ground_surface_count"] = 2
            manifest["summary"]["ground_coverage_complete"] = False
            manifest["summary"]["outside_grid_omitted_area_m2"] = 25.0
            manifest["summary"]["source_ground_area_m2"] = 75.0
            manifest["summary"]["emitted_ground_area_m2"] = 50.0
            manifest["manifest_sha256"] = hashlib.sha256(
                _canonical({key: value for key, value in manifest.items() if key != "manifest_sha256"}) + b"\n"
            ).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            output = root / "package"
            build_citywide_road_surface_tile_package(source, output)
            validation = validate_citywide_road_surface_tile_package(output)
            packaged = json.loads((output / "manifest.json").read_text())

            self.assertEqual(validation["status"], "passed")
            self.assertEqual(packaged["summary"]["surface_count"], 1)
            self.assertEqual(packaged["summary"]["source_ground_surface_count"], 2)
            self.assertEqual(packaged["summary"]["source_corridor_count"], 2)
            self.assertEqual(packaged["summary"]["rendered_source_corridor_count"], 1)
            self.assertEqual(packaged["summary"]["omitted_ground_surface_count"], 1)
            self.assertEqual(packaged["summary"]["omitted_ground_source_corridor_count"], 1)
            self.assertAlmostEqual(packaged["summary"]["omitted_ground_area_m2"], 25.0)
            self.assertFalse(packaged["summary"]["ground_coverage_complete"])
            self.assertEqual(packaged["omitted_ground_asset"]["record_count"], 1)
            self.assertTrue((output / "omitted-ground-surfaces.jsonl.gz").is_file())

    def test_rejects_surface_vertices_outside_owning_tile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self._source(root / "source")
            ground_path = source / "ground-surfaces.jsonl.gz"
            ground = [{
                "surface_id": "tile:0:0/component:osm:way:1/part:0",
                "tile_id": "0:0",
                "grade_group_key": "ground:0",
                "grade_classification": "ground",
                "source_corridor_ids": ["osm:way:1"],
                "status": "valid",
                "triangles": [[[10.0, 10.0, 4.3], [510.0, 10.0, 4.3], [10.0, 20.0, 4.3]]],
            }]
            descriptor = _asset(ground_path, ground)
            manifest_path = source / "manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["assets"]["ground_surfaces"] = descriptor
            manifest["manifest_sha256"] = hashlib.sha256(
                _canonical({key: value for key, value in manifest.items() if key != "manifest_sha256"}) + b"\n"
            ).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(RoadSurfaceTilePackageError, "escapes its owning"):
                build_citywide_road_surface_tile_package(source, root / "package")

    def test_output_validator_rejects_tampered_tile_asset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self._source(root / "source")
            output = root / "package"
            build_citywide_road_surface_tile_package(source, output)
            tile_file = output / "tile-0-0.json.gz"
            tile_file.write_bytes(tile_file.read_bytes() + b"x")
            with self.assertRaisesRegex(RoadSurfaceTilePackageError, "compressed checksum"):
                validate_citywide_road_surface_tile_package(output)


if __name__ == "__main__":
    unittest.main()
