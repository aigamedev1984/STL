#!/usr/bin/env python3
"""Build a semantic road-to-connector graph from Overture segment references."""
from __future__ import annotations
import argparse,json,math
from pathlib import Path
try:
    from scripts.world.semantic_graph import build_semantic_graph
except ModuleNotFoundError:
    from semantic_graph import build_semantic_graph

def relationships_from_roads(roads:dict,registry:dict)->list[dict]:
    bindings={item["feature_id"]:item["identity_id"] for item in registry.get("feature_bindings",[])}
    relationships=[]
    for road in roads.get("features",[]):
        road_id=road.get("id")
        source_identity=bindings.get("road:"+str(road_id))
        if not source_identity: raise ValueError("road feature has no persistent identity binding")
        connectors=road.get("connectors")
        if not isinstance(connectors,list) or len(connectors)<2: raise ValueError("each Overture road segment must have at least two connector references")
        previous=-1.0; seen=set()
        for connector in connectors:
            if not isinstance(connector,dict): raise ValueError("connector reference must be an object")
            connector_id=connector.get("connector_id"); at=connector.get("at")
            if not isinstance(connector_id,str) or not connector_id: raise ValueError("connector_id must be non-empty")
            if isinstance(at,bool) or not isinstance(at,(int,float)) or not math.isfinite(at) or not 0<=at<=1 or at<previous:
                raise ValueError("connector linear references must be finite, ordered, and within [0,1]")
            if connector_id in seen: raise ValueError("a road segment cannot repeat the same connector ID")
            seen.add(connector_id); previous=float(at)
            target_identity=bindings.get("connector:"+connector_id)
            if not target_identity: raise ValueError("connector has no persistent identity binding")
            relationships.append({"relationship":"road_connects_to","from_identity_id":source_identity,"to_identity_id":target_identity,
                "evidence":[{"provider":"Overture Maps Foundation","dataset":"transportation/segment","source_id":road_id,
                "method":"segment.connectors references connector_id at linear position "+str(at)}]})
    return relationships

def main()->int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--roads",type=Path,required=True); p.add_argument("--registry",type=Path,required=True); p.add_argument("--output",type=Path,required=True); p.add_argument("--release-id",required=True); a=p.parse_args()
    roads=json.loads(a.roads.read_text(encoding="utf-8")); registry=json.loads(a.registry.read_text(encoding="utf-8"))
    relationships=relationships_from_roads(roads,registry); graph=build_semantic_graph(registry,relationships,release_id=a.release_id)
    a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(graph,indent=2,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps({"nodes":len(graph["nodes"]),"edges":len(graph["edges"])},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
