import json
import tempfile
import unittest
from pathlib import Path
from scripts.world.build_preview_semantic_graph import build
from scripts.world.semantic_identity import build_identity_registry

def source(kind,source_id):
    return {"id":kind+":"+source_id,"kind":kind,"provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation" if kind=="road" else "transportation_connectors","source_id":source_id,"license":"ODbL-1.0"}]}
class PreviewSemanticGraphTests(unittest.TestCase):
    def fixture(self,root):
        roads={"source":{"release":"r1"},"features":[
            {"id":"r1","connectors":[{"connector_id":"c1","at":0.0},{"connector_id":"c2","at":1.0}]},
            {"id":"r2","connectors":[{"connector_id":"c2","at":0.0},{"connector_id":"c3","at":1.0}]},
        ]}
        features=[source("road","r1"),source("road","r2"),source("connector","c1"),source("connector","c2"),source("connector","c3")]
        registry=build_identity_registry(features,release_id="r1")
        roads_path=root/"roads.json"; registry_path=root/"identities.json"; output=root/"graph.json"
        roads_path.write_text(json.dumps(roads));registry_path.write_text(json.dumps(registry))
        return roads_path,registry_path,output
    def test_builds_evidence_backed_edges_from_connector_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths=self.fixture(Path(tmp))
            report=build(*paths,"r1")
            graph=json.loads(paths[2].read_text())
            self.assertEqual(report["road_features"],2)
            self.assertEqual(report["connector_reference_count"],4)
            self.assertEqual(report["road_uses_connector_count"],4)
            self.assertEqual(len(graph["nodes"]),5)
            self.assertEqual(graph["edges"][0]["evidence"][0]["method"],"segment_connector_reference")
    def test_missing_connector_identity_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            roads_path,registry_path,output=self.fixture(Path(tmp))
            registry=json.loads(registry_path.read_text())
            registry["entries"]=[e for e in registry["entries"] if e["entity_type"]!="connector" or e["canonical_source"]["source_id"]!="c1"]
            registry["feature_bindings"]=[b for b in registry["feature_bindings"] if b["feature_id"]!="connector:c1"]
            registry_path.write_text(json.dumps(registry))
            with self.assertRaisesRegex(ValueError,"no persistent identity"):
                build(roads_path,registry_path,output,"r1")
    def test_rejects_out_of_range_connector_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            roads_path,registry_path,output=self.fixture(Path(tmp))
            roads=json.loads(roads_path.read_text());roads["features"][0]["connectors"][0]["at"]=1.5;roads_path.write_text(json.dumps(roads))
            with self.assertRaisesRegex(ValueError,"position fraction"):
                build(roads_path,registry_path,output,"r1")
if __name__=="__main__":unittest.main()
