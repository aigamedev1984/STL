import importlib.util
import unittest
from scripts.research.export_overture_geojson import build_snapshot

@unittest.skipUnless(importlib.util.find_spec("shapely"),"Shapely is installed in the isolated Overture research test job")
class OvertureGeoJsonExportTests(unittest.TestCase):
    def report(self):
        polygon={"type":"Polygon","coordinates":[[[0,0],[1,0],[1,1],[0,1],[0,0]]]}
        return {"release":"2026-12-16.0","schemaVersion":"v2.1.0","aoiWgs84":{"west":-90.2,"south":38.6,"east":-90.1,"north":38.7},
        "aoiResults":{"building":{"featureAudit":[
        {"id":"b2","geometry":{"format":"geojson","data":polygon},"sources":[{"dataset":"OpenStreetMap","property":"/properties/height","record_id":"way/2","confidence":0.93}]},
        {"id":"b1","geometry":{"format":"geojson","data":polygon},"heightMeters":12.0,"sources":[]}]}}}
    def test_sorted_snapshot_preserves_provenance(self):
        collection,manifest=build_snapshot(self.report())
        self.assertEqual([f["id"] for f in collection["features"]],["b1","b2"])
        self.assertEqual(collection["features"][1]["properties"]["sources"][0]["record_id"],"way/2")
        self.assertEqual(collection["features"][1]["properties"]["sources"][0]["property"],"/properties/height")
        self.assertEqual(collection["features"][1]["properties"]["sources"][0]["confidence"],0.93)
        self.assertEqual(manifest["feature_count"],2); self.assertEqual(manifest["license"],"ODbL-1.0")
        self.assertIn("mixed source provenance"," ".join(manifest["limitations"]))
    def test_missing_geometry_rejected(self):
        report=self.report(); report["aoiResults"]["building"]["featureAudit"][0]["geometry"]=None
        with self.assertRaisesRegex(ValueError,"no geometry"): build_snapshot(report)
    def test_duplicate_ids_rejected(self):
        report=self.report(); report["aoiResults"]["building"]["featureAudit"][1]["id"]="b2"
        with self.assertRaisesRegex(ValueError,"unique"): build_snapshot(report)
    def test_missing_release_rejected(self):
        report=self.report(); report["release"]=None
        with self.assertRaisesRegex(ValueError,"release"): build_snapshot(report)
if __name__=="__main__": unittest.main()
