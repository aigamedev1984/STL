from __future__ import annotations
import copy
import unittest
from scripts.world.semantic_identity import build_identity_registry
from scripts.world.semantic_graph import SemanticGraphError,build_semantic_graph,validate_semantic_graph

def source(kind,source_id):
    return {"id":source_id,"kind":kind,"provenance":[{"provider":"STL-Test","dataset":kind,"source_id":source_id,"license":"CC0-1.0"}]}
def sample():
    features=[source("building","b1"),source("block","blk1"),source("entrance","e1"),source("road","r1"),source("intersection","i1")]
    registry=build_identity_registry(features,release_id="sample-1")
    ids={e["canonical_source"]["source_id"]:e["identity_id"] for e in registry["entries"]}
    evidence=[{"provider":"survey","dataset":"test","source_id":"record-1","method":"reviewed_fixture"}]
    rels=[
        {"relationship":"belongs_to","from_identity_id":ids["b1"],"to_identity_id":ids["blk1"],"evidence":evidence},
        {"relationship":"has_entrance","from_identity_id":ids["b1"],"to_identity_id":ids["e1"],"evidence":evidence},
        {"relationship":"pedestrian_access_to","from_identity_id":ids["e1"],"to_identity_id":ids["r1"],"evidence":evidence},
        {"relationship":"road_incident_to","from_identity_id":ids["r1"],"to_identity_id":ids["i1"],"evidence":evidence},
        {"relationship":"road_connects_to","from_identity_id":ids["r1"],"to_identity_id":ids["c1"],"evidence":evidence},
    ]
    return registry,rels,ids
class SemanticGraphTests(unittest.TestCase):
    def test_builds_deterministic_graph_with_registry_nodes(self):
        registry,rels,_=sample()
        a=build_semantic_graph(registry,rels,release_id="graph-1")
        b=build_semantic_graph(registry,rels,release_id="graph-1")
        self.assertEqual(a,b); self.assertEqual(validate_semantic_graph(a,registry)["node_count"],6); self.assertEqual(len(a["edges"]),5)
    def test_road_connects_to_requires_connector_entity(self):
        registry,rels,ids=sample()
        rels.append({"relationship":"road_connects_to","from_identity_id":ids["r1"],"to_identity_id":ids["c1"],"evidence":[{"provider":"test","dataset":"transportation","source_id":"r1","method":"connector-reference"}]})
        graph=build_semantic_graph(registry,rels,release_id="graph")
        self.assertEqual(graph["edges"][-1]["relationship"],"road_connects_to")

    def test_rejects_wrong_endpoint_types(self):
        registry,rels,ids=sample()
        rels[0]["to_identity_id"]=ids["r1"]
        with self.assertRaisesRegex(SemanticGraphError,"incompatible endpoint"): build_semantic_graph(registry,rels,release_id="bad")
    def test_rejects_unknown_identity(self):
        registry,rels,_=sample(); rels[0]["to_identity_id"]="stl:block:00000000-0000-5000-8000-000000000000"
        with self.assertRaisesRegex(SemanticGraphError,"unknown identity"): build_semantic_graph(registry,rels,release_id="bad")
    def test_rejects_duplicate_edges(self):
        registry,rels,_=sample()
        with self.assertRaisesRegex(SemanticGraphError,"duplicate semantic relationship"): build_semantic_graph(registry,[rels[0],rels[0]],release_id="bad")
    def test_rejects_missing_evidence(self):
        registry,rels,_=sample(); rels[0]["evidence"]=[]
        with self.assertRaisesRegex(SemanticGraphError,"evidence is required"): build_semantic_graph(registry,rels,release_id="bad")
    def test_rejects_modified_edge_id(self):
        registry,rels,_=sample(); graph=build_semantic_graph(registry,rels,release_id="graph")
        graph["edges"][0]["edge_id"]="stl:relation:wrong"
        with self.assertRaisesRegex(SemanticGraphError,"not deterministic"): validate_semantic_graph(graph,registry)
    def test_rejects_incomplete_node_set(self):
        registry,rels,_=sample(); graph=build_semantic_graph(registry,rels,release_id="graph")
        graph["nodes"].pop()
        with self.assertRaisesRegex(SemanticGraphError,"every persistent identity"): validate_semantic_graph(graph,registry)
    def test_rejects_self_relationship(self):
        registry,rels,ids=sample(); rels[0]["to_identity_id"]=ids["b1"]
        with self.assertRaisesRegex(SemanticGraphError,"unknown identity|incompatible endpoint|cannot reference itself"): build_semantic_graph(registry,rels,release_id="bad")
if __name__=="__main__": unittest.main()
