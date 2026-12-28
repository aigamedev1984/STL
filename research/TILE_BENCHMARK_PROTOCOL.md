# Stage 1 — Spatial tile benchmark protocol

**Status:** experiment design; no format or tile-size decision is approved by this document.

## Purpose

Choose a scalable, low-cost delivery representation for the Saint Louis browser world using repeatable evidence rather than assumptions. Compare:

1. OGC 3D Tiles 1.1 with glTF 2.0 tile content and explicit hierarchy.
2. A small, documented custom tile index with the same glTF 2.0 tile payloads.
3. A custom index with a compact custom payload only if the first two results show a material, measurable reason to own a second geometry codec.

Compare spatial footprints of 256 m and 512 m, plus a hierarchical strategy that starts coarse and subdivides dense areas. Do not select a winner from metadata size alone.

## Fair-comparison rules

- Every candidate must be baked from the exact same immutable feature snapshot, source versions, coordinate transform, geometry simplification, attribute set, material policy, and deterministic ordering.
- Use EPSG:6344 (NAD83(2011) / UTM 15N) in preprocessing; publish local-origin coordinates in metres using the approved Arch-midpoint origin and X east / Y up / Z north convention.
- Preserve stable feature IDs and provenance. Do not drop attributes in one candidate to make it smaller.
- Keep mesh generation, quantization, compression, and texture settings identical wherever the formats permit. Record unavoidable differences.
- Separate index/manifest bytes from geometry payload bytes and report both as well as total transfer.
- Record raw and gzip/brotli transfer sizes. Use the same compression algorithm and level for every comparable artifact.
- Report cold-cache and warm-cache results separately. Never mix browser-cache hits with network transfer.
- Do not use CI virtual GPU timing as evidence for physical-GPU frame-rate goals.

## Required spatial test areas

Use a versioned sample set that includes materially different content densities and geometry types:

- **Arch landmark:** the dedicated Gateway Arch model and nearby ground/landmark context. Keep the current parametric Arch design model research-only until its envelope, orientation, anchoring, and authoritative engineering evidence are reviewed.
- **Dense downtown:** the highest practical building/part density in the approved Arch/downtown AOI, including nested building parts and tall-building cases.
- **Riverfront/open space:** lower building density, larger open areas, shoreline/terrain transitions, and longer sight lines.

The current NGS orthophoto samples are visual QA only and are not suitable as independent positional checkpoints. The OSM/Overture comparison is source reconciliation, not independent positional validation. These limitations must remain attached to any benchmark snapshot.

## Candidate tiling matrix

| Strategy | Footprint / hierarchy | Required variants |
|---|---|---|
| Fixed-small | 256 m × 256 m | OGC 3D Tiles; custom index |
| Fixed-large | 512 m × 512 m | OGC 3D Tiles; custom index |
| Adaptive | 512 m parent subdivided to 256 m children in dense regions; retain parent in sparse regions | OGC hierarchy; custom hierarchy |

Use a fixed, documented tile-grid origin aligned to the project CRS. Do not shift the grid independently to improve one format's result. Include edge tiles and empty-tile policy in the report.

## Metrics to capture

### Packaging and network
- Tile count and index/tileset count.
- Raw and compressed index bytes.
- Raw and compressed payload bytes, total bytes, and largest individual asset.
- Request count for the initial camera view and for each traversal scenario.
- Duplicate feature bytes across tiles, if any.
- Cache hit rate, transferred bytes, and failed/retried requests.

### CPU, memory, and rendering
- Fetch, parse, decode, and first-visible-frame latency (p50/p95).
- Peak JS heap and total page memory where browser tooling exposes it.
- GPU geometry/texture memory estimates, draw calls, triangles, active tiles, queued tiles, and resident tile count.
- Frame-time p50/p95/p99 during stationary viewing, walking, flying, and rapid boundary crossings.
- Tile activation/eviction churn and time to recover after a missing/corrupt tile.

### Reliability
- Cold start on a throttled connection.
- Slow, interrupted, and resumed downloads.
- Missing tile, truncated payload, invalid JSON, checksum mismatch, unsupported schema version, and stale manifest.
- Rapid travel across many boundaries, reverse direction, revisit, and long-session memory stability.
- Browser refresh during loading and during camera movement.
- Explicit GPU resource disposal after eviction; repeated revisit must not grow resident resource counts without bound.

## Browser measurement protocol

Use the same pinned browser version, machine, OS, power mode, display resolution, device-pixel ratio, quality preset, camera path, and network profile for all candidates. Record all of them in each result. Use physical devices for GPU/frame-time acceptance.

For each scene and candidate:
1. Clear site data and cache; record cold-start request and transfer metrics.
2. Load a fixed camera pose and wait for a defined settled condition (all visible required tiles loaded or a timeout/error recorded).
3. Record time to first useful frame and time to settled view.
4. Run the exact same scripted camera path for at least 3 repetitions; report p50/p95/p99, not only averages.
5. Repeat with warm cache and distinguish cached from transferred bytes.
6. Run boundary-crossing and revisit loops for at least 10 minutes; record resident resources and memory trend.
7. Run each injected failure case and record recovery behavior.
8. Repeat on supported desktop browsers. A result from a virtualized CI runner is functional evidence only.

## Acceptance gates

A candidate cannot be selected unless:

- The same source snapshot and visual output are used across candidates.
- All manifests, bounds, references, IDs, and payloads validate.
- No missing/duplicate features are introduced by partitioning; boundary features have a deterministic ownership or clipping rule.
- The runtime can cancel stale requests, bound concurrency, prioritize visible content, and dispose evicted GPU resources.
- Corrupt, missing, stale, and incompatible content produces a recoverable fallback/error state.
- Dense downtown and sparse riverfront/open-space cases are both represented.
- Results include complete conditions and raw machine-readable measurements.
- The preferred option has a credible maintenance/tooling path and does not exceed free hosting constraints.

The winner is a Pareto decision: transfer, request count, first-visible latency, memory, frame-time, resilience, implementation complexity, interoperability, and long-term maintenance all matter. If no candidate dominates, use a clearly bounded hybrid and document why.

## Hosting constraints to verify

Current architecture research records Cloudflare Pages Free limits of 20,000 files per site and 25 MiB per asset, and GitHub Pages a 1 GB published-site limit with a soft 100 GB/month bandwidth limit. Reconfirm current provider terms before deployment; do not treat these historical figures as a permanent guarantee. Keep raw source datasets and large intermediate files out of the application repository.

## Evidence and decision record

Every run must save:
- A manifest identifying source snapshot hashes, data release/schema, AOI, coordinate operation, bake version, format/version, tile-grid origin, and all bake settings.
- A machine-readable per-tile inventory and per-scenario measurements.
- Browser/device/network conditions and camera-path identifiers.
- Validation and failure-injection outcomes.
- A concise human-readable interpretation, including limitations and rejected alternatives.

Only after repeatable measurements should T-003 (tile representation) and T-004 (tile dimensions/hierarchy) in DECISIONS.md be moved from open to approved. Update PERFORMANCE.md with measured budgets and STATUS.md with exact evidence. No production baking or runtime integration is authorized by this protocol alone.
