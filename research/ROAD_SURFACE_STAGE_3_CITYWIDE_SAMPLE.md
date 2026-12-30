# Road Surface Stage 3 — Citywide Sample Results

**CI run:** 52656315160  
**Source:** Pinned Geofabrik Missouri OSM snapshot, ODbL-1.0  
**PBF SHA-256:** `d69095b924c82e522aeeb1fae1f7cef50839e4bf199c63f982e6c17c4bb21339`  
**Artifact:** `stl-citywide-osm-geometry-snapshot`, ID `18202550217`, 49,421,718 bytes, 14-day retention.

## Result

The complete CI run passed: source snapshot verification, OSM geometry/topology/checksum validation, Stage 1 benchmark, Stage 2 IR build and validation, Stage 3 surface build and validation, and artifact upload.

- 69,305 source corridors loaded; 69,242 eligible for current physical surfaces.
- 63 proposed/planned/under-construction corridors were retained in the IR and excluded from current surface generation.
- 1,109 occupied 500 m tiles indexed; 8 tiles were selected deterministically with grade-class stratification and density ranking.
- 143 surface parts were produced; all 143 passed constrained triangulation and coverage validation.
- 34,764 triangles and 1,826 preserved polygon holes.
- 0 same-grade overlap conflicts and 0 quarantined surfaces in the selected sample.
- Source grade counts: 67,906 ground, 962 bridge, 246 tunnel, 191 layer-specific.
- Eligible surface counts: 67,857 ground, 949 bridge, 246 tunnel, 190 layer-specific.

## Selected tile sample

| Tile | Candidate corridors | Surface parts |
|---|---:|---:|
| -2:0 | 757 | 18 |
| -15:1 | 206 | 29 |
| -1:0 | 460 | 27 |
| -3:0 | 641 | 16 |
| -3:1 | 584 | 6 |
| 0:1 | 515 | 20 |
| -2:-1 | 505 | 21 |
| -5:1 | 503 | 6 |
| **Total** | **4,171** | **143** |

The source topology and full corridor graph were loaded for the whole city; only the selected 8 tile cores were unioned and triangulated.

## Performance

Measured on the GitHub-hosted runner:

| Phase | Time |
|---|---:|
| Source IR read and validation | 12.926 s |
| Topology graph and corridor buffering/index | 2.895 s |
| Selected-tile union and constrained triangulation | 6.659 s |
| Same-grade overlap detection | 0.011 s |
| Asset write | 0.647 s |
| **Total measured build** | **23.257 s** |

Peak process RSS: **1,150.94 MiB**.

The build indexed all 69,242 surface-eligible corridors and 1,109 occupied tiles. The 23.257-second measurement is for the bounded 8-tile output sample, not a full citywide union/triangulation.

## Interpretation and remaining work

The sample validates the source-topology union policy, grade separation, proposed-road filtering, constrained triangulation, and local overlap checks for these selected tiles. It does not prove that every city tile is free of overlaps, that all 1,109 tile seams are correct, or that the entire connected road network can be unioned within production memory budgets.

Stage 3 remains open for larger connected-component stress tests and comprehensive tile-boundary review. Stage 4 must still conform road surfaces to the exact terrain triangle mesh; Stage 5 must compile and validate the full citywide 500 m surface package. No production road assets or browser runtime were changed.
