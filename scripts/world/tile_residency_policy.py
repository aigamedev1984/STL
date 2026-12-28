"""Deterministic, engine-neutral tile residency planning primitives."""
from __future__ import annotations

import math
from typing import Any


class TileResidencyPolicyError(ValueError):
    """Raised when a residency plan cannot be computed safely."""


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise TileResidencyPolicyError(f"{label} must be finite")
    return float(value)


def plan_tile_residency(
    index: dict[str, Any], *, focus_east_m: float, focus_north_m: float,
    radius_m: float, max_resident_tiles: int, resident_tile_ids: list[str] | None = None,
    pinned_tile_ids: list[str] | None = None, importance: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Select a bounded tile set by AABB distance, importance, then stable ID.

    Importance is a small non-negative additive priority, not a substitute for
    distance or a visibility test. Pinned tiles are mandatory and count toward
    the resident budget. The function performs no I/O and mutates no input.
    """
    east = _finite(focus_east_m, "focus_east_m")
    north = _finite(focus_north_m, "focus_north_m")
    radius = _finite(radius_m, "radius_m")
    if radius < 0:
        raise TileResidencyPolicyError("radius_m cannot be negative")
    if isinstance(max_resident_tiles, bool) or not isinstance(max_resident_tiles, int) or max_resident_tiles < 1:
        raise TileResidencyPolicyError("max_resident_tiles must be a positive integer")
    if not isinstance(index, dict) or index.get("type") != "STLTileSpatialIndex" or not isinstance(index.get("tiles"), list):
        raise TileResidencyPolicyError("a valid STLTileSpatialIndex is required")
    resident = set(resident_tile_ids or [])
    pinned = set(pinned_tile_ids or [])
    if not all(isinstance(value, str) and value for value in resident | pinned):
        raise TileResidencyPolicyError("resident and pinned IDs must be non-empty strings")
    records = {item.get("tile_id"): item for item in index["tiles"] if isinstance(item, dict)}
    if len(records) != len(index["tiles"]) or any(not isinstance(key, str) for key in records):
        raise TileResidencyPolicyError("index contains malformed or duplicate tile records")
    unknown = (resident | pinned) - set(records)
    if unknown:
        raise TileResidencyPolicyError(f"resident or pinned tile IDs are absent from index: {sorted(unknown)}")
    if len(pinned) > max_resident_tiles:
        raise TileResidencyPolicyError("pinned tile count exceeds resident tile budget")
    weights = importance or {}
    for tile_id, weight in weights.items():
        if tile_id not in records:
            raise TileResidencyPolicyError(f"importance references unknown tile: {tile_id}")
        if _finite(weight, f"importance[{tile_id}]") < 0:
            raise TileResidencyPolicyError("importance weights cannot be negative")

    candidates = []
    for tile_id, item in records.items():
        bounds = item.get("bounds_project_m")
        if not isinstance(bounds, list) or len(bounds) != 4:
            raise TileResidencyPolicyError(f"{tile_id} has invalid bounds")
        min_x, min_y, max_x, max_y = (_finite(v, f"{tile_id}.bounds") for v in bounds)
        dx = max(min_x - east, 0.0, east - max_x)
        dy = max(min_y - north, 0.0, north - max_y)
        distance = math.hypot(dx, dy)
        if distance <= radius or tile_id in pinned:
            candidates.append((tile_id, distance, float(weights.get(tile_id, 0.0))))
    candidates.sort(key=lambda item: (item[0] not in pinned, -item[2], item[1], item[0]))
    selected = [item[0] for item in candidates[:max_resident_tiles]]
    selected_set = set(selected)
    # Pinned tiles were sorted first and are guaranteed to fit.
    keep = selected_set | pinned
    evict = sorted(resident - keep, key=lambda tile_id: (
        -math.hypot(
            max(records[tile_id]["bounds_project_m"][0] - east, 0.0, east - records[tile_id]["bounds_project_m"][2]),
            max(records[tile_id]["bounds_project_m"][1] - north, 0.0, north - records[tile_id]["bounds_project_m"][3]),
        ), tile_id))
    load = sorted(selected_set - resident)
    return {
        "type": "STLTileResidencyPlan",
        "policy_version": "1.0.0",
        "focus_project_m": [east, north],
        "radius_m": radius,
        "max_resident_tiles": max_resident_tiles,
        "desired_tile_ids": selected,
        "load_tile_ids": load,
        "evict_tile_ids": evict,
        "pinned_tile_ids": sorted(pinned),
        "deferred_candidate_count": max(0, len(candidates) - len(selected)),
        "note": "Planning only: visibility/frustum, request concurrency, cancellation, memory bytes, decode/GPU budgets and cache recency are not modeled.",
    }
