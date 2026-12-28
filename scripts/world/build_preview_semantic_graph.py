#!/usr/bin/env python3
"""Build evidence-backed road-to-connector topology from Overture segment references."""
from __future__ import annotations
import argparse,json,math
from pathlib import Path
from typing import Any
try:
    from scripts.world.semantic_graph import build_semantic_graph,validate_semantic_graph
except ModuleNotFoundError:
    from semantic_graph import build_semantic_graph,validate_semantic_graph

def build(roads_path:Path,registry_path:Path,output:Path,release_id:str)->dict[str,Any]:
    roads=json.loads(roads_path.read_text(encoding="utf-8"))
    registry=json.loads(registry_path.read_text(encoding="utf-8"))
    if roads.get("source",{}).get("release")!=release_id or registry.get("release_id")!=release_id:
        raise ValueError("road layer and identity registry must match the pinned Overture release")
    bindings={b["feature_id"]:b["identity_id"] for b in registry.get("feature_bindings",[])}
    relationships=[]; references=0; seen_pairs=set()
    for road in roads.get("features",[]):
        road_id=road.get("id")
        road_identity=bindings.get("road:"+str(road_id))
        if not road_identity: raise ValueError(f"road feature has no persistent identity: {road_id}")
        seen_connectors=set()
        for connector in road.get("connectors") or []:
            connector_id=connector.get("connector_id"); position=connector.get("at")
            if not isinstance(connector_id,str) or not connector_id:
                raise ValueError(f"road {road_id} has an invalid connector ID")
            if isinstance(position,bool) or not isinstance(position,(int,float)) or not math.isfinite(position) or not 0<=position<=1:
                raise ValueError(f"road {road_id} has an invalid connector position fraction")
            if connector_id in seen_connectors: raise ValueError(f"road {road_id} repeats connector {connector_id}")
            seen_connectors.add(connector_id)
            connector_identity=bindings.get("connector:"+connector_id)
            if not connector_identity: raise ValueError(f"connector has no persistent identity: {connector_id}")
            pair=(road_identity,connector_identity)
            if pair in seen_pairs: raise ValueError("duplicate road-to-connector relationship")
            seen_pairs.add(pair); references+=1
            relationships.append({"relationship":"road_uses_connector","from_identity_id":road_identity,
                "to_identity_id":connector_identity,"evidence":[{"provider":"Overture Maps Foundation",
                "dataset":"transportation","source_id":road_id,"method":"segment_connector_reference",
                "position_fraction":float(position)}]})
    graph=build_semantic_graph(registry,relationships,release_id=release_id)
    report=validate_semantic_graph(graph,registry)
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(graph,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    return {**report,"connector_reference_count":references,"road_features":len(roads.get("features",[]))}
def main()->int:
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--roads",default="artifacts/map-build/roads-preview.json");p.add_argument("--identities",default="artifacts/map-build/world-identities.json");p.add_argument("--output",default="artifacts/map-build/semantic-graph.json");p.add_argument("--release-id",required=True);a=p.parse_args()
    print(json.dumps(build(Path(a.roads),Path(a.identities),Path(a.output),a.release_id),indent=2,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
