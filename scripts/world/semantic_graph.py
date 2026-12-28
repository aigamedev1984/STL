#!/usr/bin/env python3
"""Build and validate a geometry-independent semantic relationship graph."""
from __future__ import annotations
import argparse, json, unicodedata, uuid
from pathlib import Path
from typing import Any
try:
    from scripts.world.semantic_identity import IDENTITY_NAMESPACE, IdentityError, validate_identity_registry
except ModuleNotFoundError:
    from semantic_identity import IDENTITY_NAMESPACE, IdentityError, validate_identity_registry

SCHEMA_VERSION="1.1.0"
GRAPH_NAMESPACE=uuid.uuid5(IDENTITY_NAMESPACE,"semantic-relationship-graph-v1")
RELATIONSHIPS={
    "belongs_to":("building","block"),
    "has_entrance":("building","entrance"),
    "entrance_of":("entrance","building"),
    "pedestrian_access_to":("entrance","road"),
    "road_incident_to":("road","intersection"),
    "road_uses_connector":("road","connector"),
    "adjacent_to":("block","block"),
}
class SemanticGraphError(ValueError):
    """Raised when a semantic relationship is invalid or ambiguous."""
def _text(value:Any,label:str)->str:
    if not isinstance(value,str) or not value.strip(): raise SemanticGraphError(f"{label} must be a non-empty string")
    return unicodedata.normalize("NFC",value.strip())
def _edge_id(kind:str,source:str,target:str)->str:
    return f"stl:relation:{uuid.uuid5(GRAPH_NAMESPACE,'|'.join((kind,source,target)))}"
def validate_semantic_graph(graph:Any,registry:dict[str,Any])->dict[str,int]:
    validate_identity_registry(registry)
    if not isinstance(graph,dict) or graph.get("type")!="STLWorldSemanticGraph": raise SemanticGraphError("root.type must be STLWorldSemanticGraph")
    if graph.get("schema_version")!=SCHEMA_VERSION or graph.get("registry_id")!=registry["registry_id"]: raise SemanticGraphError("unsupported semantic graph schema or registry_id")
    _text(graph.get("release_id"),"release_id")
    nodes=graph.get("nodes")
    if not isinstance(nodes,list): raise SemanticGraphError("nodes must be an array")
    registry_entries={e["identity_id"]:e for e in registry["entries"]}
    node_ids=set()
    for i,node in enumerate(nodes):
        if not isinstance(node,dict): raise SemanticGraphError(f"nodes[{i}] must be an object")
        iid=_text(node.get("identity_id"),f"nodes[{i}].identity_id")
        if iid in node_ids: raise SemanticGraphError(f"duplicate semantic node: {iid}")
        if iid not in registry_entries: raise SemanticGraphError(f"semantic node is absent from identity registry: {iid}")
        expected=registry_entries[iid]
        if node.get("entity_type")!=expected["entity_type"] or node.get("status")!=expected["status"]:
            raise SemanticGraphError(f"semantic node metadata disagrees with identity registry: {iid}")
        node_ids.add(iid)
    if node_ids!=set(registry_entries): raise SemanticGraphError("semantic graph must include every persistent identity exactly once")
    edges=graph.get("edges")
    if not isinstance(edges,list): raise SemanticGraphError("edges must be an array")
    edge_ids=set(); relation_keys=set()
    for i,edge in enumerate(edges):
        label=f"edges[{i}]"
        if not isinstance(edge,dict): raise SemanticGraphError(f"{label} must be an object")
        kind=edge.get("relationship")
        if kind not in RELATIONSHIPS: raise SemanticGraphError(f"{label}.relationship is unsupported")
        source=_text(edge.get("from_identity_id"),f"{label}.from_identity_id")
        target=_text(edge.get("to_identity_id"),f"{label}.to_identity_id")
        if source==target: raise SemanticGraphError(f"{label} cannot reference itself")
        if source not in registry_entries or target not in registry_entries: raise SemanticGraphError(f"{label} references an unknown identity")
        expected_source,expected_target=RELATIONSHIPS[kind]
        if registry_entries[source]["entity_type"]!=expected_source or registry_entries[target]["entity_type"]!=expected_target:
            raise SemanticGraphError(f"{label} has incompatible endpoint entity types for {kind}")
        if kind=="adjacent_to" and source>=target: raise SemanticGraphError(f"{label}.adjacent_to endpoints must be lexically ordered")
        key=(kind,source,target)
        if key in relation_keys: raise SemanticGraphError(f"duplicate semantic relationship: {kind} {source} {target}")
        relation_keys.add(key)
        edge_id=_text(edge.get("edge_id"),f"{label}.edge_id")
        if edge_id!=_edge_id(kind,source,target): raise SemanticGraphError(f"{label}.edge_id is not deterministic for its endpoints")
        if edge_id in edge_ids: raise SemanticGraphError(f"duplicate edge_id: {edge_id}")
        edge_ids.add(edge_id)
        evidence=edge.get("evidence")
        if not isinstance(evidence,list) or not evidence: raise SemanticGraphError(f"{label}.evidence must contain at least one evidence record")
        seen_evidence=set()
        for j,item in enumerate(evidence):
            if not isinstance(item,dict): raise SemanticGraphError(f"{label}.evidence[{j}] must be an object")
            provider=_text(item.get("provider"),f"{label}.evidence[{j}].provider")
            dataset=_text(item.get("dataset"),f"{label}.evidence[{j}].dataset")
            source_id=_text(item.get("source_id"),f"{label}.evidence[{j}].source_id")
            method=_text(item.get("method"),f"{label}.evidence[{j}].method")
            token=(provider.casefold(),dataset.casefold(),source_id,method)
            if token in seen_evidence: raise SemanticGraphError(f"{label}.evidence contains duplicates")
            seen_evidence.add(token)
    return {"node_count":len(nodes),"edge_count":len(edges),**{f"{kind}_count":sum(e["relationship"]==kind for e in edges) for kind in sorted(RELATIONSHIPS)}}
def build_semantic_graph(registry:dict[str,Any],relationships:list[dict[str,Any]],*,release_id:str)->dict[str,Any]:
    validate_identity_registry(registry)
    release=_text(release_id,"release_id")
    if not isinstance(relationships,list): raise SemanticGraphError("relationships must be an array")
    entries={e["identity_id"]:e for e in registry["entries"]}
    edges=[]; seen=set()
    for i,item in enumerate(relationships):
        if not isinstance(item,dict): raise SemanticGraphError(f"relationships[{i}] must be an object")
        kind=item.get("relationship")
        if kind not in RELATIONSHIPS: raise SemanticGraphError(f"relationships[{i}].relationship is unsupported")
        source=_text(item.get("from_identity_id"),f"relationships[{i}].from_identity_id")
        target=_text(item.get("to_identity_id"),f"relationships[{i}].to_identity_id")
        if source not in entries or target not in entries: raise SemanticGraphError(f"relationships[{i}] references unknown identity")
        key=(kind,source,target)
        if key in seen: raise SemanticGraphError(f"duplicate semantic relationship: {kind} {source} {target}")
        seen.add(key)
        evidence=item.get("evidence")
        if not isinstance(evidence,list) or not evidence: raise SemanticGraphError(f"relationships[{i}].evidence is required")
        edges.append({"edge_id":_edge_id(kind,source,target),"relationship":kind,"from_identity_id":source,"to_identity_id":target,"evidence":sorted(evidence,key=lambda x:(str(x.get("provider","")),str(x.get("dataset","")),str(x.get("source_id","")),str(x.get("method",""))))})
    result={"type":"STLWorldSemanticGraph","schema_version":SCHEMA_VERSION,"registry_id":registry["registry_id"],"release_id":release,"nodes":[{"identity_id":e["identity_id"],"entity_type":e["entity_type"],"status":e["status"]} for e in sorted(registry["entries"],key=lambda x:x["identity_id"])],"edges":sorted(edges,key=lambda x:x["edge_id"])}
    validate_semantic_graph(result,registry)
    return result
def main()->int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("registry",type=Path); p.add_argument("relationships",type=Path); p.add_argument("output",type=Path); p.add_argument("--release-id",required=True); a=p.parse_args()
    registry=json.loads(a.registry.read_text(encoding="utf-8")); relationships=json.loads(a.relationships.read_text(encoding="utf-8"))
    graph=build_semantic_graph(registry,relationships,release_id=a.release_id); a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(graph,indent=2,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps({"valid":True,**validate_semantic_graph(graph,registry)},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
