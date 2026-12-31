# Road Surface Stage 4 — Exact Terrain-Triangle Conformance

**Status:** Design contract and reference clipper merged in PRs #260–#261; numeric/renderer-alignment self-audit fixes merged in PR #263. No production renderer or asset changes.
**Depends on:** Stage 3 unified road-surface compiler (merged in PR #259).
**Purpose:** Ensure every ground-road triangle describes the same piecewise-planar surface as the rendered terrain, plus one documented clearance offset.

## 1. Problem statement

The terrain preview is a regular grid. Each valid grid cell is split into two triangles along the top-right to bottom-left diagonal:

- Triangle A: top-left, bottom-left, top-right.
- Triangle B: top-right, bottom-left, bottom-right.

The runtime terrain sampler uses piecewise-linear interpolation on those same two triangles. The current road preview samples terrain at ribbon vertices and connects those vertices into larger triangles. If a road triangle crosses a terrain grid edge or the cell diagonal, its planar interpolation can differ from the terrain mesh in the triangle interior even when all road vertices have correct sampled heights. This can produce floating or buried patches and edge artifacts.

Stage 4 must make the road mesh conform to the terrain mesh topology, not merely sample it more frequently.

## 2. Authoritative coordinate and surface contract

1. Horizontal positions are projected local-metre coordinates in the existing EPSG:6344-derived local frame. Do not transform or move OSM centerlines.
2. Terrain grid origin, spacing, row direction, diagonal, NoData rules, base elevation, and float precision are authoritative inputs from the terrain package.
3. Terrain height is piecewise planar on the exact two triangles emitted by the terrain renderer. No bilinear interpolation.
4. Ground-road surface elevation is terrain elevation plus exactly one configured clearance: initially 0.30 m, subject to the existing renderer's verified policy.
5. Clearance is applied after terrain interpolation and uniformly to every ground-road vertex. Remove the legacy junction-only +0.015 m adjustment and all polygon-offset/render-order workarounds in the replacement path.
6. Bridge decks and tunnel/underground surfaces are separate grade classes. They must not be conformed to the ground terrain unless a separate explicit deck/lining elevation source and policy is supplied.
7. NoData is a hard boundary. Never interpolate through a cell containing a NoData corner. Emit a diagnostic and quarantine or omit only the affected surface fragment according to the offline package policy.

## 3. Required algorithm

### 3.1 Split against the actual terrain facets

For each ground-road polygon/triangle:

1. Compute its horizontal bounding box and enumerate only terrain cells intersecting that box.
2. For each intersecting cell, construct its two exact terrain facet triangles using the renderer's vertex ordering and diagonal.
3. Clip the road polygon/triangle against each facet triangle in 2D using robust polygon clipping. The intersection is convex when the input is a triangle and the clipping region is a terrain facet triangle.
4. Discard only zero-area intersections within a documented numeric tolerance.
5. Triangulate each retained convex intersection as a fan (or use constrained triangulation if the input fragment can be non-convex or contain holes).
6. For every resulting vertex, evaluate height from the plane of that specific terrain facet. Do not re-sample through a different facet or use bilinear interpolation.
7. Apply the single ground-road clearance and emit the resulting triangles.
8. Preserve source surface/corridor IDs, tile ownership, and stable deterministic ordering.

The critical invariant is that every emitted ground-road triangle lies entirely within one terrain facet. Its three vertices are evaluated on that facet's plane; therefore its interior is coplanar with the terrain facet, apart from the constant clearance.

### 3.2 Boundary ownership and precision

- Use a deterministic half-open ownership convention for terrain cell/facet boundaries to prevent duplicate fragments.
- Shared boundaries may be represented by adjacent facets, but must not create positive-area duplicate coverage or cracks.
- Use double precision for clipping/intersection and plane evaluation; quantize only at the declared output boundary.
- Canonicalize vertex ordering and triangle ordering before hashing.
- Avoid arbitrary coordinate nudges. If robust predicates require a precision grid, document its size and prove its maximum positional/vertical error is within the acceptance tolerance.
- Use the same terrain grid hash and sampling contract in the road package manifest. A road package built against a different terrain grid must fail validation.

### 3.3 Tile boundaries

- Compile with terrain neighbor context sufficient to evaluate every facet intersecting a road surface in the tile core.
- Clip final ownership to the existing 500 m road tile core only after terrain-facet splitting, or prove an equivalent order produces byte-identical shared boundaries.
- A terrain facet crossing a road tile boundary must use the same source elevations and plane on both sides.
- Emit seam diagnostics for duplicated, missing, or mismatched edge fragments.

## 4. Runtime integration contract

The runtime must not perform polygon Boolean operations or triangulation. The offline compiler emits already-conformed triangle meshes or compact per-tile buffers. Runtime loading validates:

- schema and compiler version;
- terrain package identity/hash;
- source snapshot and coordinate frame;
- clearance value and units;
- tile bounds and ownership;
- finite coordinates, valid indices, and triangle counts;
- declared conformance residual and NoData/quarantine summaries.

The runtime may continue to use existing tile streaming and material batching, but must not merge incompatible grade classes. Old road ribbons and junction fans are not mixed with the new unified surface package in a tile.

## 5. Automated validation

### Geometry invariants

- Every ground-road triangle lies within exactly one valid terrain facet, within horizontal clipping tolerance.
- Every vertex height equals the corresponding facet-plane height plus the one clearance, within 0.01 m in double-precision compiler output.
- Random interior barycentric samples of each emitted triangle agree with terrain-facet height plus clearance within 0.01 m.
- No triangle crosses a terrain grid edge or the top-right-to-bottom-left cell diagonal.
- NoData facets receive no ground-road triangles.
- No zero-area, inverted, non-finite, or duplicate positive-area fragments.
- Union of emitted fragments matches the source ground-road polygon within declared area tolerance, except explicitly quarantined NoData/invalid regions.

### Required fixtures

1. Flat terrain; road wholly inside one facet.
2. Road crossing a vertical grid edge.
3. Road crossing a horizontal grid edge.
4. Road crossing the terrain cell diagonal.
5. Road crossing multiple cells and both facet types.
6. Non-planar saddle cell where bilinear and piecewise-triangle interpolation differ.
7. Curved road boundary and acute polygon corners.
8. Road tile edge coincident with a terrain grid edge.
9. Road tile edge crossing a terrain facet.
10. NoData corner, NoData cell, and a road partly/fully covered by NoData.
11. Steep slope and ridge/valley transitions.
12. Deterministic repeat build and adjacent-tile seam comparison.
13. Bridge/ground and tunnel/ground XY crossings, proving only ground surfaces are terrain-conformed.

### Metrics

Report maximum, p95, and p99 vertical residual after subtracting the configured clearance; maximum horizontal coverage error; area difference; triangle count; NoData/quarantine area; duplicate-fragment count; seam mismatch count; compile time; and peak RSS.

Initial acceptance target: maximum vertical residual <= 0.05 m, with an internal compiler target <= 0.01 m. The 0.05 m target is not permission to hide larger systematic errors; all outliers must be spatially identified and explained. Tighten the target where source precision permits.

## 6. Implementation sequence

1. Add a small, independent terrain-facet clipping/conformance module with explicit inputs and deterministic outputs.
2. Add unit tests for all fixtures above, including an adversarial saddle-cell case that fails vertex-only draping.
3. Add a residual/coverage validator that independently reconstructs the terrain facet plane from the terrain grid rather than trusting compiler-reported values.
4. Integrate the module into the offline Stage 3 surface compiler, preserving source mappings and grade classes.
5. Benchmark representative 500 m tiles, dense intersections, and the largest surface components. Use spatial indexing; do not scan the entire terrain grid for every road triangle.
6. Validate real adjacent-tile seams and NoData behavior.
7. Only after offline evidence passes, add a versioned runtime asset reader behind a fail-closed compatibility gate.
8. Keep the legacy renderer as the active production path until a complete validated package and browser QA are available.

## 7. Explicit non-goals

- No road centerline or source topology changes.
- No bilinear terrain approximation.
- No arbitrary vertex densification as a substitute for facet splitting.
- No renderer depth tricks, polygon offsets, per-junction elevation nudges, or address-specific patches.
- No ground draping of bridges or tunnels.
- No runtime Boolean geometry operations or triangulation.
- No deployment or production asset replacement in this stage.

## 8. Exit gate

Stage 4 is complete only when the conformance compiler, independent validator, synthetic fixtures, real-geometry tile tests, deterministic builds, NoData handling, and terrain/road seam checks all pass. Production integration remains a later gate and requires browser verification at the previously reported road-defect location and representative citywide areas.


## 9. Reference algorithm spike (PR #261)

- Added `scripts/research/terrain_facet_conformance.py`, a dependency-free reference implementation using convex polygon clipping against the exact two terrain facets per grid cell.
- The candidate-cell search is bounded by the road triangle's grid-space bounding box; each clipped polygon is triangulated as a fan and its vertex elevations are evaluated from that specific terrain facet plane plus one uniform clearance.
- Facets with any NoData corner are omitted rather than interpolated. This is a reference behavior; a production compiler must report the omitted area and preserve explicit quarantine diagnostics.
- Added `tests/research/test_terrain_facet_conformance.py` and a focused GitHub Actions workflow. The corrected CI run **52676361952** passed all five tests, covering flat terrain/clearance, diagonal splitting, non-planar saddle-cell plane evaluation, NoData exclusion, and invalid inputs.
- The first CI attempt exposed a test-fixture mistake: the supposedly invalid road triangle was actually wholly inside the valid facet. The fixture was corrected to target the NoData facet, and the rerun passed. The implementation was not weakened to satisfy the test.
- This is a synthetic algorithm proof only. It does not yet establish real citywide coverage, independent residual validation, multi-cell seam correctness, compiler performance, or runtime integration. Stage 4 remains in progress.


## 10. Self-audit findings and corrections (PR #263)

A source-level review compared the reference algorithm directly with `src/world/terrainPreview.ts` and found two correctness/robustness issues before compiler integration:

1. **Projected-coordinate area precision.** The original shoelace calculation multiplied large absolute projected coordinates. It was replaced with a translated-origin calculation so the area sum operates on local coordinate differences. A regression uses EPSG:6344-scale coordinates around easting 600,000 m and northing 4,300,000 m while preserving an 18 m by 18 m right-triangle area.
2. **NoData cell topology.** The runtime terrain renderer emits neither triangle when any of a cell's four corner elevations is non-finite. The initial reference algorithm skipped only an individual facet containing NoData, which could emit one road facet over a terrain cell that the renderer had removed entirely. The reference algorithm now skips the entire cell, matching runtime behavior. A regression places a road in the otherwise-valid facet of a partially NoData cell and verifies no triangles are emitted.

Additional regressions cover multi-cell clipping/area conservation and a road edge exactly coincident with a terrain grid edge. The focused CI run **52680356950** completed successfully; its test step passed.

The self-audit also found the focused workflow's push-branch allowlist did not include the new audit branch. The branch was added to the workflow trigger. This was a CI coverage issue, not a geometry failure.

**Audit conclusion:** the reference clipper now matches the inspected runtime cell diagonal and cell-level NoData omission rule, and its synthetic suite passes. Remaining risks are not closed: independent residual/coverage validation, adversarial near-degenerate predicates, actual terrain binary/NaN adaptation, real road/terrain samples, tile seams, performance, and production compiler integration are still required.

## 11. Independent emitted-mesh validator (PR #265)

- Added `scripts/research/validate_terrain_conformance.py`. It independently reconstructs terrain cell/facet ownership from each emitted triangle and does not reuse the clipper's polygon clipping or plane-height helpers.
- Checks finite/non-degenerate geometry, terrain-grid containment, same-cell and same-facet containment via independent barycentric tests, NoData exclusion, and vertical residuals against the corresponding terrain facet plane plus clearance.
- Reports triangle count, emitted horizontal area, and maximum/p95/p99 vertical residual.
- Added an explicit adapter for the runtime's Float32 NaN NoData sentinel, converting NaN to the offline IR's `None` representation while rejecting infinities.
- Inspected the checked-in terrain preview metadata: runtime positions use a local frame (origin east about -995.45 m, origin north about 1080.46 m), not absolute UTM coordinates. A Float32 regression checks representative local positions and base-adjusted elevations; maximum quantization remains below 0.001 m.
- Self-audit caught and corrected two issues before merge: an initial barycentric containment implementation was too strict for valid boundary vertices, and the first negative diagonal test fixture did not actually cross the diagonal. The corrected validator and corrected fixture passed the final CI run.
- GitHub Actions run **52681710379** passed **15 tests**. PR #265 merged as `27bad41d5ec56510f936bf0afdbff5067d2ac190`.

**Remaining gates:** the validator currently checks emitted triangles individually; source-polygon union coverage and omitted-area accounting still need independent verification. Real city road/terrain samples, NoData boundary area accounting, adjacent tile seams, near-degenerate stress, offline compiler integration, and production runtime integration remain open. No production renderer or road assets were changed.

## 12. Real St. Louis preview road/terrain integration sample (PR #266)

- Added `scripts/research/validate_preview_road_terrain_sample.py` and a CI test using the checked-in OSM-attributed road preview plus the exact checked-in Float32 terrain preview binary.
- The sample verifies the compressed and uncompressed terrain SHA-256 values and the NaN/NoData count before use.
- It selects 128 short OSM road segments inside complete valid terrain cells. For a controlled conformance fixture only, each segment is expanded to a 3 m-wide rectangle; this is explicitly not treated as authoritative road-width data.
- Each of the 256 source triangles is clipped to terrain facets and checked by the independent emitted-mesh validator.
- Final GitHub Actions run **52681942891** passed all **16 tests** and printed these real-data metrics:
  - 128 road segments; 256 source triangles.
  - 2,342 terrain-conformed output triangles.
  - Source area: 1,776.9493920269533 m².
  - Emitted area: 1,776.949392026949 m².
  - Area coverage ratio: 0.9999999999999976.
  - Maximum, p95, and p99 vertical residual: 0.0 m in double-precision reference output.
- PR #266 merged as `924c93006a66fb0557f5abfb20eecefeb86d9b67`.

**Interpretation:** this is the first integration proof on actual St. Louis road and terrain source assets, but it is a bounded sample of 128 short segments, not the citywide road network. The 3 m width is a test-fixture assumption. It does not yet validate source corridor union coverage, NoData-edge omission area, bridges/tunnels, adjacent 500 m tile seams, large connected components, or full compiler performance. No production road renderer, assets, or deployment changed.

## 13. Explicit source-area accounting and NoData audit (PR #267)

- Added `conform_triangle_with_coverage`, returning emitted triangles plus source area, emitted area, NoData-omitted area, outside-grid area, area-balance error, and emitted triangle count. The original `conform_triangle` remains as a compatibility wrapper; new compiler callers should use the coverage-reporting API.
- Coverage is partitioned using the same runtime cell-level NoData rule: if any of a cell's four terrain samples is non-finite, neither terrain facet exists and the intersecting road area is classified as NoData-omitted.
- The real St. Louis sample no longer filters out road segments intersecting NoData. Candidate cell windows are clamped to terrain bounds, so partial out-of-grid geometry is accounted for rather than rejected before measurement.
- Added synthetic tests for fully NoData, partially out-of-bounds, and mixed valid/NoData/outside cases.
- Self-audit caught a fixture-design error in the mixed case: a single NoData vertex invalidated both neighboring cells, leaving no valid emitted region. The fixture was corrected to retain one valid neighboring cell while still crossing NoData and the terrain boundary.
- Final CI run **52682411250** passed **19 tests** and the real-data sample:
  - 128 road segments; 256 source triangles; 2,018 emitted triangles.
  - Source area: 1,910.6171098863895 m².
  - Emitted area: 1,534.038406928901 m² (80.2902%).
  - NoData-omitted area: 376.5787029574874 m² (19.7098%).
  - Outside-grid omitted area: approximately 7.95 × 10⁻¹² m².
  - Area-balance error: approximately 6.69 × 10⁻¹² m².
  - Maximum/p95/p99 vertical residual: 0.0 m in double-precision reference output.
- PR #267 merged as `dbac59d29e930345ad4e55798e3a28c453ee71ee`.

**Important interpretation:** the earlier preview sample reported approximately 100% area coverage because it pre-filtered every road segment touching a NoData cell. The corrected, more representative sample reveals about 19.71% of the selected source footprint is over terrain cells omitted by the runtime's current NoData rule. This is not a clipping failure; it is unavailable terrain support. It must be resolved with terrain gap recovery or an explicit, reviewed road/terrain policy before production integration. Do not silently bridge these gaps or claim full coverage.

**Still open:** source road polygon coverage at compiler scale, citywide terrain coverage, bridge/tunnel elevation treatment, terrain/road tile seam proof, and a validated transform from citywide EPSG:6344 coordinates to the local terrain-preview frame. The current preview integration remains a bounded test, not a citywide compiler integration. No production renderer/assets/deployment changed.

## 14. Road/terrain coordinate-frame contract (PR #268)

- Added `scripts/research/validate_terrain_road_frame.py`, a fail-closed validator requiring EPSG:6344 and east/north axis order on both road and terrain data.
- For Stage 2 road corridor IR, the validator compares `coordinate_reference.anchor_projected_m` against the citywide terrain header's `preview_frame.anchor_easting` / `anchor_northing`, rejecting a difference greater than 0.01 m. This catches a mismatch caused by different CRS operation selection before any geometry is clipped.
- For the existing preview road layer, which predates numeric projected-anchor metadata, it requires exact equality of the anchor provenance object. The preview road and terrain builders both construct their CRS84-to-EPSG:6344 operation with PyProj's non-ballpark `Transformer.from_crs(..., always_xy=True, allow_ballpark=False, only_best=True)` policy. This is a provenance/code-contract check, not an independently measured numeric anchor comparison.
- The real preview integration sample now executes this frame validator before clipping.
- Added regressions for valid preview provenance, numeric anchor tolerance, CRS mismatch, axis-order mismatch, and mismatched anchor provenance.
- Final CI run **52682555269** passed **22 tests**. PR #268 merged as `4a65b3e5c9b716f44c4840bcc08dc02887ea5a32`.

**Coordinate-operation follow-up (PR #269):** production road IR and the citywide terrain builder now share the same checksum-pinned NADCON5 CRS84 → EPSG:6344 operation. The full citywide Stage 2 road IR anchor was compared with an independent reconstruction of the exact terrain-builder operation and matched at 0.000 m (0.010 m tolerance), with identical operation description, grid-manifest SHA-256, PyProj 3.8.0, and PROJ 9.8.1. A full terrain raster/header comparison remains pending a successful USGS 3DEP DEM acquisition; repeated upstream HTTP 502 errors prevented that build. This is not claimed as a completed citywide DEM comparison.


## Pinned coordinate-operation unification (PR #269 merged)

- The citywide OSM corridor IR production build now requires checksum-verified NADCON5 grids and uses the shared AOI-aware `coordinate_transform.build_transform("OGC:CRS84")` operation used by the world pipeline. Its manifest records the exact operation description, reported accuracy, grid directory, pinned grid-manifest SHA-256, and numeric projected anchor.
- The citywide terrain builder's CRS84 anchor projection now uses that same shared operation rather than a separate default `Transformer.from_crs` selection. The numeric anchor audit passed at 0.0 m against a fresh reconstruction of the terrain builder's exact transform; the full DEM header comparison remains pending external service availability.
- Unit-test helper calls without a grid retain a clearly labeled legacy compatibility path. The production CLI requires `--grid-dir`, and the citywide OSM workflow acquires all pinned grids before building.
- No production road renderer, road surface package, or deployed site is changed by this work.


### Numeric shared-anchor verification (implementation detail)

- Production road IR and citywide terrain now both obtain the Gateway Arch preview anchor through `build_transform("OGC:CRS84", grid_dir=...)`, using the same checksum-pinned NADCON5 grid set and PyProj/PROJ versions.
- `scripts/research/validate_road_terrain_anchor_transform.py` independently reconstructs the exact transform used by the terrain builder and compares its numeric projected anchor with the road IR manifest at a 0.01 m tolerance. It also requires matching operation description, pinned grid-manifest SHA-256, PyProj version, and PROJ version.
- This anchor audit deliberately does not download or rebuild the USGS DEM. Two consecutive citywide workflow attempts encountered upstream USGS ImageServer HTTP 502 responses during source-inventory retrieval, including after bounded retries. The DEM acquisition failure is external and does not invalidate the coordinate-operation check.
- The citywide terrain builder records the same operation and grid/version provenance in its output header when a terrain build succeeds. The actual full DEM header comparison remains a later integration check; no citywide DEM output or production road renderer was changed by this work.


## 15. Spatial NoData-region and road-centerline audit (PR #270)

- Added a read-only, deterministic audit of the checked-in terrain Float32 payload. It verifies both compressed and uncompressed hashes and the header NoData count before spatial analysis.
- All 38,386 NoData pixels (13.7817% of the 512 × 544 grid) form exactly one 8-connected component. The component touches the eastern grid edge and spans columns 434–511 and rows 0–543; there are **zero interior NoData components**. Its approximate local bounds are east +718.08 m to +1,026.40 m and north −1,086.56 m to +1,082.46 m relative to the provisional Arch anchor.
- The audit sampled road preview centerlines at no more than 1.98 m spacing: 116,476 samples fell inside the terrain grid, 12,799 were outside, and 8,238 inside-grid samples landed on NoData. 123 road features have at least one such sample. Affected classes include service (52), footway (40), motorway (7), cycleway (5), steps (5), tertiary (5), secondary (3), unclassified (3), primary (2), and path (1).
- Identified examples include Front Street, North Front Street, West Trendley Avenue, and Doctor Martin Luther King Bridge. The audit retains OSM way/relation source identifiers and local hit extents for affected features. Centerline sampling is diagnostic only; it is not a buffered road-footprint area measurement.
- Interpretation: the single edge-connected mask region is consistent with a source-coverage boundary, not scattered interior raster defects. However, the exact land/water/source-coverage split has not yet been proven. Road features crossing the mask include both ordinary street classes and bridge-related features, so the missing terrain must not be filled indiscriminately.
- Next: correlate affected OSM source IDs with preserved bridge/tunnel/layer/access semantics and authoritative DEM source coverage; recover only source-backed land terrain with compatible horizontal/vertical datums. Keep water and grade-separated bridge/tunnel surfaces out of ground-terrain interpolation. No elevation data, runtime renderer, production road assets, or deployment changed by this audit.


## Full-city road/terrain conformance run (2026-12-30)

**CI:** [run 52804337787](https://github.com/aigamedev1984/STL/actions/runs/52804337787) — successful.  
**Artifact:** `stl-citywide-osm-geometry-snapshot`, ID `18263892881` (245,115,125 bytes).  
**Terrain source:** successful citywide terrain run `52685491503`.

The new offline compiler, `scripts/research/build_citywide_terrain_conformed_road_surfaces.py`, consumed the complete Stage 3 road-surface package and the validated citywide terrain raster. It clips every ground-road source triangle against the exact piecewise-planar terrain facets used by the terrain mesh, then assigns height from that same facet plus 0.30 m clearance. Every emitted triangle is checked against the terrain surface. It also verifies the road/terrain numeric anchor and requires the same pinned NADCON5 grid-manifest hash.

| Metric | Full-city result |
|---|---:|
| Source surface parts | 6,551 |
| Ground surface parts | 5,283 |
| Separate-grade surface parts | 1,268 |
| Ground source triangles | 815,403 |
| Terrain-conformed ground triangles | 4,242,181 |
| Ground source area | 23,452,206.59 m² |
| Emitted ground area | 23,400,375.24 m² |
| Omitted due to NoData | 0.00 m² |
| Omitted outside terrain grid | 51,831.36 m² |
| Area-balance error | 0.00000071 m² |
| Maximum vertical residual | 0.000 m |
| Road/terrain projected anchor delta | 0.000 m |

**Interpretation:** all ground triangles that intersect valid terrain coverage were conformed with zero measured vertical residual. There are no NoData omissions in this citywide pass. About 0.221% of source ground-road area falls outside the available terrain grid; this is a boundary-coverage issue, not a triangulation or terrain-facet mismatch. The remaining 99.779% was emitted. This small uncovered margin should be addressed as part of terrain-boundary reconciliation, not by extrapolating terrain or silently clamping coordinates.

Bridge/tunnel/other separate-grade surfaces are intentionally retained in an XY-only sidecar (1,268 parts). They are not draped to ground; independent deck/grade elevation treatment is still required.

The workflow's independent output validator re-opened both compressed assets, verified their hashes and record counts, rechecked every emitted ground triangle against the terrain grid, recomputed per-surface area and triangle accounting, and passed. The run remains research-only: no production renderer, deployed road assets, or live site changed.

## Stage 4 exit and remaining integration work

- **Passed:** full-city ground-road facet conformance, zero vertical residual, exact source/terrain frame match, area accounting, NoData accounting, asset checksums, and per-surface validation.
- **Still required:** recover or reconcile the 0.221% outside-grid boundary area; establish deck elevations for separate-grade surfaces; validate adjacent 500 m tile seams; package the resulting assets in runtime-loadable tile files; compare with the current renderer and browser-test before replacing legacy road ribbons/junctions.
- **Not required to block the broader city map:** the small boundary remainder can be handled alongside citywide terrain extent reconciliation while work proceeds on tile packaging and the rest of the city.

## Stage 5 full-city runtime package and seam audit (2026-12-31)

- CI run [52885982975](https://github.com/aigamedev1984/STL/actions/runs/52885982975) built the full 500 m runtime package as artifact 18298465212.
- 993 occupied tiles contain 4,242,181 ground triangles and 12,726,543 vertices. The largest tile contains 17,882 triangles, comfortably below the runtime's per-residency triangle budget.
- Total tile geometry is 152.10 MB compressed and 722.39 MB uncompressed. The browser still loads only nearby tiles; the package is not staged to production.
- Mainline CI run [52888225877](https://github.com/aigamedev1984/STL/actions/runs/52888225877) passed the integrated seam validator across 1,877 adjacent tile pairs and 3,636 boundary sides: zero mismatches, zero unmatched boundary length, and 0.000 m maximum vertical residual at 1 cm horizontal/vertical tolerances.
- Coverage remains fail-closed: 51,831.36 m² (approximately 0.221%) of ground-road area lies outside the current terrain grid, with 0.00 m² omitted due to NoData. Sixteen complete surface fragments across eight source corridors are omitted; partial outside-grid loss is included in the total. The package manifest correctly reports ground coverage as incomplete.
- The separate-grade sidecar contains 1,268 parts (914 bridge, 193 tunnel, 161 layer-classified). They retain XY geometry and source identity but no deck/tunnel elevation; they are not rendered as ground roads.
- PR #288's source build [52888942724](https://github.com/aigamedev1984/STL/actions/runs/52888942724) successfully acquired the expanded 885 × 1,661 USGS terrain grid at approximately 19.97 × 19.99 m spacing. The provenance records all 1,027 road tiles, a 100 m coverage margin, and an exact 0.000 m anchor match. Two terrain vertices are NoData. A subsequent full-city conformance build against this new grid must prove zero outside-grid and NoData road area before production activation.

