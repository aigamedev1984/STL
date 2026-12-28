import unittest
from scripts.world.build_preview_identity_registry import normalized_features
from scripts.world.build_preview_semantic_graph import relationships_from_roads
from scripts.world.semantic_identity import build_identity_registry
from scripts.world.semantic_graph import build_semantic_graph,validate_semantic_graph

class PreviewSemanticGraphTests(unittest.TestCase):
    def test_overture_connector_refs_become_persistent_graph_edges(self):
        buildings={"features":[]}
        roads={"features":[
            {"id":"road-a","connectors":[{"connector_id":"connector-1","at":0.0},{"connector_id":"connector-2","at":1.0}]},
            {"id":"road-b","connectors":[{"connector_id":"connector-2","at":0.0},{"connector_id":"connector-3","at":1.0}]},
        ]}
        features,_=normalized_features(buildings,roads)
        registry=build_identity_registry(features,release_id="test")
        relationships=relationships_from_roads(roads,registry)
        graph=build_semantic_graph(registry,relationships,release_id="test")
        report=validate_semantic_graph(graph,registry)
        self.assertEqual(report["road_connects_to_count"],4)
        self.assertEqual(sum(e["entity_type"]=="connector" for e in registry["entries"]),3)
    def test_rejects_missing_connector_identity(self):
        roads={"features":[{"id":"road-a","connectors":[{"connector_id":"missing","at":0.0},{"connector_id":"missing2","at":1.0}]}]}
        registry=build_identity_registry([{"id":"road:road-a","kind":"road","provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation","source_id":"road-a","license":"ODbL-1.0"}]}],release_id="test")
        with self.assertRaisesRegex(ValueError,"no persistent identity binding"): relationships_from_roads(roads,registry)
    def test_rejects_invalid_linear_reference(self):
        roads={"features":[{"id":"road-a","connectors":[{"connector_id":"c1","at":0.8},{"connector_id":"c2","at":0.2}]}]}
        features,_=normalized_features({"features":[]},roads)
        registry=build_identity_registry(features,release_id="test")
        with self.assertRaisesRegex(ValueError,"linear references"): relationships_from_roads(roads,registry)
if __name__=="__main__": unittest.main()
