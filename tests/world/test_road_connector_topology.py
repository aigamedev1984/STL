import unittest
from scripts.world.analyze_road_connector_topology import analyze

class RoadConnectorTopologyTests(unittest.TestCase):
    def test_reports_shared_connector_components_without_claiming_routes(self):
        roads={"source":{"release":"r1"},"features":[
            {"id":"r1","connectors":[{"connector_id":"c1","at":0.0},{"connector_id":"c2","at":1.0}]},
            {"id":"r2","connectors":[{"connector_id":"c2","at":0.0},{"connector_id":"c3","at":1.0}]},
            {"id":"r3","connectors":[{"connector_id":"c4","at":0.0},{"connector_id":"c5","at":1.0}]},
        ]}
        graph={"release_id":"r1","edges":[
            {"relationship":"road_uses_connector","from_identity_id":"road1","to_identity_id":"c1"},
            {"relationship":"road_uses_connector","from_identity_id":"road1","to_identity_id":"c2"},
            {"relationship":"road_uses_connector","from_identity_id":"road2","to_identity_id":"c2"},
            {"relationship":"road_uses_connector","from_identity_id":"road2","to_identity_id":"c3"},
            {"relationship":"road_uses_connector","from_identity_id":"road3","to_identity_id":"c4"},
            {"relationship":"road_uses_connector","from_identity_id":"road3","to_identity_id":"c5"},
        ]}
        report=analyze(roads,graph)
        self.assertEqual(report["connector_count"],5)
        self.assertEqual(report["connector_reference_count"],6)
        self.assertEqual(report["road_feature_component_count"],2)
        self.assertEqual(report["largest_component_road_feature_count"],2)
        self.assertEqual(report["singleton_road_component_count"],1)
        self.assertEqual(report["connector_degree_histogram"],{"1":4,"2":1})
    def test_rejects_release_mismatch(self):
        with self.assertRaisesRegex(ValueError,"releases do not match"):
            analyze({"source":{"release":"a"},"features":[]},{"release_id":"b","edges":[]})
    def test_rejects_duplicate_connector_on_one_road(self):
        roads={"source":{"release":"r1"},"features":[{"id":"r1","connectors":[{"connector_id":"c1","at":0},{"connector_id":"c1","at":1}]}]}
        with self.assertRaisesRegex(ValueError,"repeats connector"):
            analyze(roads,{"release_id":"r1","edges":[]})
    def test_rejects_graph_edge_count_mismatch(self):
        roads={"source":{"release":"r1"},"features":[{"id":"r1","connectors":[{"connector_id":"c1","at":0}]}]}
        with self.assertRaisesRegex(ValueError,"edge count"):
            analyze(roads,{"release_id":"r1","edges":[]})
if __name__=="__main__":unittest.main()
