import unittest
from scripts.research.export_overture_roads_geojson import build_snapshot

class OvertureRoadExportTests(unittest.TestCase):
    def report(self):
        return {"release":"2026-12-16.0","schemaVersion":"v2.1.0","collection":{"license":"ODbL-1.0"},
        "features":[{"id":"road-1","geometry":{"type":"LineString","coordinates":[[-90.18,38.62],[-90.179,38.621]]},
        "name":"Market Street","class":"primary","subclass":"primary","widthRules":None,"roadFlags":[],
        "sources":[{"dataset":"OpenStreetMap","record_id":"way/1"}],"connectors":[{"connector_id":"c1"}]}]}
    def test_preserves_centerline_properties_and_provenance(self):
        collection,manifest=build_snapshot(self.report()); feature=collection["features"][0]
        self.assertEqual(feature["geometry"]["type"],"LineString")
        self.assertEqual(feature["properties"]["road_class"],"primary")
        self.assertEqual(feature["properties"]["sources"][0]["record_id"],"way/1")
        self.assertEqual(feature["properties"]["connectors"][0]["connector_id"],"c1")
        self.assertEqual(manifest["license"],"ODbL-1.0"); self.assertEqual(manifest["feature_count"],1)
    def test_rejects_bad_license_and_duplicate_ids(self):
        report=self.report(); report["collection"]["license"]="unknown"
        with self.assertRaisesRegex(ValueError,"license"): build_snapshot(report)
        report=self.report(); report["features"].append(dict(report["features"][0]))
        with self.assertRaisesRegex(ValueError,"unique"): build_snapshot(report)
    def test_rejects_short_or_non_numeric_lines(self):
        report=self.report(); report["features"][0]["geometry"]["coordinates"]=[[-90.18,38.62]]
        with self.assertRaisesRegex(ValueError,"two positions"): build_snapshot(report)
        report=self.report(); report["features"][0]["geometry"]["coordinates"][1][0]="west"
        with self.assertRaisesRegex(ValueError,"numeric"): build_snapshot(report)
if __name__=="__main__": unittest.main()
