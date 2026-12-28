# Performance and Quality Budgets

**Status:** goals approved; numeric runtime budgets remain provisional until Stage 1 measurements.

## User-facing goals
- Medium: target 60 FPS at 1920×1080 on a representative midrange laptop.
- Low: target at least 30 FPS on representative integrated graphics.
- High: maximize visual quality on capable hardware without destabilizing the runtime.
- Initial load target: under 30 MB transferred for the app plus the initial visible world sample. This is a target to test, not a current result.

## Measurement protocol
Every reported result must state:
- Device CPU, GPU, RAM, operating system, and power mode where known.
- Browser and version.
- Display resolution, device pixel ratio, quality preset, and graphics settings.
- Exact scene/camera position, loaded geographic tiles, network conditions, and test duration.
- Frame-time percentiles (not just average FPS), load/parse/decode time, peak memory where observable, request count, draw calls, triangle count, and resource counts.
- Whether measurement ran on physical hardware or virtualized CI.

Do not use a virtualized CI FPS result to claim the user's hardware target has passed. CI should test deterministic functional/resource invariants and catch regressions; real-device performance needs a reproducible benchmark run.

## Budgets to establish in Stage 1
- Initial critical-path transfer size and total first-view transfer.
- Tile compressed size and request count.
- Peak CPU and GPU memory for the sample.
- Tile parse/decode and first-visible-frame latency.
- Draw calls, triangles, texture memory, and geometry memory by quality tier.
- Frame-time percentiles while stationary, walking, flying, and rapidly traversing tiles.
- Streaming queue length and eviction/reload behavior.
- Maximum tolerated missing/corrupt data recovery time.

## Required optimizations to evaluate
- Spatial hierarchy and tile-level LOD.
- Frustum and distance culling.
- Instanced/batched rendering and shared materials/geometries.
- Simplified collision/query geometry if needed for exploration controls.
- Async decode/worker processing where supported and beneficial.
- Bounded loading concurrency, cancellation, prioritization, and cache eviction.
- Explicit disposal of Three.js/GPU resources on tile eviction.
- Selective shadow updates and quality-dependent shadow distance/resolution.
- Floating origin/camera-relative rendering.

## Reliability/performance torture tests
- Fly rapidly across many tile boundaries and reverse direction repeatedly.
- Revisit the same areas for an extended session; verify memory does not grow without bound.
- Switch quality settings repeatedly while tiles are loading.
- Simulate slow and interrupted network connections.
- Remove, truncate, corrupt, or version-mismatch tile files.
- Refresh during loading and during camera movement.
- Run a long session and inspect memory/resource counts.
- Repeat on supported desktop browsers.

## Reporting
A performance claim is valid only when supported by a saved benchmark record and the test conditions above. Budgets may be tightened or revised after Stage 1, but changes must be documented in DECISIONS.md with rationale.
