import json
import tempfile
import unittest
from pathlib import Path

from scripts.world.compile_citywide_osm_green_space_tiles import (
    classify_green_space,
    compile_green_space_tiles,
    validate_green_space_tiles,
)


class IdentityTransformer:
    description = "identity test transform"
    accuracy = 0.0

    def transform(self, x, y, errcheck=False):
        return x, y


def polygon_feature(source_id, tags, coordinates, role="area"):
    return {
        "type": "Feature",
        "id": source_id + ":area",
        "properties": {
            "source_feature_id": source_id,
            "geometry_role": role,
            "tags": tags,
        },
        "geometry": {"type": "Polygon", "coordinates": [coordinates]},
    }


class CitywideGreenSpaceTileTests(unittest.TestCase):
    def test_classifies_explicit_green_space_tags_and_excludes_water(self):
        self.assertEqual(classify_green_space({"leisure": "park"}), "park")
        self.assertEqual(classify_green_space({"natural": "wood"}), "woodland")
        self.assertEqual(classify_green_space({"landuse": "meadow"}), "grassland")
        self.assertEqual(classify_green_space({"leisure": "playground"}), "recreation")
        self.assertEqual(classify_green_space({"natural": "wetland"}), "wetland")
        self.assertIsNone(classify_green_space({"natural": "water"}))
        self.assertIsNone(classify_green_space({"landuse": "reservoir"}))
        self.assertIsNone(classify_green_space({"landuse": "residential"}))

    def test_clips_park_across_tile_boundary_and_preserves_categories(self):
        features = [
            polygon_feature(
                "osm:way:1", {"leisure": "park", "name": "Sample Park"},
                [[490, 10], [510, 10], [510, 30], [490, 30], [490, 10]],
            ),
            polygon_feature(
                "osm:relation:2", {"landuse": "forest", "name": "Sample Woods"},
                [[20, 20], [80, 20], [80, 80], [20, 80], [20, 20]],
            ),
            polygon_feature(
                "osm:way:3", {"natural": "water"},
                [[5, 5], [15, 5], [15, 15], [5, 15], [5, 5]],
            ),
            polygon_feature(
                "osm:way:4", {"leisure": "park"},
                [[1, 1], [2, 1], [2, 2], [1, 2], [1, 1]], role="line",
            ),
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "green"
            result = compile_green_space_tiles(
                features, output, IdentityTransformer(), 0.0, 0.0, "a" * 64, 500.0,
            )
            validation = validate_green_space_tiles(output)
            self.assertEqual(result["summary"]["source_feature_count"], 2)
            self.assertEqual(result["summary"]["fragment_count"], 3)
            self.assertEqual(result["summary"]["tile_count"], 2)
            self.assertEqual(validation["status"], "passed")
            self.assertEqual(validation["fragment_counts_by_category"], {"park": 2, "woodland": 1})
            self.assertTrue((output / "tiles" / "green_space_0_0.json.gz").is_file())
            self.assertTrue((output / "tiles" / "green_space_1_0.json.gz").is_file())

    def test_output_is_deterministic_for_same_input(self):
        features = [
            polygon_feature(
                "osm:way:5", {"natural": "grassland"},
                [[10, 10], [40, 10], [40, 40], [10, 40], [10, 10]],
            ),
        ]
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first"
            second = Path(directory) / "second"
            compile_green_space_tiles(features, first, IdentityTransformer(), 0.0, 0.0, "b" * 64)
            compile_green_space_tiles(features, second, IdentityTransformer(), 0.0, 0.0, "b" * 64)
            self.assertEqual(
                (first / "green-space-tile-index.json").read_bytes(),
                (second / "green-space-tile-index.json").read_bytes(),
            )
            self.assertEqual(
                (first / "manifest.json").read_bytes(),
                (second / "manifest.json").read_bytes(),
            )

    def test_validator_rejects_corrupt_tile_asset(self):
        features = [
            polygon_feature(
                "osm:way:6", {"leisure": "garden"},
                [[10, 10], [40, 10], [40, 40], [10, 40], [10, 10]],
            ),
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "green"
            compile_green_space_tiles(features, output, IdentityTransformer(), 0.0, 0.0, "c" * 64)
            tile = next((output / "tiles").glob("*.json.gz"))
            tile.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "compressed asset integrity"):
                validate_green_space_tiles(output)


if __name__ == "__main__":
    unittest.main()
