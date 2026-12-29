from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from shapely.geometry import box, mapping

from scripts.world.compile_citywide_microsoft_building_tiles import (
    CitywideBuildingTileError,
    compile_citywide_tiles,
    validate_tile_package,
)


def microsoft_feature(source_id: str, west: float, height: float | None) -> dict:
    return {
        "type": "Feature",
        "id": f"microsoft:global:2026-11-12:{source_id}",
        "properties": {
            "source_provider": "Microsoft Global ML Building Footprints",
            "source_license": "CDLA-Permissive-2.0",
            "source_release": "2026-11-12",
            "source_collection": "building_footprints",
            "source_feature_id": source_id,
            "source_tile_quadkey": "023111311",
            "height_m": height,
            "boundary_relation": "inside",
        },
        "geometry": mapping(box(west, 38.624, west + 0.001, 38.625)),
    }


class CitywideMicrosoftBuildingTileTests(unittest.TestCase):
    def test_compiles_local_tiles_with_height_and_semantic_provenance(self):
        features = [
            microsoft_feature("a", -90.185, 12.5),
            microsoft_feature("b", -90.165, None),
        ]
        semantic = [
            {
                "microsoft_feature_id": features[0]["id"],
                "semantic_class": "residential",
                "residential_landuse_context": True,
                "osm_building_semantic_match": {
                    "osm_source_feature_id": "osm:way:101",
                    "iou": 0.97,
                    "semantic_class": "residential",
                },
            },
            {
                "microsoft_feature_id": features[1]["id"],
                "semantic_class": "unknown",
                "residential_landuse_context": False,
                "osm_building_semantic_match": None,
            },
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            result = compile_citywide_tiles(features, semantic, root / "tiles", tile_size_m=500)
            self.assertEqual(result["summary"]["feature_count"], 2)
            self.assertGreaterEqual(result["summary"]["tile_count"], 2)
            self.assertEqual(result["summary"]["height_method_counts"]["imagery_ml_estimate"], 1)
            self.assertEqual(result["summary"]["height_method_counts"]["unknown"], 1)
            self.assertEqual(result["summary"]["semantic_class_counts"]["residential"], 1)
            self.assertEqual(result["summary"]["residential_landuse_context_count"], 1)
            validation = validate_tile_package(root / "tiles")
            self.assertTrue(validation["valid"])
            self.assertEqual(validation["feature_count"], 2)

            geometry_files = sorted((root / "tiles" / "tiles").glob("geometry_*.json.gz"))
            semantic_files = sorted((root / "tiles" / "tiles").glob("semantic_*.json.gz"))
            geometry_tiles, semantic_tiles = [], []
            for path in geometry_files:
                with gzip.open(path, "rt", encoding="utf-8") as stream:
                    geometry_tiles.append(json.load(stream))
            for path in semantic_files:
                with gzip.open(path, "rt", encoding="utf-8") as stream:
                    semantic_tiles.append(json.load(stream))
            compiled = {feature["id"]: feature for tile in geometry_tiles for feature in tile["features"]}
            semantics = {row["microsoft_feature_id"]: row for tile in semantic_tiles for row in tile["features"]}
            first = compiled[features[0]["id"]]
            self.assertEqual(first["height"]["method"], "imagery_ml_estimate")
            self.assertEqual(first["height"]["confidence"], "low")
            self.assertEqual(first["height"]["review_state"], "unreviewed")
            self.assertEqual(first["height"]["metres"], 12.5)
            self.assertEqual(semantics[features[0]["id"]]["semantic_class"], "residential")
            self.assertTrue(semantics[features[0]["id"]]["residential_landuse_context"])
            second = compiled[features[1]["id"]]
            self.assertEqual(second["height"]["method"], "unknown")
            self.assertIsNone(second["height"]["metres"])
            self.assertNotIn("semantic", second)

    def test_tile_output_is_deterministic(self):
        features = [microsoft_feature("a", -90.185, 12.5)]
        semantic = [{
            "microsoft_feature_id": features[0]["id"],
            "semantic_class": "unknown",
            "residential_landuse_context": False,
            "osm_building_semantic_match": None,
        }]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = compile_citywide_tiles(features, semantic, root / "first", tile_size_m=500)
            second = compile_citywide_tiles(features, semantic, root / "second", tile_size_m=500)
            self.assertEqual(first["tiles"], second["tiles"])
            self.assertEqual(first["summary"], second["summary"])
            self.assertEqual(first["index_sha256"], second["index_sha256"])

    def test_rejects_incomplete_or_duplicate_semantic_sidecar(self):
        feature = microsoft_feature("a", -90.185, 12.5)
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(CitywideBuildingTileError, "exactly one row"):
                compile_citywide_tiles([feature], [], Path(temporary) / "out")
            duplicate = [
                {"microsoft_feature_id": feature["id"]},
                {"microsoft_feature_id": feature["id"]},
            ]
            with self.assertRaisesRegex(CitywideBuildingTileError, "must be unique"):
                compile_citywide_tiles([feature], duplicate, Path(temporary) / "out")


    def test_validator_rejects_modified_tile_asset(self):
        features = [microsoft_feature("a", -90.185, 12.5)]
        semantic = [{
            "microsoft_feature_id": features[0]["id"],
            "semantic_class": "unknown",
            "residential_landuse_context": False,
            "osm_building_semantic_match": None,
        }]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "package"
            compile_citywide_tiles(features, semantic, root, tile_size_m=500)
            tile_path = next((root / "tiles").glob("geometry_*.json.gz"))
            tile_path.write_bytes(tile_path.read_bytes() + b"corruption")
            with self.assertRaisesRegex(CitywideBuildingTileError, "compressed asset integrity"):
                validate_tile_package(root)

    def test_rejects_too_small_tile_size(self):
        feature = microsoft_feature("a", -90.185, 12.5)
        semantic = [{"microsoft_feature_id": feature["id"]}]
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(CitywideBuildingTileError, "at least 250"):
                compile_citywide_tiles([feature], semantic, Path(temporary) / "out", tile_size_m=100)


if __name__ == "__main__":
    unittest.main()
