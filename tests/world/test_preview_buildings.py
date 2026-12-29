import importlib.util
import unittest
from scripts.world.build_preview_buildings import build_preview_layer, PreviewBuildError

@unittest.skipUnless(importlib.util.find_spec("pyproj"), "pyproj is installed in the world pipeline test job")
class PreviewBuildingLayerTests(unittest.TestCase):
    def fixture(self):
        return (
            {"type":"FeatureCollection","features":[
                {"type":"Feature","id":"b2","properties":{"height_m":210,"sources":[{"dataset":"OpenStreetMap","property":"/properties/height","record_id":"way/2","confidence":0.94}]},"geometry":{"type":"Polygon","coordinates":[[[-90.1849,38.6245],[-90.1848,38.6245],[-90.1848,38.6246],[-90.1849,38.6246],[-90.1849,38.6245]]]}},
                {"type":"Feature","id":"b1","properties":{"height_m":12.5},"geometry":{"type":"Polygon","coordinates":[[[-90.1850,38.6245],[-90.1849,38.6245],[-90.1849,38.6246],[-90.1850,38.6246],[-90.1850,38.6245]]]}}
            ]},
            {"license":"ODbL-1.0","release":"2026-12-16.0","provider":"Overture Maps Foundation","schema_version_source":"v2.1.0",
             "license_url":"https://opendatacommons.org/licenses/odbl/1-0/","attribution":"Overture attribution","source_url":"https://docs.overturemaps.org/","geojson_sha256":"abc"}
        )

    def test_transforms_to_local_metres_and_preserves_unknown_and_outlier_state(self):
        collection, manifest = self.fixture()
        layer = build_preview_layer(collection, manifest)
        self.assertEqual(layer["type"], "STLPreviewBuildingLayer")
        self.assertEqual(layer["coordinate_reference"]["projected"], "EPSG:6344")
        self.assertEqual([item["id"] for item in layer["features"]], ["b1", "b2"])
        self.assertEqual(layer["features"][0]["height_m"], 12.5)
        self.assertEqual(layer["features"][0]["height_status"], "source_tagged_unvalidated")
        self.assertIsNone(layer["features"][1]["height_m"])
        self.assertEqual(layer["features"][1]["height_status"], "quarantined_outlier")
        self.assertTrue(any(abs(v) > 0 for v in layer["features"][0]["geometry"]["coordinates"][0][0]))
        self.assertEqual(layer["features"][1]["sources"][0]["record_id"], "way/2")
        self.assertEqual(layer["features"][1]["sources"][0]["property"], "/properties/height")
        self.assertEqual(layer["features"][1]["sources"][0]["confidence"], 0.94)
        self.assertIn("not-production-world-origin", layer["preview_frame"]["status"])

    def test_rejects_unreviewed_license(self):
        collection, manifest = self.fixture()
        manifest["license"] = "unknown"
        with self.assertRaisesRegex(PreviewBuildError, "license"):
            build_preview_layer(collection, manifest)

    def test_rejects_open_polygon_ring(self):
        collection, manifest = self.fixture()
        collection["features"][0]["geometry"]["coordinates"][0].pop()
        with self.assertRaisesRegex(PreviewBuildError, "closed"):
            build_preview_layer(collection, manifest)

    def test_rejects_duplicate_ids(self):
        collection, manifest = self.fixture()
        collection["features"][1]["id"] = "b2"
        with self.assertRaisesRegex(PreviewBuildError, "unique"):
            build_preview_layer(collection, manifest)

if __name__ == "__main__":
    unittest.main()
