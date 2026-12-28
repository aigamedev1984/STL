# Deterministic byte-budgeted resource cache policy

## Purpose

Tile count is not a memory budget: dense downtown tiles and sparse park tiles can have radically different resource costs. This pure, renderer-neutral cache-selection policy accepts explicit resource memory estimates.

## Contract

The plan_resource_cache function accepts a complete resource-ID to resident-memory-byte inventory, requested IDs in priority order, currently resident IDs, mandatory pinned IDs, a monotonic last-used sequence, a maximum cache budget, and bytes already reserved by in-flight loads.

Selection order:
1. Pinned resources (mandatory, in supplied order).
2. Requested resources in caller-supplied priority order.
3. Other resident resources by descending last-used sequence, then stable resource ID.

A resource is selected only when its estimated resident cost fits the remaining budget. Non-fitting candidates are deferred; resident resources not selected are candidates for eviction. Pinned resources that cannot fit cause a fail-closed error. In-flight reservations reduce available capacity before selection.

## Boundaries

- Byte estimates represent resident-memory cost, not compressed network payload size.
- The policy does not measure decoded object overhead, JavaScript heap use, GPU memory, or actual allocations.
- It does not issue requests, cancel work, update recency, evict objects, or dispose GPU resources.
- The caller must reconcile in-flight reservation ownership and update recency after actual use.
- This is a tested planning primitive, not a browser cache or production streaming runtime.

## Validation

    python3 -m unittest tests.world.test_resource_cache_policy -v

The policy is independent of Three.js, network APIs, browser storage, and asynchronous scheduling.
