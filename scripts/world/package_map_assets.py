#!/usr/bin/env python3
"""Package generated downtown map layers as immutable, checksummed GitHub assets."""
from __future__ import annotations
import argparse, gzip, hashlib, json, math, re
from datetime import datetime, timezone
from pathlib import Path
try:
    from scripts.world.semantic_identity import validate_identity_registry
    from scripts.world.semantic_graph import validate_semantic_graph
except ModuleNotFoundError:
    from semantic_identity import validate_identity_registry
    from semantic_graph import validate_semantic_graph

LIMIT = 75 * 1024 * 1024
PATTERNS = [re.compile(r"^(buildings-preview|roads-preview|terrain-preview|world-identities|semantic-graph|connectors-preview)\.[0-9a-f]{16}\.(json|json\.gz|bin\.gz)$")]

class PackageError(ValueError): pass

def sha(data): return hashlib.sha256(data).hexdigest()
def load(path):
    try: value=json.loads(path.read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as error: raise PackageError(f"Invalid {path}: {error}") from error
    if not isinstance(value,dict): raise PackageError(f"{path} must be a JSON object")
    return value

def write_asset(root, stem, suffix, payload, schema):
    if len(payload)>LIMIT: raise PackageError(f"{stem} asset exceeds the 75 MiB single-file gate; spatial chunking is required")
    name=f"{stem}.{sha(payload)[:16]}.{suffix}"
    (root/name).write_bytes(payload)
    return {"file":name,"sha256":sha(payload),"bytes":len(payload),"schema_version":str(schema),
            "media_type":"application/gzip" if suffix.endswith(".gz") else "application/json"}

def package(build_dir, output_dir, release):
    bp=build_dir/"buildings-preview.json"; rp=build_dir/"roads-preview.json"
    tp=build_dir/"terrain-preview.json"; dp=build_dir/"terrain-preview.bin.gz"; ip=build_dir/"world-identities.json"; sp=build_dir/"semantic-graph.json"; cp=build_dir/"connectors-preview.json"
    bb=bp.read_bytes(); rb=rp.read_bytes(); db=dp.read_bytes(); ib=ip.read_bytes(); sb=sp.read_bytes(); identity_gzip=gzip.compress(ib,compresslevel=9,mtime=0); semantic_gzip=gzip.compress(sb,compresslevel=9,mtime=0); cb=cp.read_bytes(); connector_gzip=gzip.compress(cb,compresslevel=9,mtime=0)
    buildings=load(bp); roads=load(rp); terrain=load(tp); identities=load(ip); semantic_graph=load(sp); connectors=load(cp)
    validate_identity_registry(identities)
    if identities.get("release_id")!=release: raise PackageError("identity registry release does not match map source release")
    for layer,kind,label in ((buildings,"STLPreviewBuildingLayer","buildings"),(roads,"STLPreviewRoadLayer","roads"),(terrain,"STLPreviewTerrainGrid","terrain")):
        if layer.get("type")!=kind: raise PackageError(f"Unsupported {label} layer")
    for layer,label in ((buildings,"buildings"),(roads,"roads")):
        if not isinstance(layer.get("features"),list) or not layer["features"] or layer.get("feature_count")!=len(layer["features"]):
            raise PackageError(f"{label} layer is empty or has a mismatched feature count")
        source=layer.get("source") or {}
        if source.get("release")!=release or source.get("license")!="ODbL-1.0":
            raise PackageError(f"{label} layer has an unexpected release or license")
    connector_ids={c["connector_id"] for feature in roads.get("features",[]) for c in (feature.get("connectors") or [])}
    expected_bindings={("building:"+f["id"]) for f in buildings.get("features",[])} | {("road:"+f["id"]) for f in roads.get("features",[])} | {("connector:"+cid) for cid in connector_ids}
    actual_bindings={b.get("feature_id") for b in identities.get("feature_bindings",[])}
    if actual_bindings!=expected_bindings: raise PackageError("identity feature bindings do not exactly cover building, road, and connector features")
    graph_report=validate_semantic_graph(semantic_graph,identities)
    if semantic_graph.get("release_id")!=release: raise PackageError("semantic graph release does not match map source release")
    if connectors.get("type")!="STLPreviewConnectorLayer" or connectors.get("schema_version")!="0.1.0" or connectors.get("source",{}).get("release")!=release or connectors.get("feature_count")!=len(connectors.get("features",[])): raise PackageError("connector preview schema, count, or release mismatch")
    connector_features=connectors.get("features",[])
    connector_feature_ids=[feature.get("id") for feature in connector_features]
    if len(connector_feature_ids)!=len(set(connector_feature_ids)) or set(connector_feature_ids)!=connector_ids: raise PackageError("connector preview features do not exactly cover source connector IDs")
    connector_identity_ids={entry["identity_id"] for entry in identities["entries"] if entry["entity_type"]=="connector"}
    for feature in connector_features:
        if feature.get("identity_id") not in connector_identity_ids: raise PackageError("connector preview references an unknown persistent identity")
        spread=feature.get("max_reference_spread_m"); refs=feature.get("reference_count")
        if isinstance(spread,bool) or not isinstance(spread,(int,float)) or not math.isfinite(spread) or spread<0 or isinstance(refs,bool) or not isinstance(refs,int) or refs<1 or len(feature.get("observations",[]))!=refs: raise PackageError("connector reference diagnostics are invalid")
        if feature.get("position_status")=="consistent_source_references":
            point=feature.get("geometry",{}).get("coordinates") if isinstance(feature.get("geometry"),dict) else None
            if spread>connectors.get("spread_tolerance_m",0.05) or not isinstance(point,list) or len(point)!=2 or any(isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) for value in point): raise PackageError("consistent connector needs finite 2D coordinates within spread tolerance")
        elif feature.get("position_status")=="quarantined_reference_spread":
            if feature.get("geometry") is not None or spread<=connectors.get("spread_tolerance_m",0.05): raise PackageError("quarantined connector must exceed tolerance and cannot expose a usable position")
        else: raise PackageError("connector position status is unsupported")
    identity_by_feature={b["feature_id"]:b["identity_id"] for b in identities["feature_bindings"]}
    expected_edges={(identity_by_feature["road:"+feature["id"]],identity_by_feature["connector:"+c["connector_id"]]) for feature in roads.get("features",[]) for c in (feature.get("connectors") or [])}
    actual_edges={(edge["from_identity_id"],edge["to_identity_id"]) for edge in semantic_graph["edges"] if edge["relationship"]=="road_uses_connector"}
    if actual_edges!=expected_edges: raise PackageError("semantic graph road-to-connector edges do not exactly match source connector references")
    try: raw=gzip.decompress(db)
    except OSError as error: raise PackageError(f"Invalid terrain gzip: {error}") from error
    if sha(db)!=terrain.get("data_gzip_sha256") or sha(raw)!=terrain.get("data_sha256") or len(raw)!=terrain.get("data_bytes"):
        raise PackageError("Terrain checksums or byte counts do not match")
    if len(raw)!=terrain.get("width",0)*terrain.get("height",0)*4: raise PackageError("Terrain dimensions mismatch binary data")
    if terrain.get("coordinate_reference",{}).get("horizontal")!="EPSG:6344": raise PackageError("Terrain CRS must be EPSG:6344")
    output_dir.mkdir(parents=True,exist_ok=True)
    for old in output_dir.iterdir():
        if old.is_file() and (any(p.fullmatch(old.name) for p in PATTERNS)
                              or old.name in {"buildings-preview.json", "roads-preview.json",
                                              "terrain-preview.json", "terrain-preview.bin.gz", "world-identities.json", "semantic-graph.json"}):
            old.unlink()
    data_name=f"terrain-preview.{sha(db)[:16]}.bin.gz"
    terrain["data_file"]=data_name
    tb=(json.dumps(terrain,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode()
    assets={
      "buildings":write_asset(output_dir,"buildings-preview","json",bb,buildings.get("schema_version","unknown")),
      "roads":write_asset(output_dir,"roads-preview","json",rb,roads.get("schema_version","unknown")),
      "terrain_header":write_asset(output_dir,"terrain-preview","json",tb,terrain.get("schema_version","unknown")),
      "terrain_data":write_asset(output_dir,"terrain-preview","bin.gz",db,terrain.get("schema_version","unknown")),
      "identities":{**write_asset(output_dir,"world-identities","json.gz",identity_gzip,identities.get("schema_version","unknown")),"compression":"gzip","uncompressed_bytes":len(ib),"uncompressed_sha256":sha(ib)},
      "semantic_graph":{**write_asset(output_dir,"semantic-graph","json.gz",semantic_gzip,semantic_graph.get("schema_version","unknown")),"compression":"gzip","uncompressed_bytes":len(sb),"uncompressed_sha256":sha(sb)},
      "connectors":{**write_asset(output_dir,"connectors-preview","json.gz",connector_gzip,connectors.get("schema_version","unknown")),"compression":"gzip","uncompressed_bytes":len(cb),"uncompressed_sha256":sha(cb)},
    }
    total=sum(x["bytes"] for x in assets.values())
    if total>100*1024*1024: raise PackageError("Combined map assets exceed the 100 MiB repository gate; tile the data before publishing")
    bs,rs=buildings["source"],roads["source"]
    manifest={"type":"STLMapAssetManifest","schema_version":"1.0.0","dataset":"stl-arch-downtown-preview",
      "generated_at":datetime.now(timezone.utc).isoformat(),
      "coordinate_reference":{"horizontal":"EPSG:6344","axis_order":["east","north"],"units":"metres"},
      "preview_frame":{"status":"temporary-display-frame-not-production-world-origin","anchor":buildings.get("preview_frame",{}).get("anchor"),"production_origin_resolved":False},
      "source_snapshots":{
        "buildings":{"provider":bs.get("provider"),"release":bs.get("release"),"schema_version":bs.get("schema_version"),"license":bs.get("license"),"license_url":bs.get("license_url"),"attribution":bs.get("attribution"),"source_geojson_sha256":bs.get("source_geojson_sha256")},
        "roads":{"provider":rs.get("provider"),"release":rs.get("release"),"license":rs.get("license"),"license_url":rs.get("license_url"),"attribution":rs.get("attribution")},
        "terrain":terrain.get("source")},
      "assets":assets,
      "summary":{"building_features":buildings["feature_count"],"building_height_tagged":buildings.get("height_tagged_count",0),
        "building_height_unknown":buildings.get("height_unknown_count",0),"building_height_quarantined":buildings.get("height_quarantined_count",0),
        "road_features":roads["feature_count"],"terrain_width":terrain["width"],"terrain_height":terrain["height"],
        "terrain_valid_pixels":terrain.get("valid_pixel_count"),"terrain_nodata_pixels":terrain.get("no_data_count"),"persistent_identities":len(identities["entries"]),"identity_feature_bindings":len(identities.get("feature_bindings",[])),"semantic_nodes":graph_report["node_count"],"semantic_edges":graph_report["edge_count"],"road_connector_edges":graph_report.get("road_uses_connector_count",0),"connector_position_count":sum(f.get("position_status")=="consistent_source_references" for f in connector_features),"connector_quarantined_count":sum(f.get("position_status")!="consistent_source_references" for f in connector_features),"asset_bytes":total},
      "limitations":["Downtown preview only; not a production citywide map dataset.","The HAER site locator is not a surveyed Arch leg-midpoint origin.",
        "Overture height tags are unvalidated display values; unknown heights remain unextruded.",
        "Road centerlines and cartographic widths are not a validated routable graph or surveyed pavement edges.",
        "Terrain is a 2017 bare-earth DEM resampled for preview, not current surface data."]}
    (output_dir/"map-manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return manifest

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--build-dir",default="artifacts/map-build")
    p.add_argument("--output-dir",default="public/data"); p.add_argument("--overture-release",required=True); a=p.parse_args()
    m=package(Path(a.build_dir),Path(a.output_dir),a.overture_release)
    print(json.dumps(m["summary"],indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
