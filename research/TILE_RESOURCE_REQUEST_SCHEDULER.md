# Deterministic resource request scheduler policy

## Purpose

This module defines the scheduling decision boundary for future asynchronous tile/resource loading. It is intentionally independent of browser APIs, networking, and Three.js so concurrency, cancellation intent, retry behavior, and stale-response rules can be tested before runtime integration.

## Contract

The planner receives a priority-ordered desired resource list, current in-flight request identities, loaded resource IDs, per-resource retry state, a logical clock tick, a concurrency limit, an attempt limit, and a caller-owned monotonically increasing request sequence.

It emits:
- Cancellation IDs for in-flight work that is no longer desired or has already become loaded.
- Exact in-flight requests to keep.
- New requests in desired priority order, bounded by free concurrency slots.
- Resources waiting for retry time, waiting for concurrency, or exhausted by attempt limits.
- The next request sequence value.

Retry delay uses deterministic capped exponential backoff: attempt one waits the base delay, each subsequent failure doubles it, and the maximum delay caps the result. The caller records the resulting retry deadline after a failed request.

A completion is current only if its exact request ID/resource ID pair is still in the in-flight set and the resource remains desired. A late completion from a cancelled or superseded request is rejected.

## Runtime responsibilities not implemented here

- Execute abort/cancel and fetch operations.
- Persist in-flight state, request sequence, retry counters, and deadlines.
- Set real timeout/abort behavior and classify retryable versus permanent errors.
- Update the desired set as the player moves, and connect it to visibility and resource-cache policy.
- Validate payload checksums/schema before promoting a response to loaded.
- Decode, upload, and dispose GPU resources.

## Validation

    python3 -m unittest tests.world.test_resource_request_scheduler -v
