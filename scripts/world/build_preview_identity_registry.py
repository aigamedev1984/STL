#!/usr/bin/env python3
"""Create persistent STL gameplay identities for the local downtown preview layers."""
from __future__ import annotations
import argparse,gzip,hashlib,json
from collections import defaultdict
from pathlib import Path
from typing import Any
try:
    from scripts.world.semantic_identity import build_identity_registry
except ModuleNotFoundError:
    from semantic_identity import build_identity_registry

LICENSE="ODbL-1.0"
def _upstream_alias(source:dict[str,Any],kind:str)->dict[str,str]|None:
    record_id=source.get("record_id")
    provider=source.get("provider") or source.get("dataset")
    if not isinstance(record_id,str) or not record_id.strip() or not isinstance(provider,str) or not provider.strip():
        return None
    provider=provider.strip()
    if provider.casefold() in {"osm","openstreetmap"}: provider="OpenStreetMap"
    source_id=record_id.split("@",1)[0] if provider=="OpenStreetMap" else record_id
    return {"provider":provider,"dataset":"upstream:"+kind,"source_id":source_id,"license":source.get("license") or LICENSE}
def normalized_features(buildings:dict[str,Any],roads:dict[str,Any])->tuple[list[dict[str,Any]],dict[str,int]]:
    candidates=[]; counts=defaultdict(int)
    for layer,kind in ((buildings,"building"),(roads,"road")):
        for feature in layer.get("features",[]):
            feature_id=feature.get("id")
            if not isinstance(feature_id,str) or not feature_id: raise ValueError(f"{kind} feature has no stable Overture feature ID")
            canonical={"provider":"Overture Maps Foundation","dataset":kind+"s" if kind=="building" else "transportation","source_id":feature_id,"license":LICENSE}
            upstream=[]
            for source in feature.get("sources",[]):
                alias=_upstream_alias(source,kind)
                if alias:
                    key=(alias["provider"].casefold(),alias["dataset"].casefold(),alias["source_id"])
                    counts[key]+=1; upstream.append((key,alias))
            candidates.append({"id":kind+":"+feature_id,"kind":kind,"provenance":[canonical],"upstream":upstream})
    connector_ids=set(); connector_reference_count=0
    for road in roads.get("features",[]):
        seen_connectors=set()
        for connector in road.get("connectors") or []:
            if not isinstance(connector,dict): raise ValueError("road connector references must be objects")
            connector_id=connector.get("connector_id"); at=connector.get("at")
            if not isinstance(connector_id,str) or not connector_id.strip(): raise ValueError("road connector ID must be non-empty")
            if isinstance(at,bool) or not isinstance(at,(int,float)) or not 0<=at<=1: raise ValueError("road connector position must be a finite fraction in [0,1]")
            if connector_id in seen_connectors: raise ValueError("road feature contains a duplicate connector reference")
            seen_connectors.add(connector_id); connector_ids.add(connector_id); connector_reference_count+=1
    result=[]
    unique_aliases=0
    for item in candidates:
        provenance=list(item["provenance"])
        for key,alias in item["upstream"]:
            if counts[key]==1:
                provenance.append(alias); unique_aliases+=1
        result.append({"id":item["id"],"kind":item["kind"],"provenance":provenance})
    for connector_id in sorted(connector_ids):
        result.append({"id":"connector:"+connector_id,"kind":"connector","provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation_connectors","source_id":connector_id,"license":LICENSE}]})
    return result,{"feature_count":len(result),"connector_count":len(connector_ids),"connector_reference_count":connector_reference_count,"unique_upstream_alias_count":unique_aliases,"ambiguous_upstream_alias_count":sum(1 for count in counts.values() if count>1)}
def build(build_dir:Path,output:Path,release_id:str,previous_path:Path|None=None,previous_sha256:str|None=None)->dict[str,Any]:
    buildings=json.loads((build_dir/"buildings-preview.json").read_text(encoding="utf-8"))
    roads=json.loads((build_dir/"roads-preview.json").read_text(encoding="utf-8"))
    if buildings.get("source",{}).get("release")!=release_id or roads.get("source",{}).get("release")!=release_id:
        raise ValueError("building and road layers must match the requested pinned Overture release")
    features,stats=normalized_features(buildings,roads)
    if previous_path and previous_path.exists():
        previous_bytes=previous_path.read_bytes()
        if previous_sha256 and hashlib.sha256(previous_bytes).hexdigest()!=previous_sha256: raise ValueError("previous identity asset checksum does not match the committed manifest")
        if previous_path.name.endswith(".gz"): previous_bytes=gzip.decompress(previous_bytes)
        previous=json.loads(previous_bytes)
    else: previous=None
    registry=build_identity_registry(features,release_id=release_id,previous_registry=previous)
    registry["build_summary"]=stats
    registry["source_reconciliation"]={"canonical_identity_source":"Overture feature ID scoped by entity type and dataset","upstream_aliases":"retained only when globally unique within the current building+road package","ambiguous_aliases":"omitted and counted; never assigned arbitrarily","osm_record_version":"stripped from upstream alias because OSM primitive identity is stable across edit versions"}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(registry,indent=2,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf-8")
    return registry
def main()->int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--build-dir",default="artifacts/map-build"); p.add_argument("--previous",type=Path); p.add_argument("--previous-sha256"); p.add_argument("--output",default="artifacts/map-build/world-identities.json"); p.add_argument("--release-id",required=True); a=p.parse_args()
    registry=build(Path(a.build_dir),Path(a.output),a.release_id,a.previous,a.previous_sha256)
    print(json.dumps({"identity_count":len(registry["entries"]),**registry.get("build_summary",{})},indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
