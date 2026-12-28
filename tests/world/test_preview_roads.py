import importlib.util
import unittest
from scripts.world.build_preview_roads import build_preview_layer, RoadPreviewError

@unittest.skipUnless(importlib.util.find_spec("pyproj"), "pyproj is installed in the world pipeline test job")
class RoadPreviewTransformTests(unittest.TestCase):
    def fixture(self):
        return ({"type":"FeatureCollection","features":[{"type":"Feature","id":"r1",
            "properties":{"name":"Market Street","road_class":"primary","road_subclass":"primary",
            "sources":[{"dataset":"OpenStreetMap"}],"connectors":[{"connector_id":"c1"}]},
            "geometry":{"type":"LineString","coordinates":[[-90.185,38.6245],[-90.1849,38.6246],[-90.1848,38.6247]]}}]},
            {"license":"ODbL-1.0","release":"2026-12-16.0","provider":"Overture Maps Foundation",
             "attribution":"Overture attribution","license_url":"https://opendatacommons.org/licenses/odbl/1-0/","geojson_sha256":"abc"})
    def test_transforms_centerline_and_retains_network_metadata(self):
        collection,manifest=self.fixture(); layer=build_preview_layer(collection,manifest); road=layer["features"][0]
        self.assertEqual(layer["type"],"STLPreviewRoadLayer"); self.assertEqual(layer["coordinate_reference"]["projected"],"EPSG:6344")
        self.assertEqual(layer["feature_count"],1); self.assertEqual(road["road_class"],"primary")
        self.assertEqual(road["sources"][0]["dataset"],"OpenStreetMap"); self.assertEqual(road["connectors"][0]["connector_id"],"c1")
        self.assertTrue(any(abs(v)>0 for v in road["geometry"]["coordinates"][0]))
    def test_transforms_multiline_and_rejects_short_lines(self):
        collection,manifest=self.fixture(); collection["features"][0]["geometry"]={"type":"MultiLineString","coordinates":[
            [[-90.185,38.6245],[-90.1849,38.6246]],[[-90.1848,38.6247],[-90.1847,38.6248]]]}
        self.assertEqual(len(build_preview_layer(collection,manifest)["features"][0]["geometry"]["coordinates"]),2)
        collection["features"][0]["geometry"]={"type":"LineString","coordinates":[[-90.18,38.62]]}
        with self.assertRaisesRegex(RoadPreviewError,"two positions"): build_preview_layer(collection,manifest)
    def test_rejects_unreviewed_license(self):
        collection,manifest=self.fixture(); manifest["license"]="unknown"
        with self.assertRaisesRegex(RoadPreviewError,"license"): build_preview_layer(collection,manifest)
if __name__=="__main__": unittest.main()
