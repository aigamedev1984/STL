#!/usr/bin/env python3
"""Validate deterministic, renderer-neutral STL tile ownership manifests."""
from __future__ import annotations
import argparse, hashlib, json, math, re
from pathlib import Path, PurePosixPath
from typing import Any

SCHEMA_VERSION = "1.0.0"
GRID_ID = "epsg6344-global-v1"
PROJECT_CRS = "EPSG:6344"
FEATURE_KINDS = {"building", "road", "terrain", "water", "vegetation", "landmark"}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

class TileManifestError(ValueError):
    """Raised when a tile manifest violates deterministic ownership rules."""

def _fail(message: str) -> None:
    raise TileManifestError(message)

def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        _fail(f"{label} must be a finite number")
    return float(value)

def feature_id_set_sha256(feature_ids: list[str]) -> str:
    canonical = "".join(f"{item}\n" for item in sorted(feature_ids))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

def tile_index(easting: float, northing: float, tile_size_m: float) -> tuple[int, int]:
    size = _number(tile_size_m, "grid.tile_size_m")
    if size <= 0: _fail("grid.tile_size_m must be positive")
    return math.floor(easting / size), math.floor(northing / size)

def tile_identifier(grid_id: str, tile_x: int, tile_y: int) -> str:
    return f"{grid_id}/{tile_x}/{tile_y}"

def tile_bounds(tile_x: int, tile_y: int, tile_size_m: float) -> list[float]:
    size = _number(tile_size_m, "grid.tile_size_m")
    min_e, min_n = tile_x * size, tile_y * size
    return [min_e, min_n, min_e + size, min_n + size]

def _safe_payload_path(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip(): _fail(f"{label} must be a non-empty relative POSIX path")
    path = PurePosixPath(value)
    if path.is_absolute() or "\\" in value or any(part in {"", ".", ".."} for part in path.parts):
        _fail(f"{label} must not be absolute or contain traversal segments")
    return value

def validate_manifest(manifest: Any, payload_root: Path | None = None) -> dict[str, int | str]:
    if not isinstance(manifest, dict) or manifest.get("type") != "STLTileManifest": _fail("root.type must be STLTileManifest")
    if manifest.get("schema_version") != SCHEMA_VERSION or manifest.get("world_schema_version") != "1.0.0": _fail("unsupported tile or world schema version")
    if manifest.get("coordinate_reference") != PROJECT_CRS or manifest.get("linear_unit") != "metre": _fail("tile grid must use EPSG:6344 metre coordinates")
    source = manifest.get("source_snapshot")
    if not isinstance(source, dict): _fail("source_snapshot is required")
    for field in ("snapshot_id", "release"):
        if not isinstance(source.get(field), str) or not source[field].strip(): _fail(f"source_snapshot.{field} is required")
    grid = manifest.get("grid")
    if not isinstance(grid, dict) or grid.get("grid_id") != GRID_ID: _fail(f"grid.grid_id must equal {GRID_ID}")
    if grid.get("origin_project_m") != [0, 0] or grid.get("boundary_rule") != "min_inclusive_max_exclusive": _fail("grid must use global [0,0] origin and min-inclusive/max-exclusive bounds")
    size = _number(grid.get("tile_size_m"), "grid.tile_size_m")
    if size <= 0: _fail("grid.tile_size_m must be positive")
    features, tiles = manifest.get("feature_catalog"), manifest.get("tiles")
    if not isinstance(features, list) or not features or not isinstance(tiles, list) or not tiles: _fail("feature_catalog and tiles must be non-empty arrays")
    catalog: dict[str, dict[str, Any]] = {}
    for i, feature in enumerate(features):
        label=f"feature_catalog[{i}]"
        if not isinstance(feature, dict): _fail(f"{label} must be an object")
        fid=feature.get("id")
        if not isinstance(fid,str) or not fid.strip(): _fail(f"{label}.id must be a non-empty stable string")
        if fid in catalog: _fail(f"duplicate feature catalog id: {fid}")
        if feature.get("kind") not in FEATURE_KINDS: _fail(f"{label}.kind is unsupported")
        anchor=feature.get("ownership_anchor_project_m")
        if not isinstance(anchor,list) or len(anchor)!=2: _fail(f"{label}.ownership_anchor_project_m must be [easting, northing]")
        east,north=_number(anchor[0],f"{label}.anchor.easting"),_number(anchor[1],f"{label}.anchor.northing")
        for field in ("anchor_method","anchor_method_version","owner_tile_id"):
            if not isinstance(feature.get(field),str) or not feature[field].strip(): _fail(f"{label}.{field} is required")
        expected=tile_identifier(GRID_ID,*tile_index(east,north,size))
        if feature["owner_tile_id"]!=expected: _fail(f"{label}.owner_tile_id does not match its deterministic ownership anchor")
        catalog[fid]=feature
    ids=list(catalog); digest=feature_id_set_sha256(ids)
    if source.get("feature_count")!=len(ids) or source.get("feature_id_sha256")!=digest: _fail("source snapshot feature count/hash does not match canonical feature ID set")
    tile_by_id={}; observed={}
    for i,tile in enumerate(tiles):
        label=f"tiles[{i}]"
        if not isinstance(tile,dict): _fail(f"{label} must be an object")
        tx,ty=tile.get("tile_x"),tile.get("tile_y")
        if isinstance(tx,bool) or not isinstance(tx,int) or isinstance(ty,bool) or not isinstance(ty,int): _fail(f"{label}.tile_x and tile_y must be integers")
        tid=tile_identifier(GRID_ID,tx,ty)
        if tile.get("tile_id")!=tid: _fail(f"{label}.tile_id is not deterministic for its grid indices")
        if tid in tile_by_id: _fail(f"duplicate tile_id: {tid}")
        bounds=tile.get("bounds_project_m"); expected_bounds=tile_bounds(tx,ty,size)
        if not isinstance(bounds,list) or len(bounds)!=4: _fail(f"{label}.bounds_project_m must be [minE, minN, maxE, maxN]")
        actual=[_number(v,f"{label}.bounds[{j}]") for j,v in enumerate(bounds)]
        if any(abs(a-b)>1e-7 for a,b in zip(actual,expected_bounds)): _fail(f"{label}.bounds_project_m does not match grid indices and tile size")
        _safe_payload_path(tile.get("payload"),f"{label}.payload")
        if not isinstance(tile.get("payload_sha256"),str) or not SHA256_RE.fullmatch(tile["payload_sha256"]): _fail(f"{label}.payload_sha256 must be a lowercase SHA-256 digest")
        owned=tile.get("owned_feature_ids")
        if not isinstance(owned,list) or not owned or any(not isinstance(v,str) or not v.strip() for v in owned): _fail(f"{label}.owned_feature_ids must be a non-empty array of strings")
        if len(owned)!=len(set(owned)): _fail(f"{label}.owned_feature_ids contains duplicates")
        if owned!=sorted(owned): _fail(f"{label}.owned_feature_ids must be sorted")
        for fid in owned:
            if fid not in catalog: _fail(f"{label} claims unknown feature id: {fid}")
            if fid in observed: _fail(f"feature {fid} is owned by more than one tile")
            observed[fid]=tid
            if catalog[fid]["owner_tile_id"]!=tid: _fail(f"feature {fid} is listed outside its canonical owner tile")
        tile_by_id[tid]=tile
        if payload_root is not None:
            root=payload_root.resolve(); file=(root/tile["payload"]).resolve()
            try: file.relative_to(root)
            except ValueError: _fail(f"{label}.payload escapes payload_root")
            if not file.is_file(): _fail(f"{label}.payload file does not exist: {tile['payload']}")
            if hashlib.sha256(file.read_bytes()).hexdigest()!=tile["payload_sha256"]: _fail(f"{label}.payload_sha256 does not match file bytes")
    missing=sorted(set(catalog)-set(observed))
    if missing: _fail(f"features have no tile owner: {', '.join(missing[:5])}")
    if len(observed)!=len(catalog): _fail("tile ownership cardinality does not equal feature catalog cardinality")
    return {"feature_count":len(catalog),"tile_count":len(tile_by_id),"owned_feature_count":len(observed),"feature_id_sha256":digest}

def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("manifest",type=Path)
    parser.add_argument("--payload-root",type=Path,help="optionally verify payload files and SHA-256 checksums")
    args=parser.parse_args(); data=json.loads(args.manifest.read_text(encoding="utf-8"))
    print(json.dumps({"valid":True,**validate_manifest(data,payload_root=args.payload_root)},sort_keys=True)); return 0

if __name__=="__main__": raise SystemExit(main())
