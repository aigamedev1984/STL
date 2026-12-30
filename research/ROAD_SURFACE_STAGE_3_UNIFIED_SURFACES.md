# Road Surface Stage 3 — Topology-Constrained Unified Surface Samples

**Status:** Full 1,109-tile citywide surface compilation passed in CI run 52802524754. All 69,242 eligible source corridors are accounted for; 6,551 valid surfaces and 824,373 triangles were emitted, with 43 local overlap regions quarantined and no full surfaces lost. Remaining Stage 3 work is targeted seam/grade-edge QA; terrain conformance and runtime packaging remain separate gates.  
**Scope:** Offline research compiler only. No production road assets, runtime renderer, terrain draping, or deployment changes.

## Objective

Turn the Stage 2 source corridor graph into coherent road surface polygons without reintroducing the ribbon/junction overlay defects. A corridor surface is not allowed to merge solely because two polygons overlap in XY. The authoritative connection rule is source topology plus compatible grade.

## Compiler flow

1. Validate the Stage 2 IR manifest and all source sidecars.
2. Buffer each source centerline by half its width using flat end caps, bounded mitre joins, and deterministic parameters.
3. Build a disjoint-set graph using only junction groups marked `same_grade_connection_candidate`.
4. Keep ambiguous corridors isolated. Never union across distinct grade signatures.
5. Select bounded 500 m tiles deterministically, stratified to include ground, bridge, tunnel, layer, and ambiguous road classes where present.
6. For each selected tile, union only corridor polygons in the same topology-connected component and grade signature, then clip to the tile core.
7. Preserve Polygon/MultiPolygon parts and holes.
8. Triangulate each polygon with constrained Delaunay. Verify triangle validity, exterior coverage, and area equality before accepting the surface.
9. Compare separate same-grade components. Positive-area overlaps without shared source topology are reported; only the ambiguous overlap region is quarantined and subtracted from each affected surface. Safe remainders are re-triangulated and retained, and source-corridor mappings are recomputed.
10. Emit source-way-to-surface mappings, polygons, triangles, overlap conflicts, quarantine records, and a hash-verified manifest.

## Geometry parameters

- Buffer resolution: 8 quadrant segments.
- End caps: flat; OSM topology determines road connectivity, not round caps.
- Join: mitre with a 2.0 mitre limit.
- Tile core: 500 m, aligned to the existing local tile grid (zero origin).
- Deterministic tile selection supports bounded samples and complete citywide compilation; the full St. Louis build selected all 1,109 indexed 500 m tiles.
- Polygon overlap tolerance: (10^{-8},m^2).
- Triangulation coverage tolerance: max((10^{-8},m^2), surface area × (10^{-9})).

The full-city offline compiler now emits validated surface geometry for all 1,109 indexed 500 m tiles. It does not yet emit terrain-conformed heights, bridge deck elevations, normals, UVs, or runtime-ready tile assets.

## Safety rules

- No union based on XY overlap alone.
- No union across bridge/tunnel/layer grade signatures.
- Ambiguous grade corridors remain independent.
- Same-grade disconnected components with positive-area overlap are not unioned. Only the ambiguous overlap region is quarantined and removed from both surfaces; safe remainders are re-triangulated and retained. Fully covered surfaces are marked fully quarantined and retain no source-surface mapping.
- Source centerlines and source node IDs are never moved or rewritten.
- No renderer offsets, polygon offsets, z-fighting tricks, or address-specific patches.
- Surface meshes are accepted only after constrained triangulation coverage checks pass.

## Tests

- Same-grade corridors connected by shared OSM source nodes union into one surface.
- Bridge and ground surfaces sharing XY remain separate.
- Ambiguous grade corridors remain isolated.
- Two same-grade roads crossing in XY without a shared source node are not unioned; only their overlapping region is quarantined, while both non-overlapping surface remainders remain renderable.
- Polygon holes remain excluded by constrained triangulation.
- Deterministic compressed sidecar hashes.
- Manifest and asset checksum enforcement.
- Surface/quarantine/conflict references remain internally consistent.

See `research/ROAD_SURFACE_STAGE_3_CITYWIDE_SAMPLE.md` for the 64-tile scaling sample and the full 1,109-tile citywide compilation results.\n\n## Expanded sample and full-city evidence

- CI run 52660228648 passed all source, IR, geometry, and asset validation steps.
- 64 selected tiles produced 941 valid surface parts, 199,598 triangles, and 10,096 preserved holes.
- Ten same-grade disconnected-component overlap conflicts across 19 surfaces were localized to 10 quarantined overlap regions. No complete surface was quarantined; safe remainders were re-triangulated.
- Build time was 47.860 s and peak RSS was 1,257.21 MiB on the GitHub-hosted runner. This is a bounded 64-tile sample, not full-city surface compilation.

## Next gates

- Stress-test the largest connected components and dense urban junction clusters.
- Review bridge/tunnel/layer-separated cases and grade-tag edge cases.
- Expand adjacent-tile seam validation to real OSM geometry and all relevant grade classes.
- Prove complete source-way accounting across a broader/full-city compilation and determine deterministic component/tile batching limits.
- Stage 4 will split road triangles against the exact terrain mesh triangle boundaries and measure vertical residuals. Stage 5 will compile the full city into deterministic 500 m tiles and validate seams.


## Full-city source accounting and scale validation

- CI run 52802524754 compiled all 1,109 indexed occupied tiles.
- 69,242 of 69,242 surface-eligible source corridors were accounted for by retained surface mappings or explicit conflict records; zero unaccounted.
- 6,551 valid surfaces, 824,373 triangles, and 38,766 preserved holes.
- 43 local same-grade overlap regions were quarantined across 83 surfaces; no entire surface was quarantined.
- Full compiler time: 143.29 s; peak RSS: 2,055.77 MiB.
- All full-city assets passed the compiler validator, including complete tile selection and source-corridor accounting.

## Remaining gates

- Review the 43 quarantined same-grade overlap locations and grade-class edge cases as a targeted QA batch; no address-specific patches.
- Validate real adjacent-tile surface boundaries across all relevant grade classes.
- Stage 4 full-city ground-road conformance passed in CI run 52804337787: 4,242,181 triangles, 0.000 m vertical residual, 0 m² NoData omission, and 51,831.36 m² outside the terrain grid. Separate-grade surfaces remain XY-only pending deck/grade elevations.
- Stage 5: package terrain-conformed geometry into runtime 500 m tile assets with hashes, neighbor context, and deterministic seams; resolve the small terrain boundary remainder as part of terrain extent reconciliation.
- Stage 6: integrate the replacement package with existing independent tile streaming, then remove legacy ribbons/junction fans only after parity checks and browser QA.
