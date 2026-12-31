#!/usr/bin/env python3
"""Validate the complete, checksummed local STL map asset package."""
from __future__ import annotations
import argparse,gzip,hashlib,io,json,math,struct,zlib
from pathlib import Path
try:
    from scripts.world.semantic_identity import validate_identity_registry
    from scripts.world.semantic_graph import validate_semantic_graph
except ModuleNotFoundError:
    from semantic_identity import validate_identity_registry
    from semantic_graph import validate_semantic_graph
class ValidationError(ValueError): pass

MAX_ASSET_COMPRESSED_BYTES = 256 * 1024 * 1024
MAX_TOTAL_COMPRESSED_BYTES = 512 * 1024 * 1024
MAX_ASSET_DECOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_TOTAL_DECOMPRESSED_BYTES = 256 * 1024 * 1024


def bounded_gzip_decompress(data, maximum_bytes, label):
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
            raw = stream.read(maximum_bytes + 1)
    except (OSError, EOFError, zlib.error) as error:
        raise ValidationError(f"{label} gzip invalid: {error}") from error
    if len(raw) > maximum_bytes:
        raise ValidationError(f"{label} exceeds the decompression limit")
    return raw


def sha(data): return hashlib.sha256(data).hexdigest()
def validate_terrain_header(t, expected_data_file):
    if t.get("type") != "STLPreviewTerrainGrid" or t.get("schema_version") not in {"0.1.0", "0.2.0"} or t.get("data_file") != expected_data_file:
        raise ValidationError("Terrain header/data asset mismatch")
    if t.get("schema_version") == "0.1.0":
        return {"schema_version": "0.1.0", "grid_registration": "legacy_unstated", "row_order": "legacy_unstated"}
    if t.get("grid_registration") != "pixel_center" or t.get("origin_reference") != "centre_of_sample_at_row_0_column_0":
        raise ValidationError("Terrain sample origin must be the centre of row 0, column 0")
    if t.get("row_order") != "north_to_south" or t.get("column_order") != "west_to_east" or t.get("array_order") != "C_row_major":
        raise ValidationError("Terrain row/column orientation or array order is unsupported")
    column_step, row_step = t.get("column_step_east_m"), t.get("row_step_north_m")
    spacing_east, spacing_north = t.get("spacing_east"), t.get("spacing_north")
    for value in (column_step, spacing_east, spacing_north):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValidationError("Terrain eastward column step and spacing magnitudes must be finite and positive")
    if isinstance(row_step, bool) or not isinstance(row_step, (int, float)) or not math.isfinite(row_step) or row_step >= 0:
        raise ValidationError("Terrain northing row step must be finite and negative")
    if not math.isclose(float(spacing_east), float(column_step), rel_tol=0, abs_tol=1e-9) or not math.isclose(float(spacing_north), abs(float(row_step)), rel_tol=0, abs_tol=1e-9):
        raise ValidationError("Terrain spacing magnitudes do not match signed sample steps")
    for key in ("origin_east", "origin_north", "origin_east_absolute", "origin_north_absolute"):
        value = t.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValidationError(f"Terrain {key} must be finite")
    encoding = t.get("data_encoding")
    if not isinstance(encoding, str) or "little-endian float32 C-order row-major" not in encoding:
        raise ValidationError("Terrain sample encoding must declare little-endian Float32 C-order row-major")
    if t.get("vertical_base") != "relative_to_game_coordinate_datum_elevation":
        raise ValidationError("Terrain elevation normalization must reference the adopted game datum")
    frame = t.get("preview_frame", {})
    if frame.get("status") != "adopted_game_coordinate_datum" or frame.get("anchor_precision_class") != "site_level_locator" or frame.get("survey_control") is not False:
        raise ValidationError("Terrain preview frame must use the adopted site-level game datum, not survey control")
    if not isinstance(frame.get("anchor_source"), str) or not frame["anchor_source"].strip():
        raise ValidationError("Terrain preview frame must identify its game-datum source")
    anchor_e, anchor_n = frame.get("anchor_easting"), frame.get("anchor_northing")
    if anchor_e is None or anchor_n is None:
        raise ValidationError("Terrain preview frame must provide both anchor easting and northing")
    if anchor_e is not None:
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in (anchor_e, anchor_n)):
            raise ValidationError("Terrain preview anchor coordinates must be finite")
        if not math.isclose(t["origin_east"], t["origin_east_absolute"] - anchor_e, rel_tol=0, abs_tol=1e-6):
            raise ValidationError("Terrain local east origin does not match its absolute pixel-centre origin")
        if not math.isclose(t["origin_north"], t["origin_north_absolute"] - anchor_n, rel_tol=0, abs_tol=1e-6):
            raise ValidationError("Terrain local north origin does not match its absolute pixel-centre origin")
    return {"schema_version": "0.2.0", "grid_registration": t["grid_registration"], "row_order": t["row_order"]}


def validate(root):
    try: m=json.loads((root/"map-manifest.json").read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as e: raise ValidationError(f"Cannot read manifest: {e}") from e
    if m.get("type")!="STLMapAssetManifest" or m.get("schema_version")!="1.0.0": raise ValidationError("Unsupported manifest schema")
    if m.get("coordinate_reference",{}).get("horizontal")!="EPSG:6344": raise ValidationError("Wrong project CRS")
    if m.get("preview_frame",{}).get("production_origin_resolved") is not False: raise ValidationError("Preview cannot claim production origin resolution")
    assets=m.get("assets",{}); required={"buildings","roads","terrain_header","terrain_data","identities"}
    if set(assets) not in (required,required|{"semantic_graph"},required|{"semantic_graph","connectors"}): raise ValidationError("Manifest must contain building, road, terrain, identity assets, and optional current semantic/connector assets")
    has_semantic_graph="semantic_graph" in assets; has_connectors="connectors" in assets
    payload={}
    total_compressed_bytes=0
    for key,item in assets.items():
        name=item.get("file")
        if not isinstance(name,str) or Path(name).name!=name: raise ValidationError(f"Unsafe {key} filename")
        asset_path=root/name
        try:
            if asset_path.is_symlink() or not asset_path.is_file(): raise ValidationError(f"Unsafe or missing {key} asset")
            asset_size=asset_path.stat().st_size
            if asset_size>MAX_ASSET_COMPRESSED_BYTES: raise ValidationError(f"{key} exceeds compressed asset limit")
            total_compressed_bytes+=asset_size
            if total_compressed_bytes>MAX_TOTAL_COMPRESSED_BYTES: raise ValidationError("Map package exceeds total compressed asset limit")
            data=asset_path.read_bytes()
        except OSError as e: raise ValidationError(f"Missing {key} asset: {e}") from e
        if len(data)!=item.get("bytes") or sha(data)!=item.get("sha256"): raise ValidationError(f"{key} checksum/size mismatch")
        payload[key]=data
    decompressed_total=0
    def decode_payload(key):
        nonlocal decompressed_total
        data=payload.get(key)
        if data is None: return None
        if assets[key].get("compression")=="gzip":
            raw=bounded_gzip_decompress(data,MAX_ASSET_DECOMPRESSED_BYTES,key)
        else:
            raw=data
            if len(raw)>MAX_ASSET_DECOMPRESSED_BYTES: raise ValidationError(f"{key} exceeds uncompressed asset limit")
        decompressed_total+=len(raw)
        if decompressed_total>MAX_TOTAL_DECOMPRESSED_BYTES: raise ValidationError("Map package exceeds total decompression limit")
        return raw
    try:
        b=json.loads(payload["buildings"])
        r=json.loads(payload["roads"])
        t=json.loads(payload["terrain_header"])
        identities_bytes=decode_payload("identities")
        identities=json.loads(identities_bytes)
        semantic_bytes=decode_payload("semantic_graph") if has_semantic_graph else None
        semantic_graph=json.loads(semantic_bytes) if semantic_bytes is not None else None
        connector_bytes=decode_payload("connectors") if has_connectors else None
        connectors=json.loads(connector_bytes) if connector_bytes is not None else None
    except (json.JSONDecodeError,UnicodeDecodeError) as e:
        raise ValidationError(f"Invalid layer JSON or compressed asset: {e}") from e
    for layer,kind in ((b,"STLPreviewBuildingLayer"),(r,"STLPreviewRoadLayer")):
        if layer.get("type")!=kind or not layer.get("features") or layer.get("feature_count")!=len(layer["features"]):
            raise ValidationError(f"Invalid or empty {kind}")
    release=m.get("source_snapshots",{}).get("buildings",{}).get("release")
    if not release or m.get("source_snapshots",{}).get("roads",{}).get("release")!=release: raise ValidationError("Building/road source releases differ")
    if b.get("source",{}).get("license")!="ODbL-1.0" or r.get("source",{}).get("license")!="ODbL-1.0": raise ValidationError("Overture license metadata missing")
    terrain_coordinate_report = validate_terrain_header(t, assets["terrain_data"]["file"])
    identity_report={"entry_count":0}
    actual_bindings=set()
    if identities is not None:
        if identities.get("schema_version") not in {"1.1.0","1.2.0","1.3.0"} or identities.get("release_id")!=release: raise ValidationError("Identity registry schema or source release mismatch")
        legacy_identity_schema=identities.get("schema_version")=="1.1.0"
        try: identity_report=validate_identity_registry(identities)
        except ValueError as e: raise ValidationError(f"Invalid persistent identity registry: {e}") from e
        connector_ids={c["connector_id"] for feature in r["features"] for c in (feature.get("connectors") or [])} if not legacy_identity_schema else set()
        expected_bindings={("building:"+f["id"]) for f in b["features"]} | {("road:"+f["id"]) for f in r["features"]} | {("connector:"+cid) for cid in connector_ids}
        actual_bindings={item.get("feature_id") for item in identities.get("feature_bindings",[])}
        if actual_bindings!=expected_bindings: raise ValidationError("Identity bindings do not exactly cover current building, road, and connector features")
        if len(identities_bytes)!=assets["identities"].get("uncompressed_bytes") or sha(identities_bytes)!=assets["identities"].get("uncompressed_sha256"): raise ValidationError("Identity registry decompressed size/checksum mismatch")
        graph_report={"node_count":0,"edge_count":0,"road_uses_connector_count":0}
        if has_semantic_graph:
            try: graph_report=validate_semantic_graph(semantic_graph,identities)
            except ValueError as e: raise ValidationError(f"Invalid semantic graph: {e}") from e
            if semantic_graph.get("schema_version")!="1.1.0" or semantic_graph.get("release_id")!=release: raise ValidationError("Semantic graph schema or source release mismatch")
            if len(semantic_bytes)!=assets["semantic_graph"].get("uncompressed_bytes") or sha(semantic_bytes)!=assets["semantic_graph"].get("uncompressed_sha256"): raise ValidationError("Semantic graph decompressed size/checksum mismatch")
            identity_by_feature={item["feature_id"]:item["identity_id"] for item in identities["feature_bindings"]}
            expected_edges={(identity_by_feature["road:"+feature["id"]],identity_by_feature["connector:"+c["connector_id"]]) for feature in r["features"] for c in (feature.get("connectors") or [])}
            actual_edges={(edge["from_identity_id"],edge["to_identity_id"]) for edge in semantic_graph["edges"] if edge["relationship"]=="road_uses_connector"}
            if actual_edges!=expected_edges: raise ValidationError("Semantic road-to-connector edges do not match source connector references")
        if has_connectors:
            connector_ids_expected={c["connector_id"] for feature in r["features"] for c in (feature.get("connectors") or [])}
            connector_ids_actual={feature.get("id") for feature in connectors.get("features",[])}
            if connectors.get("type")!="STLPreviewConnectorLayer" or connectors.get("schema_version")!="0.1.0" or connectors.get("source",{}).get("release")!=release or connectors.get("feature_count")!=len(connectors.get("features",[])) or connector_ids_actual!=connector_ids_expected: raise ValidationError("Connector preview does not exactly cover source connector IDs")
            if len(connector_ids_actual)!=len(connectors.get("features",[])): raise ValidationError("Connector preview contains duplicate IDs")
            if len(connector_bytes)!=assets["connectors"].get("uncompressed_bytes") or sha(connector_bytes)!=assets["connectors"].get("uncompressed_sha256"): raise ValidationError("Connector preview decompressed size/checksum mismatch")
            connector_identity_ids={entry["identity_id"] for entry in identities["entries"] if entry["entity_type"]=="connector"}
            for feature in connectors["features"]:
                if feature.get("identity_id") not in connector_identity_ids: raise ValidationError("Connector preview references an unknown persistent identity")
                spread=feature.get("max_reference_spread_m"); refs=feature.get("reference_count")
                if isinstance(spread,bool) or not isinstance(spread,(int,float)) or not math.isfinite(spread) or spread<0 or isinstance(refs,bool) or not isinstance(refs,int) or refs<1 or len(feature.get("observations",[]))!=refs: raise ValidationError("Connector reference diagnostics are invalid")
                point=feature.get("geometry")
                if feature.get("position_status")=="consistent_source_references":
                    coords=point.get("coordinates") if isinstance(point,dict) else None
                    if not isinstance(coords,list) or len(coords)!=2 or any(isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) for value in coords): raise ValidationError("Consistent connector requires finite 2D coordinates")
                elif feature.get("position_status")=="quarantined_reference_spread":
                    if point is not None or spread<=connectors.get("spread_tolerance_m",0.05): raise ValidationError("Quarantined connector must exceed tolerance and cannot expose geometry")
                else: raise ValidationError("Unsupported connector position status")
        if assets["identities"].get("compression")=="gzip" and (len(identities_bytes)!=assets["identities"].get("uncompressed_bytes") or sha(identities_bytes)!=assets["identities"].get("uncompressed_sha256")): raise ValidationError("Identity registry decompressed size/checksum mismatch")
        elif (root/"world-identities.json").is_file() and (root/"world-identities.json").read_bytes()!=payload["identities"]: raise ValidationError("Legacy stable identity registry does not match packaged registry")
    compressed=payload["terrain_data"]
    if len(compressed)>MAX_ASSET_COMPRESSED_BYTES: raise ValidationError("Terrain compressed asset exceeds size limit")
    if sha(compressed)!=t.get("data_gzip_sha256"): raise ValidationError("Terrain compressed checksum mismatch")
    if t.get("schema_version")=="0.2.0" and len(compressed)!=t.get("data_gzip_bytes"): raise ValidationError("Terrain compressed byte count mismatch")
    w,h=t.get("width"),t.get("height")
    minimum_dimension = 16 if t.get("schema_version") == "0.2.0" else 1
    if isinstance(w,bool) or isinstance(h,bool) or not isinstance(w,int) or not isinstance(h,int) or not minimum_dimension<=w<=2048 or not minimum_dimension<=h<=2048: raise ValidationError("Terrain dimensions mismatch")
    expected_raw_bytes=w*h*4
    if t.get("data_bytes")!=expected_raw_bytes: raise ValidationError("Terrain declared byte count does not match dimensions")
    raw=bounded_gzip_decompress(compressed,expected_raw_bytes,"Terrain")
    if len(raw)!=expected_raw_bytes or sha(raw)!=t.get("data_sha256"): raise ValidationError("Terrain raw checksum/size mismatch")
    decompressed_total+=len(raw)
    if decompressed_total>MAX_TOTAL_DECOMPRESSED_BYTES: raise ValidationError("Map package exceeds total decompression limit")
    nodata=valid=0
    for (v,) in struct.iter_unpack("<f",raw):
        if math.isnan(v): nodata+=1
        elif math.isfinite(v): valid+=1
        else: raise ValidationError("Terrain contains infinity")
    if nodata!=t.get("no_data_count") or valid!=t.get("valid_pixel_count") or valid==0: raise ValidationError("Terrain valid/NoData counts mismatch")
    if t.get("coordinate_reference",{}).get("horizontal")!="EPSG:6344": raise ValidationError("Terrain CRS mismatch")
    return {"building_features":len(b["features"]),"road_features":len(r["features"]),"terrain_width":w,"terrain_height":h,
      "terrain_valid_pixels":valid,"terrain_nodata_pixels":nodata,"terrain_coordinate_schema":terrain_coordinate_report["schema_version"],"terrain_grid_registration":terrain_coordinate_report["grid_registration"],"terrain_row_order":terrain_coordinate_report["row_order"],"asset_bytes":sum(x["bytes"] for x in assets.values()),"persistent_identities":identity_report["entry_count"],"identity_feature_bindings":len(actual_bindings),"semantic_nodes":graph_report["node_count"],"semantic_edges":graph_report["edge_count"],"road_connector_edges":graph_report.get("road_uses_connector_count",0),"connector_position_count":sum(feature.get("position_status")=="consistent_source_references" for feature in connectors.get("features",[])) if has_connectors else 0,"connector_quarantined_count":sum(feature.get("position_status")!="consistent_source_references" for feature in connectors.get("features",[])) if has_connectors else 0,"source_release":release}
def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--root",default="public/data"); a=p.parse_args()
    print(json.dumps(validate(Path(a.root)),indent=2)); return 0
if __name__=="__main__":
    try: raise SystemExit(main())
    except ValidationError as e: raise SystemExit(f"Map asset validation failed: {e}")
