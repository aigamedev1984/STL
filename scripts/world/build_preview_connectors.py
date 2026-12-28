#!/usr/bin/env python3
"""Derive 2D connector positions from Overture segment geometry and connector fractions."""
from __future__ import annotations
import argparse,json,math
from collections import defaultdict
from pathlib import Path
from typing import Any

class ConnectorPreviewError(ValueError): pass

def point_at_fraction(line:list[list[float]],fraction:float)->tuple[float,float]:
    if not isinstance(line,list) or len(line)<2: raise ConnectorPreviewError("road line needs at least two positions")
    segments=[];total=0.0
    for first,second in zip(line,line[1:]):
        if not isinstance(first,(list,tuple)) or not isinstance(second,(list,tuple)) or len(first)<2 or len(second)<2:
            raise ConnectorPreviewError("road line positions must contain east/north coordinates")
        x1,y1=float(first[0]),float(first[1]);x2,y2=float(second[0]),float(second[1])
        if not all(math.isfinite(v) for v in (x1,y1,x2,y2)): raise ConnectorPreviewError("road coordinates must be finite")
        length=math.hypot(x2-x1,y2-y1);segments.append((x1,y1,x2,y2,length));total+=length
    if total<=0: raise ConnectorPreviewError("road line has zero length")
    remaining=fraction*total
    for index,(x1,y1,x2,y2,length) in enumerate(segments):
        if remaining<=length or index==len(segments)-1:
            t=0.0 if length==0 else max(0.0,min(1.0,remaining/length))
            return x1+(x2-x1)*t,y1+(y2-y1)*t
        remaining-=length
    raise ConnectorPreviewError("unable to interpolate connector position")

def build_connector_layer(roads:dict[str,Any],registry:dict[str,Any],spread_tolerance_m:float=0.05)->dict[str,Any]:
    if isinstance(spread_tolerance_m,bool) or not isinstance(spread_tolerance_m,(int,float)) or not math.isfinite(spread_tolerance_m) or spread_tolerance_m<0:
        raise ConnectorPreviewError("spread tolerance must be finite and non-negative")
    release=roads.get("source",{}).get("release")
    if not release or registry.get("release_id")!=release: raise ConnectorPreviewError("road layer and identity registry release mismatch")
    bindings={b["feature_id"]:b["identity_id"] for b in registry.get("feature_bindings",[])}
    samples=defaultdict(list)
    for road in roads.get("features",[]):
        road_id=road.get("id");geometry=road.get("geometry") or {}
        if geometry.get("type")!="LineString": raise ConnectorPreviewError("connector derivation requires LineString road geometry")
        for reference in road.get("connectors") or []:
            connector_id=reference.get("connector_id");fraction=reference.get("at")
            if not isinstance(connector_id,str) or not connector_id: raise ConnectorPreviewError("connector ID must be non-empty")
            if isinstance(fraction,bool) or not isinstance(fraction,(int,float)) or not math.isfinite(fraction) or not 0<=fraction<=1:
                raise ConnectorPreviewError("connector fraction must be finite and in [0,1]")
            point=point_at_fraction(geometry.get("coordinates"),float(fraction))
            samples[connector_id].append({"road_feature_id":road_id,"position_fraction":float(fraction),"point":point})
    features=[]
    for connector_id,observations in sorted(samples.items()):
        points=[item["point"] for item in observations]
        max_spread=max((math.hypot(a[0]-b[0],a[1]-b[1]) for i,a in enumerate(points) for b in points[i+1:]),default=0.0)
        consistent=max_spread<=spread_tolerance_m
        identity_id=bindings.get("connector:"+connector_id)
        if not identity_id: raise ConnectorPreviewError("connector has no persistent identity: "+connector_id)
        position=[sum(point[0] for point in points)/len(points),sum(point[1] for point in points)/len(points)] if consistent else None
        features.append({"id":connector_id,"identity_id":identity_id,
            "geometry":{"type":"Point","coordinates":position} if position is not None else None,
            "position_status":"consistent_source_references" if consistent else "quarantined_reference_spread",
            "reference_count":len(observations),"max_reference_spread_m":max_spread,
            "observations":[{"road_feature_id":item["road_feature_id"],"position_fraction":item["position_fraction"]} for item in observations]})
    return {"type":"STLPreviewConnectorLayer","schema_version":"0.1.0","feature_count":len(features),
        "coordinate_reference":{"projected":"EPSG:6344","axis_order":["east","north"],"units":"metres"},
        "source":{"provider":"Overture Maps Foundation","release":release,"dataset":"transportation/segment.connectors"},
        "position_method":"interpolate_road_geometry_by_normalized_connector_fraction",
        "spread_tolerance_m":float(spread_tolerance_m),"features":features,
        "limitations":["Connector positions are derived from source road geometry and connector fractions, not independently surveyed point coordinates.",
            "The project origin is provisional; positions are local EPSG:6344 east/north metres relative to the current HAER site locator.",
            "Quarantined connectors retain identity and observations but have no usable point geometry.",
            "Connector nodes are not automatically physical intersections."]}
def main()->int:
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--roads",default="artifacts/map-build/roads-preview.json");p.add_argument("--identities",default="artifacts/map-build/world-identities.json");p.add_argument("--output",default="artifacts/map-build/connectors-preview.json");p.add_argument("--spread-tolerance",type=float,default=0.05);a=p.parse_args()
    roads=json.loads(Path(a.roads).read_text(encoding="utf-8"));registry=json.loads(Path(a.identities).read_text(encoding="utf-8"))
    layer=build_connector_layer(roads,registry,a.spread_tolerance);out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(layer,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"connector_count":layer["feature_count"],"consistent_count":sum(x["position_status"]=="consistent_source_references" for x in layer["features"]),"quarantined_count":sum(x["position_status"]!="consistent_source_references" for x in layer["features"]),"max_reference_spread_m":max((x["max_reference_spread_m"] for x in layer["features"]),default=0)},indent=2))
    return 0
if __name__=="__main__":raise SystemExit(main())
