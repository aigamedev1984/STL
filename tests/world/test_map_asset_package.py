import gzip
import json
import struct
import tempfile
import unittest
from pathlib import Path
from scripts.world.package_map_assets import package
from scripts.world.semantic_identity import build_identity_registry
from scripts.world.semantic_graph import build_semantic_graph
from scripts.world.build_preview_connectors import build_connector_layer
from scripts.world.validate_map_assets import validate, ValidationError


class LocalMapPackageTests(unittest.TestCase):
    def make_inputs(self, root):
        build = root / "build"
        output = root / "public" / "data"
        build.mkdir()
        buildings = {
            "type": "STLPreviewBuildingLayer", "schema_version": "0.1.0", "feature_count": 1,
            "height_tagged_count": 0, "height_unknown_count": 1, "height_quarantined_count": 0,
            "preview_frame": {"anchor": {"name": "temporary anchor"}},
            "source": {"provider": "Overture Maps Foundation", "release": "2026-12-16.0",
                       "schema_version": "v2.1.0", "license": "ODbL-1.0",
                       "license_url": "https://opendatacommons.org/licenses/odbl/1-0/"},
            "features": [{"id": "building-1"}],
        }
        roads = {
            "type": "STLPreviewRoadLayer", "schema_version": "0.1.0", "feature_count": 1,
            "source": {"provider": "Overture Maps Foundation", "release": "2026-12-16.0",
                       "license": "ODbL-1.0", "license_url": "https://opendatacommons.org/licenses/odbl/1-0/"},
            "features": [{"id": "road-1", "geometry":{"type":"LineString","coordinates":[[0,0],[1,0]]}, "connectors": [{"connector_id":"c1","at":0.0},{"connector_id":"c2","at":1.0}]}],
        }
        values = [float(i) for i in range(255)] + [float("nan")]
        raw = struct.pack("<256f", *values)
        compressed = gzip.compress(raw, compresslevel=9, mtime=0)
        terrain = {
            "type": "STLPreviewTerrainGrid", "schema_version": "0.2.0", "width": 16, "height": 16,
            "data_bytes": len(raw), "data_gzip_bytes": len(compressed),
            "data_sha256": __import__("hashlib").sha256(raw).hexdigest(),
            "data_gzip_sha256": __import__("hashlib").sha256(compressed).hexdigest(),
            "no_data_count": 1, "valid_pixel_count": 255,
            "elevation_min_relative_metres": 0.0, "elevation_max_relative_metres": 254.0,
            "coordinate_reference": {"horizontal": "EPSG:6344", "vertical": "EPSG:5703", "horizontal_axis_order": ["east", "north"]},
            "preview_frame": {
                "status": "adopted_game_coordinate_datum", "anchor_precision_class": "site_level_locator",
                "anchor_source": "Library of Congress HAER MO-40", "survey_control": False,
                "anchor_transform_accuracy_m": 2.0,
                "anchor_easting": 1000.0, "anchor_northing": 2000.0,
            },
            "grid_registration": "pixel_center",
            "origin_reference": "centre_of_sample_at_row_0_column_0",
            "row_order": "north_to_south", "column_order": "west_to_east",
            "array_order": "C_row_major",
            "column_step_east_m": 1.0, "row_step_north_m": -1.0,
            "spacing_east": 1.0, "spacing_north": 1.0,
            "origin_east": 1.0, "origin_north": 1.0,
            "origin_east_absolute": 1001.0, "origin_north_absolute": 2001.0,
            "data_encoding": "gzip-compressed little-endian float32 C-order row-major; row 0 is northmost and columns increase eastward",
            "vertical_base": "relative_to_game_coordinate_datum_elevation",
            "source": {"provider": "USGS 3DEP", "acquisition_year": 2017},
        }
        identity_features=[
            {"id":"building:building-1","kind":"building","provenance":[{"provider":"Overture Maps Foundation","dataset":"buildings","source_id":"building-1","license":"ODbL-1.0"}]},
            {"id":"road:road-1","kind":"road","provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation","source_id":"road-1","license":"ODbL-1.0"}]},
            {"id":"connector:c1","kind":"connector","provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation_connectors","source_id":"c1","license":"ODbL-1.0"}]},
            {"id":"connector:c2","kind":"connector","provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation_connectors","source_id":"c2","license":"ODbL-1.0"}]},
        ]
        identities=build_identity_registry(identity_features,release_id="2026-12-16.0")
        (build / "world-identities.json").write_text(json.dumps(identities),encoding="utf-8")
        identity_by_feature={b["feature_id"]:b["identity_id"] for b in identities["feature_bindings"]}
        relationships=[{"relationship":"road_uses_connector","from_identity_id":identity_by_feature["road:road-1"],"to_identity_id":identity_by_feature["connector:c1"],"evidence":[{"provider":"Overture Maps Foundation","dataset":"transportation","source_id":"road-1","method":"segment_connector_reference"}]},{"relationship":"road_uses_connector","from_identity_id":identity_by_feature["road:road-1"],"to_identity_id":identity_by_feature["connector:c2"],"evidence":[{"provider":"Overture Maps Foundation","dataset":"transportation","source_id":"road-1","method":"segment_connector_reference"}]}]
        graph=build_semantic_graph(identities,relationships,release_id="2026-12-16.0")
        (build / "semantic-graph.json").write_text(json.dumps(graph),encoding="utf-8")
        connectors=build_connector_layer(roads,identities)
        (build / "connectors-preview.json").write_text(json.dumps(connectors),encoding="utf-8")
        for name, value in (("buildings-preview.json", buildings), ("roads-preview.json", roads),
                            ("terrain-preview.json", terrain)):
            (build / name).write_text(json.dumps(value), encoding="utf-8")
        (build / "terrain-preview.bin.gz").write_bytes(compressed)
        return build, output

    def test_packages_immutable_assets_and_validates_checksums(self):
        with tempfile.TemporaryDirectory() as temp:
            build, output = self.make_inputs(Path(temp))
            manifest = package(build, output, "2026-12-16.0")
            result = validate(output)
            self.assertEqual(result["building_features"], 1)
            self.assertEqual(result["road_features"], 1)
            self.assertEqual(result["terrain_nodata_pixels"], 1)
            self.assertEqual(result["persistent_identities"], 4)
            self.assertEqual(result["semantic_edges"], 2)
            self.assertEqual(result["road_connector_edges"], 2)
            self.assertEqual(result["connector_position_count"], 2)
            self.assertEqual(result["identity_feature_bindings"], 4)
            self.assertEqual(manifest["assets"]["identities"]["compression"], "gzip")
            self.assertTrue(manifest["assets"]["identities"]["uncompressed_sha256"])
            self.assertEqual(set(manifest["assets"]), {"buildings", "roads", "terrain_header", "terrain_data", "identities", "semantic_graph", "connectors"})
            self.assertTrue(all(len(item["sha256"]) == 64 for item in manifest["assets"].values()))

    def test_validator_rejects_tampered_asset(self):
        with tempfile.TemporaryDirectory() as temp:
            build, output = self.make_inputs(Path(temp))
            manifest = package(build, output, "2026-12-16.0")
            target = output / manifest["assets"]["buildings"]["file"]
            target.write_bytes(target.read_bytes() + b" ")
            with self.assertRaisesRegex(ValidationError, "checksum/size mismatch"):
                validate(output)

    def test_package_rejects_empty_layers(self):
        with tempfile.TemporaryDirectory() as temp:
            build, output = self.make_inputs(Path(temp))
            path = build / "buildings-preview.json"
            value = json.loads(path.read_text())
            value["features"] = []
            value["feature_count"] = 0
            path.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError, "empty"):
                package(build, output, "2026-12-16.0")


if __name__ == "__main__":
    unittest.main()
