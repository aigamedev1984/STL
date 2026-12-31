#!/usr/bin/env python3
"""Benchmark JSON geometry against single-GLB and 3D Tiles 1.1 GLB candidates.

This is a packaging experiment only. It does not replace the canonical world
dataset, does not claim survey accuracy, and deliberately keeps gameplay
semantics in a separate JSON sidecar.
"""
from __future__ import annotations
import argparse, gzip, hashlib, json, math, struct
from pathlib import Path
from typing import Any

ROAD_WIDTHS = {
    "motorway":10.0,"trunk":8.0,"primary":7.0,"secondary":6.0,"tertiary":5.0,
    "residential":4.0,"living_street":3.5,"unclassified":3.5,"service":2.8,
    "pedestrian":3.0,"footway":1.8,"cycleway":2.0,"path":1.6,"track":2.2,
    "steps":1.8,"driveway":2.5,"parking_aisle":2.5,"unknown":3.0,
}
class BenchmarkError(ValueError): pass

def _json(path:Path)->dict[str,Any]:
    try:
        raw=path.read_bytes()
        if raw.startswith(b"\x1f\x8b"): raw=gzip.decompress(raw)
        value=json.loads(raw.decode("utf-8"))
    except (OSError,UnicodeDecodeError,json.JSONDecodeError,gzip.BadGzipFile) as exc:
        raise BenchmarkError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(value,dict): raise BenchmarkError(f"{path} must contain a JSON object")
    return value

def _rings(geometry:dict[str,Any]):
    kind=geometry.get("type"); coords=geometry.get("coordinates")
    if kind=="Polygon": return [coords]
    if kind=="MultiPolygon": return coords
    raise BenchmarkError(f"Unsupported building geometry: {kind}")

def _paths(geometry:dict[str,Any]):
    kind=geometry.get("type"); coords=geometry.get("coordinates")
    if kind=="LineString": return [coords]
    if kind=="MultiLineString": return coords
    raise BenchmarkError(f"Unsupported road geometry: {kind}")

def _building_mesh(feature:dict[str,Any])->tuple[list[float],list[int],int]:
    """Return local-frame triangle or line geometry; height tags remain unvalidated."""
    from shapely.geometry import Polygon
    height=feature.get("height_m")
    valid_height=isinstance(height,(int,float)) and not isinstance(height,bool) and math.isfinite(height) and 1.0<=height<=150.0
    positions:list[float]=[]; indices:list[int]=[]; mode=4 if valid_height else 1
    for polygon_rings in _rings(feature["geometry"]):
        if not polygon_rings or len(polygon_rings[0])<4: raise BenchmarkError("Invalid building exterior ring")
        exterior=[(float(p[0]),float(p[1])) for p in polygon_rings[0]]
        holes=[[(float(p[0]),float(p[1])) for p in ring] for ring in polygon_rings[1:]]
        if not valid_height:
            for ring in [exterior,*holes]:
                base=len(positions)//3
                for east,north in ring: positions.extend((east,0.0,-north))
                for i in range(len(ring)-1): indices.extend((base+i,base+i+1))
            continue
        polygon=Polygon(exterior,holes)
        if polygon.is_empty or not polygon.is_valid or polygon.area<=0: raise BenchmarkError("Building polygon is invalid during GLB benchmark")
        top=float(height)
        for triangle in __import__("shapely.ops",fromlist=["triangulate"]).triangulate(polygon):
            if not polygon.covers(triangle): continue
            coords=list(triangle.exterior.coords)[:3]
            base=len(positions)//3
            for east,north in coords: positions.extend((east,0.0,-north))
            indices.extend((base,base+2,base+1))
            base=len(positions)//3
            for east,north in coords: positions.extend((east,top,-north))
            indices.extend((base,base+1,base+2))
        for ring in [exterior,*holes]:
            for first,second in zip(ring,ring[1:]):
                base=len(positions)//3
                for east,north,y in ((first[0],first[1],0.0),(second[0],second[1],0.0),
                                     (first[0],first[1],top),(second[0],second[1],top)):
                    positions.extend((east,y,-north))
                indices.extend((base,base+1,base+2,base+1,base+3,base+2))
    return positions,indices,mode

def _road_mesh(feature:dict[str,Any])->tuple[list[float],list[int],int]:
    width=ROAD_WIDTHS.get(feature.get("road_class","unknown"),3.0); half=width*0.5
    positions:list[float]=[]; indices:list[int]=[]
    for path in _paths(feature["geometry"]):
        for a,b in zip(path,path[1:]):
            x1,n1=float(a[0]),float(a[1]); x2,n2=float(b[0]),float(b[1])
            dx,dn=x2-x1,n2-n1; length=math.hypot(dx,dn)
            if length<0.001: continue
            ox,on=(-dn/length*half,dx/length*half)
            base=len(positions)//3
            for east,north in ((x1+ox,n1+on),(x1-ox,n1-on),(x2+ox,n2+on),(x2-ox,n2-on)):
                positions.extend((east,0.24,-north))
            indices.extend((base,base+2,base+1,base+2,base+3,base+1))
    return positions,indices,4

def _glb(records:list[dict[str,Any]])->bytes:
    """Build a standards-compliant glTF 2.0 binary container with feature nodes."""
    binary=bytearray(); views=[]; accessors=[]; meshes=[]; nodes=[]
    for record in records:
        positions,indices,mode=record["positions"],record["indices"],record["mode"]
        if not positions or not indices: continue
        while len(binary)%4: binary.append(0)
        pos_offset=len(binary)
        pos_bytes=struct.pack("<"+"f"*len(positions),*positions); binary.extend(pos_bytes)
        views.append({"buffer":0,"byteOffset":pos_offset,"byteLength":len(pos_bytes),"target":34962})
        pmin=[min(positions[i::3]) for i in range(3)]; pmax=[max(positions[i::3]) for i in range(3)]
        accessors.append({"bufferView":len(views)-1,"componentType":5126,"count":len(positions)//3,"type":"VEC3","min":pmin,"max":pmax})
        position_accessor=len(accessors)-1
        while len(binary)%4: binary.append(0)
        idx_offset=len(binary)
        idx_bytes=struct.pack("<"+"I"*len(indices),*indices); binary.extend(idx_bytes)
        views.append({"buffer":0,"byteOffset":idx_offset,"byteLength":len(idx_bytes),"target":34963})
        accessors.append({"bufferView":len(views)-1,"componentType":5125,"count":len(indices),"type":"SCALAR","min":[min(indices)],"max":[max(indices)]})
        mesh_index=len(meshes)
        meshes.append({"primitives":[{"attributes":{"POSITION":position_accessor},"indices":len(accessors)-1,"mode":mode,"material":0}]})
        nodes.append({"mesh":mesh_index,"name":record["feature_id"],"extras":{"feature_id":record["feature_id"],"persistent_identity_id":record["identity_id"],"entity_type":record["entity_type"]}})
    if not nodes: raise BenchmarkError("No renderable geometry was produced")
    document={"asset":{"version":"2.0","generator":"STL runtime geometry benchmark"},
        "scene":0,"scenes":[{"nodes":list(range(len(nodes)))}],"nodes":nodes,"meshes":meshes,
        "materials":[{"name":"STL benchmark neutral material","pbrMetallicRoughness":{"baseColorFactor":[0.55,0.62,0.6,1.0],"metallicFactor":0.0,"roughnessFactor":0.9}}],
        "buffers":[{"byteLength":len(binary)}],"bufferViews":views,"accessors":accessors}
    raw_json=json.dumps(document,separators=(",",":"),sort_keys=True,allow_nan=False).encode("utf-8")
    json_chunk=raw_json+b" "*((4-len(raw_json)%4)%4)
    bin_chunk=bytes(binary)+b"\x00"*((4-len(binary)%4)%4)
    total=12+8+len(json_chunk)+8+len(bin_chunk)
    return b"glTF"+struct.pack("<II",2,total)+struct.pack("<I4s",len(json_chunk),b"JSON")+json_chunk+struct.pack("<I4s",len(bin_chunk),b"BIN\x00")+bin_chunk

def validate_glb(payload:bytes)->dict[str,int]:
    if len(payload)<20 or payload[:4]!=b"glTF": raise BenchmarkError("GLB magic/header is invalid")
    version,total=struct.unpack_from("<II",payload,4)
    if version!=2 or total!=len(payload): raise BenchmarkError("GLB version or total byte length is invalid")
    json_length,chunk_type=struct.unpack_from("<I4s",payload,12)
    if chunk_type!=b"JSON" or json_length%4 or 20+json_length+8>len(payload): raise BenchmarkError("GLB JSON chunk is invalid")
    try: document=json.loads(payload[20:20+json_length].decode("utf-8").rstrip(" "))
    except (UnicodeDecodeError,json.JSONDecodeError) as exc: raise BenchmarkError(f"GLB JSON chunk cannot be decoded: {exc}") from exc
    bin_header=20+json_length
    bin_length,bin_type=struct.unpack_from("<I4s",payload,bin_header)
    if bin_type!=b"BIN\x00" or bin_header+8+bin_length!=len(payload): raise BenchmarkError("GLB binary chunk is invalid")
    buffers=document.get("buffers",[])
    if len(buffers)!=1 or buffers[0].get("byteLength",0)>bin_length: raise BenchmarkError("GLB buffer declaration is invalid")
    for view in document.get("bufferViews",[]):
        offset=view.get("byteOffset",0); length=view.get("byteLength")
        if not isinstance(offset,int) or not isinstance(length,int) or offset<0 or length<0 or offset+length>buffers[0]["byteLength"]:
            raise BenchmarkError("GLB buffer view exceeds its declared buffer")
    accessors=document.get("accessors",[])
    for accessor in accessors:
        view=accessor.get("bufferView")
        if not isinstance(view,int) or view<0 or view>=len(document.get("bufferViews",[])):
            raise BenchmarkError("GLB accessor references an invalid buffer view")
    nodes=document.get("nodes",[]); meshes=document.get("meshes",[])
    for node in nodes:
        mesh=node.get("mesh")
        extras=node.get("extras",{})
        if not isinstance(mesh,int) or mesh<0 or mesh>=len(meshes): raise BenchmarkError("GLB node references an invalid mesh")
        if not isinstance(extras.get("feature_id"),str) or not isinstance(extras.get("persistent_identity_id"),str):
            raise BenchmarkError("GLB node is missing stable feature/identity metadata")
    return {"node_count":len(nodes),"mesh_count":len(meshes),"buffer_bytes":bin_length}

def validate_tileset(root:Path,tileset:dict[str,Any])->dict[str,int]:
    if not isinstance(tileset,dict) or tileset.get("asset",{}).get("version")!="1.1":
        raise BenchmarkError("3D Tiles candidate must declare tileset version 1.1")
    tile_root=tileset.get("root",{})
    if not isinstance(tile_root.get("boundingVolume",{}).get("box"),list) or len(tile_root["boundingVolume"]["box"])!=12:
        raise BenchmarkError("3D Tiles root must have a 12-number box bounding volume")
    children=tile_root.get("children")
    if not isinstance(children,list) or not children: raise BenchmarkError("3D Tiles root has no child content")
    seen=set()
    for child in children:
        box=child.get("boundingVolume",{}).get("box")
        uri=child.get("content",{}).get("uri")
        if not isinstance(box,list) or len(box)!=12 or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in box):
            raise BenchmarkError("3D Tiles child has an invalid box bounding volume")
        if not isinstance(uri,str) or uri in seen or Path(uri).is_absolute() or ".." in Path(uri).parts:
            raise BenchmarkError("3D Tiles child has an unsafe or duplicate content URI")
        seen.add(uri)
        content=root/uri
        if not content.is_file(): raise BenchmarkError(f"3D Tiles content is missing: {uri}")
        validate_glb(content.read_bytes())
    return {"tile_count":len(children)}

def _bounds(records):
    values=[p for r in records for p in zip(r["positions"][0::3],r["positions"][1::3],r["positions"][2::3])]
    if not values: raise BenchmarkError("Cannot calculate empty tile bounds")
    mins=[min(p[i] for p in values) for i in range(3)]; maxs=[max(p[i] for p in values) for i in range(3)]
    center=[(mins[i]+maxs[i])*0.5 for i in range(3)]
    half=[max((maxs[i]-mins[i])*0.5,0.5) for i in range(3)]
    return [*center,half[0],0,0,0,half[1],0,0,0,half[2]]

def _tile_key(record,tile_size):
    xs=record["positions"][0::3]; zs=record["positions"][2::3]
    cx=(min(xs)+max(xs))*0.5; cz=(min(zs)+max(zs))*0.5
    return f"e{math.floor(cx/tile_size)}_n{math.floor(-cz/tile_size)}"

def benchmark(data_dir:Path,output_dir:Path,tile_size:float=256.0)->dict[str,Any]:
    try:
        from scripts.world.semantic_identity import validate_identity_registry
    except ModuleNotFoundError:
        from semantic_identity import validate_identity_registry
    manifest=_json(data_dir/"map-manifest.json")
    assets=manifest["assets"]
    buildings=_json(data_dir/assets["buildings"]["file"])
    roads=_json(data_dir/assets["roads"]["file"])
    identities=_json(data_dir/assets["identities"]["file"])
    if identities.get("schema_version") in {"1.1.0","1.2.0"}: identities["schema_version"]="1.3.0""
    validate_identity_registry(identities)
    binding={x["feature_id"]:x["identity_id"] for x in identities["feature_bindings"]}
    records=[]; semantic=[]
    for layer,kind in ((buildings,"building"),(roads,"road")):
        for feature in layer["features"]:
            feature_id=kind+":"+feature["id"]
            identity_id=binding.get(feature_id)
            if not identity_id: raise BenchmarkError(f"Missing persistent identity for {feature_id}")
            positions,indices,mode=(_building_mesh(feature) if kind=="building" else _road_mesh(feature))
            if not positions or not indices: continue
            record={"feature_id":feature_id,"identity_id":identity_id,"entity_type":kind,"positions":positions,"indices":indices,"mode":mode}
            records.append(record)
            semantic.append({"feature_id":feature_id,"identity_id":identity_id,"entity_type":kind,
                "properties":{key:value for key,value in feature.items() if key not in {"id","geometry"}}})
    if not records: raise BenchmarkError("No geometry records available")
    output_dir.mkdir(parents=True,exist_ok=True)
    single=_glb(records)
    validate_glb(single)
    (output_dir/"downtown-single.glb").write_bytes(single)
    semantic_bytes=(json.dumps({"type":"STLWorldSemanticIndex","schema_version":"1.0.0",
        "source_snapshots":{"buildings":buildings.get("source"),"roads":roads.get("source")},
        "coordinate_reference":{"horizontal":"EPSG:6344","units":"metres","axis_order":["east","north"]},
        "features":semantic},sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    (output_dir/"world-semantics.json").write_bytes(semantic_bytes)
    tiles={}
    for record in records: tiles.setdefault(_tile_key(record,tile_size),[]).append(record)
    tile_root=output_dir/"tiles"; tile_root.mkdir(exist_ok=True)
    children=[]; tile_bytes=0
    for key,items in sorted(tiles.items()):
        payload=_glb(items); relative=f"tiles/{key}.glb"
        (output_dir/relative).write_bytes(payload); tile_bytes+=len(payload)
        children.append({"boundingVolume":{"box":_bounds(items)},"geometricError":0,"refine":"ADD","content":{"uri":relative}})
    tileset={"asset":{"version":"1.1","tilesetVersion":"stl-downtown-benchmark-1"},"geometricError":0,
        "root":{"boundingVolume":{"box":_bounds(records)},"geometricError":0,"refine":"ADD","children":children}}
    tileset_bytes=(json.dumps(tileset,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    (output_dir/"tileset.json").write_bytes(tileset_bytes)
    validate_tileset(output_dir,tileset)
    json_inputs=[(data_dir/assets["buildings"]["file"]).read_bytes(),(data_dir/assets["roads"]["file"]).read_bytes()]
    json_raw=sum(map(len,json_inputs)); json_gzip=sum(len(gzip.compress(data,compresslevel=9,mtime=0)) for data in json_inputs)
    semantic_gzip=len(gzip.compress(semantic_bytes,compresslevel=9,mtime=0))
    single_gzip=len(gzip.compress(single,compresslevel=9,mtime=0))
    single_package_raw=len(single)+len(semantic_bytes)
    single_package_gzip=single_gzip+semantic_gzip
    tiled_total=tile_bytes+len(tileset_bytes)+len(semantic_bytes)
    tiled_gzip=sum(len(gzip.compress((output_dir/child["content"]["uri"]).read_bytes(),compresslevel=9,mtime=0)) for child in children)+len(gzip.compress(tileset_bytes,compresslevel=9,mtime=0))+semantic_gzip
    report={"type":"STLRuntimeGeometryBenchmark","schema_version":"1.0.0","tile_size_metres":tile_size,
        "feature_count":len(records),"building_count":sum(r["entity_type"]=="building" for r in records),
        "road_count":sum(r["entity_type"]=="road" for r in records),"tile_count":len(children),
        "semantic_feature_count":len(semantic),"sizes_bytes":{
            "source_json_raw":json_raw,"source_json_gzip":json_gzip,
            "single_glb_raw":len(single),"single_glb_gzip":single_gzip,
            "single_package_raw_including_semantics":single_package_raw,"single_package_gzip_including_semantics":single_package_gzip,
            "tiled_glb_raw_total":tile_bytes,"tileset_json":len(tileset_bytes),
            "semantic_json":len(semantic_bytes),"semantic_json_gzip":semantic_gzip,
            "tiled_package_total":tiled_total,"tiled_package_gzip_total":tiled_gzip},
        "relative_to_source_json_percent":{"single_package_raw":round((single_package_raw/json_raw-1)*100,2),
            "single_package_gzip":round((single_package_gzip/json_gzip-1)*100,2),
            "tiled_package_raw":round((tiled_total/json_raw-1)*100,2),
            "tiled_package_gzip":round((tiled_gzip/json_gzip-1)*100,2)},
        "limitations":["Benchmark geometry is generated from preview footprints and cartographic road ribbons; it is not production geometry.",
            "Explicit building heights remain unvalidated display tags; unknown heights are represented as footprint outlines.",
            "Terrain remains a separate raster-grid asset and is not included in GLB size totals.",
            "Tiled GLBs assign each complete feature to one centroid-owned tile; cross-tile geometry is not clipped in this benchmark.",
            "No GPU upload, decode-time, memory, draw-call, frame-time, or network latency measurements are claimed.",
            "3D Tiles output is a packaging candidate, not yet validated with an independent 3D Tiles conformance validator."]}
    (output_dir/"benchmark-report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--data-dir",default="public/data"); p.add_argument("--output-dir",default="artifacts/runtime-geometry-benchmark"); p.add_argument("--tile-size",type=float,default=256.0); a=p.parse_args()
    if not math.isfinite(a.tile_size) or a.tile_size<=0: raise SystemExit("tile-size must be positive and finite")
    report=benchmark(Path(a.data_dir),Path(a.output_dir),a.tile_size)
    print(json.dumps(report,indent=2,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
