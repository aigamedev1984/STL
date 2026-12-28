import unittest
from scripts.world.build_preview_connectors import build_connector_layer,point_at_fraction

class ConnectorPreviewTests(unittest.TestCase):
    def test_interpolates_by_cumulative_line_length(self):
        point=point_at_fraction([[0,0],[3,0],[3,4]],0.5)
        self.assertAlmostEqual(point[0],3.0)
        self.assertAlmostEqual(point[1],0.5)
    def test_builds_stable_connector_points_from_shared_references(self):
        roads={"source":{"release":"r1"},"features":[
            {"id":"r1","geometry":{"type":"LineString","coordinates":[[0,0],[10,0]]},"connectors":[{"connector_id":"c1","at":0},{"connector_id":"c2","at":1}]},
            {"id":"r2","geometry":{"type":"LineString","coordinates":[[10,0],[10,10]]},"connectors":[{"connector_id":"c2","at":0},{"connector_id":"c3","at":1}]},
        ]}
        registry={"release_id":"r1","feature_bindings":[{"feature_id":"connector:c1","identity_id":"i1"},{"feature_id":"connector:c2","identity_id":"i2"},{"feature_id":"connector:c3","identity_id":"i3"}]}
        layer=build_connector_layer(roads,registry)
        self.assertEqual(layer["feature_count"],3)
        self.assertEqual(layer["features"][1]["geometry"]["coordinates"],[10.0,0.0])
        self.assertEqual(layer["features"][1]["reference_count"],2)
        self.assertEqual(layer["features"][1]["position_status"],"consistent_source_references")
    def test_quarantines_inconsistent_shared_connector(self):
        roads={"source":{"release":"r1"},"features":[
            {"id":"r1","geometry":{"type":"LineString","coordinates":[[0,0],[10,0]]},"connectors":[{"connector_id":"c1","at":0}]},
            {"id":"r2","geometry":{"type":"LineString","coordinates":[[5,0],[15,0]]},"connectors":[{"connector_id":"c1","at":1}]},
        ]}
        registry={"release_id":"r1","feature_bindings":[{"feature_id":"connector:c1","identity_id":"i1"}]}
        layer=build_connector_layer(roads,registry,spread_tolerance_m=0.05)
        self.assertIsNone(layer["features"][0]["geometry"])
        self.assertEqual(layer["features"][0]["position_status"],"quarantined_reference_spread")
    def test_rejects_missing_identity(self):
        roads={"source":{"release":"r1"},"features":[{"id":"r1","geometry":{"type":"LineString","coordinates":[[0,0],[1,0]]},"connectors":[{"connector_id":"c1","at":0}]}]}
        with self.assertRaisesRegex(ValueError,"no persistent identity"):
            build_connector_layer(roads,{"release_id":"r1","feature_bindings":[]})
if __name__=="__main__":unittest.main()
