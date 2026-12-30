# Road Surface Stage 3 — Expanded Citywide Sample Results

**CI run:** 52660228648 (successful)  
**Branch:** `engineering/road-surface-scale-benchmark`  
**Source:** Pinned Geofabrik Missouri OSM snapshot, ODbL-1.0  
**PBF SHA-256:** `d69095b924c82e522aeeb1fae1f7cef50839e4bf199c63f982e6c17c4bb21339`  
**Artifact:** `stl-citywide-osm-geometry-snapshot`, ID `18202148802`, 59,329,590 bytes; retained until 2027-03-30.

## Result

The complete CI workflow passed: OSM source identity and checksum validation, source geometry/topology validation, Stage 1 benchmark, Stage 2 corridor IR build and validation, expanded Stage 3 surface compilation, surface asset validation, and artifact upload.

- 69,305 source corridors; 69,242 eligible for current physical surfaces.
- 63 proposed/planned/under-construction corridors remain in the IR and are excluded from current surfaces.
- 1,109 occupied 500 m tiles indexed; 64 tiles selected deterministically for the expanded sample.
- 941 valid surface parts and 199,598 constrained-Delaunay triangles.
- 10,096 preserved polygon holes.
- 10 same-grade overlap conflicts across 19 participating surfaces.
- All 10 ambiguous overlap regions were quarantined locally; no entire surface was quarantined.
- Safe surface remainders were retriangulated and retained, with source-corridor mappings recomputed against the retained geometry.
- The validator passed, including the new source-mapping, local-cutout, and fully-overlapped-surface regression tests.

## Performance

Measured on the GitHub-hosted runner:

| Phase | Time |
|---|---:|
| Source IR read and validation | 13.744 s |
| Topology graph and corridor buffering/index | 2.004 s |
| Surface union and constrained triangulation | 28.596 s |
| Same-grade overlap detection | 0.057 s |
| Conflict cutout and retriangulation | 0.221 s |
| Asset write | 3.096 s |
| **Total measured build** | **47.860 s** |

Peak process RSS: **1,257.21 MiB**.

The run demonstrates that the expanded 64-tile sample compiles and validates within the GitHub-hosted runner's available memory. It does not establish full-city all-tile union/triangulation performance: the compiler still processes only the selected tile cores for surface construction, and the largest connected components and all tile seams require dedicated stress/validation.

## Conflict handling refinement

The initial Stage 3 policy quarantined both full surface components whenever disconnected same-grade surfaces overlapped. That was safe but unnecessarily destructive. The expanded implementation instead:

1. Detects positive-area overlap only between disconnected same-grade surface components.
2. Records the exact ambiguous overlap geometry and all participating source corridor IDs.
3. Subtracts that overlap region from each affected surface.
4. Re-triangulates the safe remainder with constrained Delaunay.
5. Recomputes source-corridor mappings against retained surface geometry.
6. Fully quarantines a surface only when no renderable remainder survives.

This does not merge disconnected roads or guess their intended connectivity. It removes only geometry whose ownership is ambiguous and preserves the remainder. Regression tests cover partial overlap and complete removal of a fully covered surface.

## Interpretation and remaining work

The 64-tile sample is stronger evidence than the initial 8-tile sample and exposes real source/topology conflicts that the initial sample did not encounter. The 10 conflicts are not silently hidden or merged. Their exact overlap regions are retained in quarantine diagnostics.

Stage 3 remains open. Remaining work includes:
- stress-testing the largest connected components and high-density downtown/inner-neighborhood junctions;
- reviewing bridge/tunnel/layer-separated cases and grade-tag edge cases;
- expanding tile-edge and adjacent-tile seam validation beyond synthetic fixtures;
- verifying every source corridor is accounted for across a broader/full-city compilation;
- measuring worst-case memory and deciding deterministic component/tile batching limits.

Stage 4 remains a separate gate: split road triangles against the exact terrain mesh triangle boundaries and measure vertical residuals. Stage 5 remains the full deterministic 500 m citywide surface package. No production road assets, runtime renderer, or deployed site were changed by this research increment.


## Full-city 1,109-tile compilation (2026-12-30)

**CI run:** 52802524754 — successful  
**Branch:** `engineering/road-surface-full-city-benchmark`  
**Artifact:** `stl-citywide-osm-geometry-snapshot`, ID `18263430064`, 88,727,562 bytes.

The compiler selected and processed **all 1,109 of 1,109 occupied 500 m tiles**. This is the first full-city Stage 3 surface compilation, not another bounded tile sample.

- 69,305 source corridors; 69,242 eligible for current physical surfaces; 63 proposed/planned/under-construction corridors excluded.
- 6,551 valid surface parts across 1,023 tiles with positive-area emitted surfaces. The other 86 indexed tiles contained no positive-area road surface after tile-core clipping.
- 824,373 constrained-Delaunay triangles and 38,766 preserved polygon holes.
- 43 same-grade overlap conflicts across 83 participating surfaces. All 43 exact ambiguous regions were quarantined locally; zero complete surfaces were quarantined.
- Source-corridor accounting is complete: all 69,242 eligible corridor IDs are represented in retained surfaces or explicit conflict records; zero eligible corridors are unaccounted.
- Independent artifact recount found 69,242 unique corridor IDs in the emitted surface mappings.
- The validator passed full-tile coverage, corridor-accounting, conflict/quarantine, triangulation, and asset-integrity checks.

Performance on the GitHub-hosted runner:

| Metric | Result |
|---|---:|
| Full compiler time | 143.29 s |
| Surface union and constrained triangulation | 110.21 s |
| Peak process RSS | 2,055.77 MiB |
| Compressed surface asset | 41.47 MB |

This demonstrates that the current offline compiler can process the complete indexed city road network within the hosted runner's available memory. It does not yet establish terrain conformance, runtime tile packaging, or visual correctness. No production road renderer, production road assets, or deployed site changed.
