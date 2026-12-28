"""Deterministic, engine-neutral byte-budgeted resource cache planning."""
from __future__ import annotations

from typing import Any


class ResourceCachePolicyError(ValueError):
    """Raised when a byte-budgeted cache plan cannot be computed safely."""


def _non_negative_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ResourceCachePolicyError(f"{label} must be a non-negative integer")
    return value


def _unique_ids(values: list[str] | None, label: str) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list) or any(not isinstance(item, str) or not item for item in values):
        raise ResourceCachePolicyError(f"{label} must be a list of non-empty resource IDs")
    if len(values) != len(set(values)):
        raise ResourceCachePolicyError(f"{label} must not contain duplicate resource IDs")
    return list(values)


def plan_resource_cache(
    resource_sizes_bytes: dict[str, int], *, requested_resource_ids: list[str],
    max_cache_bytes: int, resident_resource_ids: list[str] | None = None,
    pinned_resource_ids: list[str] | None = None,
    last_used: dict[str, int] | None = None, reserved_bytes: int = 0,
) -> dict[str, Any]:
    """Plan a cache set within a byte budget without performing I/O or mutation.

    Sizes describe estimated resident-memory cost, not compressed transfer size.
    Reserved bytes account for allocations already committed to in-flight loads.
    Pinned resources are mandatory; requested resources follow caller priority;
    other resident resources are retained by most-recent-use sequence then ID.
    """
    if not isinstance(resource_sizes_bytes, dict) or not resource_sizes_bytes:
        raise ResourceCachePolicyError("resource_sizes_bytes must be a non-empty mapping")
    sizes: dict[str, int] = {}
    for resource_id, size in resource_sizes_bytes.items():
        if not isinstance(resource_id, str) or not resource_id:
            raise ResourceCachePolicyError("resource IDs must be non-empty strings")
        sizes[resource_id] = _non_negative_int(size, f"resource_sizes_bytes[{resource_id}]")

    requested = _unique_ids(requested_resource_ids, "requested_resource_ids")
    resident = _unique_ids(resident_resource_ids, "resident_resource_ids")
    pinned = _unique_ids(pinned_resource_ids, "pinned_resource_ids")
    known = set(sizes)
    unknown = (set(requested) | set(resident) | set(pinned)) - known
    if unknown:
        raise ResourceCachePolicyError(f"resource IDs are absent from size inventory: {sorted(unknown)}")

    budget = _non_negative_int(max_cache_bytes, "max_cache_bytes")
    reserved = _non_negative_int(reserved_bytes, "reserved_bytes")
    if reserved > budget:
        raise ResourceCachePolicyError("in-flight reserved bytes exceed cache budget")
    available = budget - reserved

    recency = last_used or {}
    if not isinstance(recency, dict):
        raise ResourceCachePolicyError("last_used must be a mapping")
    for resource_id, sequence in recency.items():
        if resource_id not in known:
            raise ResourceCachePolicyError(f"last_used references unknown resource: {resource_id}")
        _non_negative_int(sequence, f"last_used[{resource_id}]")

    pinned_total = sum(sizes[item] for item in pinned)
    if pinned_total > available:
        raise ResourceCachePolicyError("pinned resource bytes exceed available cache budget")

    candidates = list(pinned)
    candidate_set = set(candidates)
    for resource_id in requested:
        if resource_id not in candidate_set:
            candidates.append(resource_id)
            candidate_set.add(resource_id)
    retained = sorted(
        (item for item in resident if item not in candidate_set),
        key=lambda item: (-recency.get(item, 0), item),
    )
    candidates.extend(retained)

    selected: list[str] = []
    selected_set: set[str] = set()
    selected_bytes = 0
    deferred: list[str] = []
    for resource_id in candidates:
        cost = sizes[resource_id]
        if selected_bytes + cost <= available:
            selected.append(resource_id)
            selected_set.add(resource_id)
            selected_bytes += cost
        else:
            deferred.append(resource_id)

    evict = sorted(set(resident) - selected_set)
    resident_set = set(resident)
    load = [item for item in selected if item not in resident_set]
    return {
        "type": "STLResourceCachePlan",
        "policy_version": "1.0.0",
        "max_cache_bytes": budget,
        "reserved_bytes": reserved,
        "available_bytes": available,
        "selected_resource_ids": selected,
        "load_resource_ids": load,
        "evict_resource_ids": evict,
        "deferred_resource_ids": deferred,
        "selected_resource_bytes": selected_bytes,
        "total_committed_bytes": selected_bytes + reserved,
        "pinned_resource_ids": sorted(pinned),
        "note": (
            "Planning only. Sizes are caller-supplied resident-memory estimates; "
            "network bytes, decoded object overhead, GPU allocations, actual in-flight "
            "load ownership, and cache recency updates are not measured or managed."
        ),
    }
