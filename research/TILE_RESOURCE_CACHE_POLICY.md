# Deterministic byte-budgeted resource cache policy

## Purpose

The tile-count residency planner is useful for spatial selection, but tile count is not a memory budget: dense downtown tiles and sparse park tiles can have radically different resource costs. This policy adds a pure, renderer-neutral cache-selection layer that accepts explicit resource memory estimates.

## Contract

The plan_resource_cache function accepts:
- A complete resource-ID to resident-memory-byte estimate inventory.
- Requested resource IDs in explicit priority order.
- Currently resident resource IDs.
- Mandatory pinned resource IDs.
- A monotonic last-used sequence per cached resource for deterministic LRU retention.
- A maximum cache byte budget and bytes already reserved by in-flight loads.

Selection order is deterministic:
1. Pinned resources (mandatory and sorted by the supplied pinned list).
2. Requested resources in caller-supplied priority order.
3. Other resident resources by descending last-used sequence, then stable resource ID.

A resource is selected only when its estimated resident cost fits the remaining budget. Non-fitting candidates are reported as deferred; resident resources not selected are reported for eviction. Pinned resources that cannot fit cause a fail-closed error. In-flight reservations reduce available capacity before selection.

## Important boundaries

- Byte estimates represent resident-memory cost supplied by the caller, not compressed network payload size.
- The policy does not measure decoded object overhead, JavaScript heap use, GPU memory, or actual resource allocations.
- It does not issue requests, cancel work, update recency, evict objects, or dispose GPU resources.
- The caller must reconcile in-flight reservation ownership and update recency only after actual use.
- This is a tested planning primitive, not a browser cache or a production streaming runtime.

## Validation

Run:

    python3 -m unittest tests.world.test_resource_cache_policy -v

The policy is deliberately independent of Three.js, network APIs, browser storage, and asynchronous scheduling.
