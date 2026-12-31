#!/usr/bin/env python3
"""Build and validate persistent gameplay identities independent of map geometry."""
from __future__ import annotations
import argparse, copy, json, re, unicodedata, uuid
from pathlib import Path
from typing import Any
SCHEMA_VERSION="1.3.0"
REGISTRY_ID="stl:saint-louis"
IDENTITY_NAMESPACE=uuid.UUID("ef30f2c0-7f6a-5e95-9a65-8b2f80f2d941")
ENTITY_TYPES={"building","road","connector","block","entrance","intersection","place","water","vegetation","landmark","terrain"}
ENTITY_TYPES_BY_SCHEMA={
    "1.1.0": {"building","road","block","entrance","intersection","water","vegetation","landmark","terrain"},
    "1.2.0": {"building","road","connector","block","entrance","intersection","water","vegetation","landmark","terrain"},
    "1.3.0": ENTITY_TYPES,
}
STATUSES={"active","retired","merged","split"}
IDENTITY_PATTERN=re.compile(r"^stl:([a-z]+):([0-9a-f]{8}-[0-9a-f]{4}-[5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})$")
class IdentityError(ValueError):
    """Identity reconciliation cannot be performed safely."""
def _text(value:Any,label:str)->str:
    if not isinstance(value,str) or not value.strip(): raise IdentityError(f"{label} must be a non-empty string")
    return unicodedata.normalize("NFC",value.strip())
def source_alias(source:dict[str,Any])->dict[str,str]:
    if not isinstance(source,dict): raise IdentityError("source provenance must be an object")
    return {"provider":_text(source.get("provider"),"source.provider").casefold(),"dataset":_text(source.get("dataset"),"source.dataset").casefold(),"source_id":_text(source.get("source_id"),"source.source_id"),"license":_text(source.get("license"),"source.license")}
def alias_key(alias:dict[str,str])->tuple[str,str,str]:
    a=source_alias(alias); return a["provider"],a["dataset"],a["source_id"]
def _identity_id(entity_type:str,canonical:dict[str,str])->str:
    return f"stl:{entity_type}:{uuid.uuid5(IDENTITY_NAMESPACE,'|'.join((entity_type,*alias_key(canonical))))}"
def validate_identity_registry(registry:Any)->dict[str,int]:
    if not isinstance(registry,dict) or registry.get("type")!="STLWorldIdentityRegistry": raise IdentityError("root.type must be STLWorldIdentityRegistry")
    schema_version=registry.get("schema_version")
    if schema_version not in ENTITY_TYPES_BY_SCHEMA or registry.get("registry_id")!=REGISTRY_ID: raise IdentityError("unsupported identity registry schema or registry_id")
    _text(registry.get("release_id"),"release_id")
    entries=registry.get("entries")
    if not isinstance(entries,list): raise IdentityError("entries must be an array")
    ids=set(); aliases={}; counts={k:0 for k in sorted(ENTITY_TYPES)}
    for i,e in enumerate(entries):
        label=f"entries[{i}]"
        if not isinstance(e,dict): raise IdentityError(f"{label} must be an object")
        iid=_text(e.get("identity_id"),f"{label}.identity_id"); match=IDENTITY_PATTERN.fullmatch(iid)
        if not match or match.group(1)!=e.get("entity_type"): raise IdentityError(f"{label}.identity_id must be a valid STL identity matching entity_type")
        if iid in ids: raise IdentityError(f"duplicate identity_id: {iid}")
        ids.add(iid); kind=e.get("entity_type")
        if kind not in ENTITY_TYPES_BY_SCHEMA[schema_version]: raise IdentityError(f"{label}.entity_type is unsupported for registry schema {schema_version}")
        counts[kind]+=1; canonical=source_alias(e.get("canonical_source")); source_aliases=e.get("source_aliases")
        if not isinstance(source_aliases,list) or not source_aliases: raise IdentityError(f"{label}.source_aliases must be a non-empty array")
        if alias_key(canonical) not in {alias_key(a) for a in source_aliases}: raise IdentityError(f"{label}.canonical_source must appear in source_aliases")
        for key in {alias_key(canonical),*(alias_key(a) for a in source_aliases)}:
            old=aliases.get(key)
            if old is not None and old!=iid: raise IdentityError(f"source alias maps to multiple identities: {'|'.join(key)}")
            aliases[key]=iid
        if e.get("status") not in STATUSES: raise IdentityError(f"{label}.status is unsupported")
        successors=e.get("successor_identity_ids",[])
        if not isinstance(successors,list) or any(not isinstance(s,str) or not s for s in successors): raise IdentityError(f"{label}.successor_identity_ids must be an array of IDs")
        if e["status"] in {"merged","split"} and not successors: raise IdentityError(f"{label}.{e['status']} requires explicit successor_identity_ids")
        if iid in successors or len(successors)!=len(set(successors)): raise IdentityError(f"{label}.successor_identity_ids contains self-reference or duplicates")
        _text(e.get("created_in"),f"{label}.created_in"); _text(e.get("last_seen_in"),f"{label}.last_seen_in")
    bindings = registry.get("feature_bindings", [])
    if not isinstance(bindings, list):
        raise IdentityError("feature_bindings must be an array")
    bound_features: set[str] = set()
    entries_by_id = {entry["identity_id"]: entry for entry in entries}
    for index, binding in enumerate(bindings):
        if not isinstance(binding, dict):
            raise IdentityError(f"feature_bindings[{index}] must be an object")
        feature_id = _text(binding.get("feature_id"), f"feature_bindings[{index}].feature_id")
        identity_id = _text(binding.get("identity_id"), f"feature_bindings[{index}].identity_id")
        if feature_id in bound_features:
            raise IdentityError(f"duplicate feature binding: {feature_id}")
        if identity_id not in ids:
            raise IdentityError(f"feature binding references unknown identity: {identity_id}")
        feature_type = feature_id.split(":", 1)[0]
        # Some legacy normalized feature IDs are provider-prefixed (for example
        # osm:way/123); only enforce a type prefix when the prefix is a known
        # entity type. New typed bindings use building:..., place:..., etc.
        if feature_type in ENTITY_TYPES and feature_type != entries_by_id[identity_id]["entity_type"]:
            raise IdentityError(f"feature binding entity type mismatch: {feature_id}")
        bound_features.add(feature_id)
    for e in entries:
        for successor in e.get("successor_identity_ids",[]):
            if successor not in ids: raise IdentityError(f"successor identity does not exist: {successor}")
    return {"entry_count":len(entries),"unique_identity_count":len(ids),**{f"{k}_count":v for k,v in counts.items()}}
def build_identity_registry(features:list[dict[str,Any]],*,release_id:str,previous_registry:dict[str,Any]|None=None)->dict[str,Any]:
    """Preserve exact source identities; ambiguous merges/splits require reviewed migrations."""
    release=_text(release_id,"release_id")
    previous=copy.deepcopy(previous_registry) if previous_registry is not None else {"type":"STLWorldIdentityRegistry","schema_version":SCHEMA_VERSION,"registry_id":REGISTRY_ID,"release_id":release,"entries":[]}
    # Validate against the schema the file actually declares before upgrading it.
    validate_identity_registry(previous)
    if previous.get("schema_version") in {"1.1.0","1.2.0"}: previous["schema_version"]=SCHEMA_VERSION
    if not isinstance(features,list): raise IdentityError("features must be an array")
    entries={e["identity_id"]:e for e in previous["entries"]}; alias_to_id={}
    for e in previous["entries"]:
        for a in [e["canonical_source"],*e["source_aliases"]]:
            key=alias_key(a); old=alias_to_id.get(key)
            if old is not None and old!=e["identity_id"]: raise IdentityError(f"previous registry has conflicting source alias: {'|'.join(key)}")
            alias_to_id[key]=e["identity_id"]
    seen={}; seen_feature_ids=set(); feature_bindings=[]
    for i,f in enumerate(features):
        if not isinstance(f,dict): raise IdentityError(f"features[{i}] must be an object")
        feature_id=_text(f.get("id"),f"features[{i}].id")
        if feature_id in seen_feature_ids: raise IdentityError(f"duplicate current feature id: {feature_id}")
        seen_feature_ids.add(feature_id); kind=f.get("kind")
        if kind not in ENTITY_TYPES: raise IdentityError(f"features[{i}].kind is unsupported for persistent identity")
        provenance=f.get("provenance")
        if not isinstance(provenance,list) or not provenance: raise IdentityError(f"features[{i}].provenance must contain source records")
        alias_details={alias_key(s):source_alias(s) for s in provenance}; aliases=sorted(alias_details)
        for key in aliases:
            if key in seen: raise IdentityError(f"current source alias appears on multiple features: {'|'.join(key)}")
            seen[key]=i
        matches={alias_to_id[k] for k in aliases if k in alias_to_id}
        if len(matches)>1: raise IdentityError(f"feature {i} matches multiple prior identities; explicit merge/split review required")
        if matches:
            iid=next(iter(matches)); e=entries[iid]
            if e["entity_type"]!=kind: raise IdentityError(f"source alias changes entity type for {iid}")
            merged={alias_key(a):source_alias(a) for a in [*e["source_aliases"],*provenance]}
            e["source_aliases"]=[merged[k] for k in sorted(merged)]; e["last_seen_in"]=release
            if e["status"]!="active": raise IdentityError(f"retired or superseded identity reappeared: {iid}; explicit reactivation review required")
        else:
            canonical=alias_details[aliases[0]]; iid=_identity_id(kind,canonical)
            if iid in entries: raise IdentityError(f"deterministic identity collision: {iid}")
            e={"identity_id":iid,"entity_type":kind,"canonical_source":canonical,"source_aliases":[alias_details[k] for k in aliases],"status":"active","successor_identity_ids":[],"created_in":release,"last_seen_in":release}
            entries[iid]=e
        for key in aliases: alias_to_id[key]=iid
        feature_bindings.append({"feature_id":feature_id,"identity_id":iid})
    result={"type":"STLWorldIdentityRegistry","schema_version":SCHEMA_VERSION,"registry_id":REGISTRY_ID,"release_id":release,"identity_policy":{"identity_namespace":str(IDENTITY_NAMESPACE),"stable_key":"entity_type + canonical_source(provider,dataset,source_id)","geometry_independent":True,"source_id_changes":"preserve only through an explicitly recorded source alias or reviewed migration","missing_from_partial_refresh":"retain existing identity; never auto-retire","merge_split":"requires explicit reviewed successor mapping"},"entries":sorted(entries.values(),key=lambda e:e["identity_id"]),"feature_bindings":sorted(feature_bindings,key=lambda b:b["feature_id"])}
    validate_identity_registry(result); return result
def main()->int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("features",type=Path); p.add_argument("output",type=Path); p.add_argument("--release-id",required=True); p.add_argument("--previous",type=Path); a=p.parse_args()
    features=json.loads(a.features.read_text(encoding="utf-8")); previous=json.loads(a.previous.read_text(encoding="utf-8")) if a.previous else None
    registry=build_identity_registry(features,release_id=a.release_id,previous_registry=previous); a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(registry,indent=2,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps({"valid":True,**validate_identity_registry(registry)},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
