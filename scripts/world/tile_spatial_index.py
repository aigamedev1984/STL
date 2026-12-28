"""Deterministic runtime-neutral spatial index for baked owner tiles."""
from __future__ import annotations

import math
from typing import Any


class TileSpatialIndexError(ValueError):
    """Raised when a tile manifest cannot produce a trustworthy spatial index."""


def build_tile_spatial_index(manifest: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(manifest, dict) or manifest.get("type") != "STLTileManifest":
        raise TileSpatialIndexError("input must be an STLTileManifest")
    grid = manifest.get("grid")
    tiles = manifest.get("tiles")
    if not isinstance(grid, dict) or not isinstance(tiles, list) or not tiles:
        raise TileSpatialIndexError("manifest grid and non-empty tiles are required")
    grid_id = grid.get("grid_id")
    size = grid.get("tile_size_m")
    if not isinstance(grid_id, str) or not grid_id or isinstance(size, bool) or not isinstance(size, (int, float)) or not math.isfinite(size) or size <= 0:
        raise TileSpatialIndexError("grid_id and positive finite tile_size_m are required")
    records: dict[tuple[int, int], dict[str, Any]] = {}
    for item in tiles:
        if not isinstance(item, dict):
            raise TileSpatialIndexError("tile records must be objects")
        tx, ty, tile_id = item.get("tile_x"), item.get("tile_y"), item.get("tile_id")
        if isinstance(tx, bool) or not isinstance(tx, int) or isinstance(ty, bool) or not isinstance(ty, int):
            raise TileSpatialIndexError("tile_x and tile_y must be integers")
        if tile_id != f"{grid_id}/{tx}/{ty}":
            raise TileSpatialIndexError(f"tile_id does not match grid coordinates: {tile_id}")
        key = (tx, ty)
        if key in records:
            raise TileSpatialIndexError(f"duplicate tile coordinate: {key}")
        bounds = item.get("bounds_project_m")
        if not isinstance(bounds, list) or len(bounds) != 4 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in bounds):
            raise TileSpatialIndexError(f"{tile_id} has invalid bounds")
        expected = [tx * size, ty * size, (tx + 1) * size, (ty + 1) * size]
        if any(abs(float(a) - float(b)) > 1e-8 for a, b in zip(bounds, expected)):
            raise TileSpatialIndexError(f"{tile_id} bounds do not match grid coordinates")
        records[key] = {"tile_id": tile_id, "tile_x": tx, "tile_y": ty, "bounds_project_m": [float(v) for v in bounds]}
    offsets = ((-1,-1),(-1,0),(-1,1),(0,-1),(0,1),(1,-1),(1,0),(1,1))
    output = []
    for key in sorted(records):
        record = records[key]
        neighbors = [records[(key[0]+dx,key[1]+dy)]["tile_id"] for dx,dy in offsets if (key[0]+dx,key[1]+dy) in records]
        output.append({**record, "neighbors": sorted(neighbors)})
    return {
        "type": "STLTileSpatialIndex",
        "schema_version": "1.0.0",
        "grid_id": grid_id,
        "tile_size_m": float(size),
        "boundary_rule": "min_inclusive_max_exclusive",
        "tiles": output,
    }


def query_tiles(index: dict[str, Any], bounds: list[float]) -> list[str]:
    """Return sorted tile IDs whose half-open grid cells intersect an AABB."""
    if not isinstance(bounds, list) or len(bounds) != 4 or any(isinstance(v, bool) or not isinstance(v, (int,float)) or not math.isfinite(v) for v in bounds):
        raise TileSpatialIndexError("query bounds must contain four finite numbers")
    min_x,min_y,max_x,max_y=map(float,bounds)
    if max_x <= min_x or max_y <= min_y:
        raise TileSpatialIndexError("query bounds must have positive area")
    return sorted(item["tile_id"] for item in index.get("tiles", [])
                  if item["bounds_project_m"][0] < max_x and item["bounds_project_m"][2] > min_x
                  and item["bounds_project_m"][1] < max_y and item["bounds_project_m"][3] > min_y)


def tile_at_point(index: dict[str, Any], east: float, north: float) -> str | None:
    """Resolve a point to its half-open owner tile; return None for an unbaked cell."""
    size = index.get("tile_size_m")
    if isinstance(size, bool) or not isinstance(size, (int,float)) or not math.isfinite(size) or size <= 0:
        raise TileSpatialIndexError("index tile_size_m is invalid")
    tx,ty=math.floor(east/size),math.floor(north/size)
    grid_id=index.get("grid_id")
    target=f"{grid_id}/{tx}/{ty}"
    return target if any(item.get("tile_id")==target for item in index.get("tiles",[])) else None
