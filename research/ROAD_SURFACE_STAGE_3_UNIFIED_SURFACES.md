# Road Surface Stage 3 — Topology-Constrained Unified Surface Samples

**Status:** Initial bounded tile-sample compiler implemented; citywide CI pending  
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
9. Compare separate same-grade components. Positive-area overlaps without shared source topology are reported and both surfaces are quarantined rather than silently unioned.
10. Emit source-way-to-surface mappings, polygons, triangles, overlap conflicts, quarantine records, and a hash-verified manifest.

## Geometry parameters

- Buffer resolution: 8 quadrant segments.
- End caps: flat; OSM topology determines road connectivity, not round caps.
- Join: mitre with a 2.0 mitre limit.
- Tile core: 500 m, aligned to the existing local tile grid (zero origin).
- Sample count: 8 tiles by default, selected deterministically by grade-class representation and corridor density.
- Polygon overlap tolerance: (10^{-8},m^2).
- Triangulation coverage tolerance: max((10^{-8},m^2), surface area × (10^{-9})).

The tile samples are a bounded algorithm/robustness experiment, not the complete citywide road package. The compiler does not currently emit terrain heights, bridge deck elevations, normals, UVs, or runtime tile assets.

## Safety rules

- No union based on XY overlap alone.
- No union across bridge/tunnel/layer grade signatures.
- Ambiguous grade corridors remain independent.
- Same-grade disconnected components with positive-area overlap are not unioned. Only the ambiguous overlap region is quarantined and removed from both surfaces; safe remainders are re-triangulated and retained.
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

See `research/ROAD_SURFACE_STAGE_3_CITYWIDE_SAMPLE.md` for the first citywide sample, conflict results, and measured performance.\n\n## Next gates

- Review citywide sampled tiles and conflict counts, including the highest-density urban tile and bridge/tunnel cases.
- Expand stress fixtures for acute junctions, short segments, roundabouts, parallel divided carriageways, and nested holes.
- Measure union/triangulation time and peak memory on larger connected components.
- Only after Stage 3 geometry is accepted, Stage 4 will split road triangles against the exact terrain mesh triangle boundaries. Stage 5 will compile the full city into deterministic 500 m tiles and validate seams.
