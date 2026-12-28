#!/usr/bin/env python3
"""Aggregate QA for Overture road connector topology; never infer physical intersections."""
from __future__ import annotations
import argparse,json,math
from collections import Counter,defaultdict
from pathlib import Path
from typing import Any

def analyze(roads:dict[str,Any],graph:dict[str,Any])->dict[str,Any]:
    if roads.get("source",{}).get("release")!=graph.get("release_id"):
        raise ValueError("road layer and semantic graph releases do not match")
    road_ids=[feature.get("id") for feature in roads.get("features",[])]
    if any(not isinstance(value,str) or not value for value in road_ids) or len(road_ids)!=len(set(road_ids)):
        raise ValueError("road features require unique non-empty IDs")
    parent={road_id:road_id for road_id in road_ids}
    def find(value):
        while parent[value]!=value:
            parent[value]=parent[parent[value]]
            value=parent[value]
        return value
    def union(a,b):
        a=find(a);b=find(b)
        if a!=b: parent[max(a,b)]=min(a,b)
    connector_roads=defaultdict(list); road_connector_counts=Counter(); position_counts=Counter(); expected_edges=set()
    for feature in roads["features"]:
        road_id=feature["id"]; seen=set()
        for connector in feature.get("connectors") or []:
            if not isinstance(connector,dict): raise ValueError("connector reference must be an object")
            connector_id=connector.get("connector_id"); position=connector.get("at")
            if not isinstance(connector_id,str) or not connector_id: raise ValueError("connector ID must be non-empty")
            if connector_id in seen: raise ValueError(f"road {road_id} repeats connector {connector_id}")
            if isinstance(position,bool) or not isinstance(position,(int,float)) or not math.isfinite(position) or not 0<=position<=1:
                raise ValueError(f"road {road_id} has an invalid connector position fraction")
            seen.add(connector_id); connector_roads[connector_id].append(road_id)
            position_counts["start" if position==0 else "end" if position==1 else "interior"]+=1
            expected_edges.add(("road:"+road_id,"connector:"+connector_id))
        road_connector_counts[len(seen)]+=1
    connector_degree=Counter(len(roads_for_connector) for roads_for_connector in connector_roads.values())
    for roads_for_connector in connector_roads.values():
        for road_id in roads_for_connector[1:]: union(roads_for_connector[0],road_id)
    components=Counter(find(road_id) for road_id in road_ids)
    graph_edges={(edge.get("from_feature_id"),edge.get("to_feature_id")) for edge in []}
    graph_connector_edges={(edge.get("from_identity_id"),edge.get("to_identity_id")) for edge in graph.get("edges",[]) if edge.get("relationship")=="road_uses_connector"}
    # The graph stores persistent IDs, while the source layer stores feature IDs.
    if len(graph_connector_edges)!=len(expected_edges):
        raise ValueError("semantic graph road-to-connector edge count does not match source references")
    return {
        "type":"STLRoadConnectorTopologyQA","schema_version":"1.0.0","source_release":roads.get("source",{}).get("release"),
        "road_feature_count":len(road_ids),"connector_count":len(connector_roads),
        "connector_reference_count":sum(road_connector_counts[key]*key for key in road_connector_counts),
        "connector_degree_histogram":{str(key):connector_degree[key] for key in sorted(connector_degree)},
        "road_connector_count_histogram":{str(key):road_connector_counts[key] for key in sorted(road_connector_counts)},
        "connector_position_fraction_counts":{key:position_counts[key] for key in ("start","interior","end")},
        "road_feature_component_count":len(components),
        "largest_component_road_feature_count":max(components.values(),default=0),
        "singleton_road_component_count":sum(value==1 for value in components.values()),
        "component_size_descending":sorted(components.values(),reverse=True),
        "graph_road_connector_edge_count":len(graph_connector_edges),
        "limitations":["Components are based only on shared Overture connector IDs; they are not proof of navigable routes.",
            "Connector nodes are not automatically physical intersections.",
            "Directionality, access restrictions, turn restrictions, pedestrian links, and vertical separation are not evaluated."]
    }
def main()->int:
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--roads",default="artifacts/map-build/roads-preview.json");p.add_argument("--graph",default="artifacts/map-build/semantic-graph.json");p.add_argument("--output",default="artifacts/map-build/road-topology-qa.json");a=p.parse_args()
    roads=json.loads(Path(a.roads).read_text(encoding="utf-8"));graph=json.loads(Path(a.graph).read_text(encoding="utf-8"))
    report=analyze(roads,graph);out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="limitations"},indent=2,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
