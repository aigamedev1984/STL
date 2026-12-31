# Production Road Surface Engineering Programme

**Status:** Stages 1–4 have working offline implementations. Stage 5 has produced and seam-validated the first full-city runtime package, but terrain coverage remains incomplete until the expanded terrain source is run through conformance and packaging. No replacement road mesh is deployed.  
**Current road programme stage:** Stage 5 — Citywide offline compilation, tiling, and validation\n**Target repository:** `aigamedev1984/STL`  
**Production baseline:** Existing citywide OSM road network, 500 m road tiles, topology sidecars, citywide terrain package, and independent road-tile streaming  
**Primary objective:** Replace overlapping road ribbons and unreliable junction overlays with a geographically faithful, terrain-conforming road-surface system suitable for citywide production use.

## 1. Executive decision

Build a **grade-aware, unified road-corridor surface compiler**. Preserve the source road network as authoritative semantic/topological data, but derive a separate render surface:

1. Construct width-aware corridor polygons from OSM centerlines.
2. Partition corridors by compatible vertical connectivity (ground, bridge, tunnel, explicit layer/level).
3. Resolve compatible at-grade overlaps using robust polygon operations.
4. Produce valid polygon boundaries and constrained triangulations.
5. Conform the resulting mesh to the same terrain surface used by the terrain renderer.
6. Partition the compiled result into deterministic 500 m runtime tiles.
7. Keep logical roads, junctions, access rules, and source identities independent from render mesh topology.

This is not a proposal to merge OSM ways semantically. A surface union must never erase road identity, connectivity, directionality, access, turn restrictions, or grade separation.

### Why this is the selected direction

The current approach renders independently generated road ribbons and attempts to cover their intersections with separately generated junction polygons. This leaves the original ribbons underneath, permits coplanar/near-coplanar overlap, and gives junction triangles a different terrain interpolation path. A convex hull can also cover land that is not actually road surface.

The new pipeline must make a road junction part of the road surface itself. It must not rely on circular caps, render-order tricks, polygon offsets, or address-specific patches.

## 2. Non-negotiable invariants

- Preserve every source OSM road way and its stable identity.
- Preserve original node IDs, ordered node sequences, and shared-node connectivity.
- Preserve road class, width evidence, access, one-way, bridge, tunnel, layer, and other supported semantic tags.
- Never merge roads across grade-separated crossings or incompatible vertical levels.
- Do not move centerlines to make meshes look cleaner.
- Preserve street placement, routes, intersections, curves, block layout, and citywide coverage. Do not reduce geographic fidelity to improve frame rate.
- Use one authoritative terrain-surface sampling/intersection implementation for terrain and road conformance.
- Preserve the existing 500 m tile streaming architecture and independent tile load/unload behavior.
- Keep source data, semantic/topology data, and derived render geometry separate, versioned, hashed, and reproducible.
- All external source data remains a build-time input. The deployed game must not depend on live provider APIs.
- Do not deploy an unvalidated replacement or silently fall back to old geometry on a failed production build.
- Do not treat visual road widths as surveyed measurements; record width source/default and uncertainty.
- No new runtime dependency without a demonstrated need and approval through the repository's normal dependency review.

## 3. Programme stages and gates

### Stage 0 — Baseline, defect reproduction, and observability

**Purpose:** Establish exactly what is deployed and make the defects measurable before changing geometry.

Work:
- Audit the current `main` renderer, road tile loader, road compiler, validators, source manifests, and recent junction/cap changes.
- Identify the exact code path for road ribbon generation, junction rendering, terrain interpolation, vertical offsets, tile clipping, and tile lifecycle.
- Reproduce the known problem areas, including 7336 Hampshire Dr, plus additional representative intersections selected from the citywide OSM network.
- Capture deterministic test fixtures for a straight road, curved road, T-junction, four-way junction, acute-angle junction, offset/skewed junction, cul-de-sac, tile-edge junction, bridge crossing, tunnel, and road over/under crossing.
- Add debug metrics/visualization for road surface count, junction count, duplicate/overlapping triangles, terrain residual, tile ownership, and grade group.
- Record baseline load time, tile build time, memory, draw calls, frame-time percentiles, and hitch behavior on the current browser build.

**Deliverables:** Architecture inventory; reproducible fixtures; baseline performance report; defect taxonomy; automated regression tests for current known failures.

**Exit gate:**
- Known defects reproduce deterministically in fixtures.
- Road/terrain sampling functions and vertical-clearance policy are identified unambiguously.
- Baseline metrics are recorded on the same representative camera paths used for final comparison.

### Stage 1 — Geometry research spike and algorithm selection

**Purpose:** Select robust, maintainable geometry primitives rather than committing prematurely to a fragile triangulation implementation.

Compare:
- Polygon offset/buffering strategies for road corridors and controlled joins.
- Polygon union and validity repair behavior for acute angles, narrow medians, self-crossings, and nearly coincident edges.
- Constrained triangulation options that preserve outer boundaries and holes.
- Precision models/snap tolerances appropriate for projected metre coordinates.
- Tile-boundary clipping and deterministic ownership behavior.
- Offline versus runtime terrain conformance.

Candidate implementation options may include the repository's existing Shapely/GEOS toolchain and a constrained triangulation library. Pin and verify exact versions and licenses before adoption. Do not assume unconstrained Delaunay triangulation followed by triangle filtering is adequate; it can fail to preserve concave boundaries and holes.

**Deliverables:** Small benchmark harness; representative input corpus; comparison report; chosen algorithm and dependency decision; documented numeric precision policy.

**Exit gate:**
- Every fixture produces valid, non-self-intersecting polygons.
- Triangulation covers the intended polygon without gaps, exterior triangles, or invalid holes.
- Results are deterministic across repeated builds.
- Geometry operations have bounded time and memory on dense city intersections.
- License and dependency checks pass.

### Stage 2 — Canonical corridor and grade-aware topology model

**Purpose:** Separate logical road topology from the renderable surface graph.

Work:
- Define a versioned intermediate representation for road corridors, endpoint arms, junction candidates, vertical/grade groups, and source provenance.
- Derive corridor boundaries from centerlines and width evidence with controlled miter limits and bevel fallback.
- Handle endpoints, bends, loops, short segments, multipart ways, and tile-crossing ways explicitly.
- Classify potential junctions using shared OSM node identity and grade metadata, not XY proximity alone.
- Distinguish an at-grade connection, a grade-separated crossing, a bridge/tunnel transition, and an ambiguous case.
- Preserve source-way-to-surface mappings so picking, future routing, debug inspection, and semantic queries remain possible.
- Keep uncertain grade cases separate rather than joining them speculatively.

**Deliverables:** Versioned corridor IR schema; deterministic corridor builder; grade-aware connectivity classifier; tests and validator.

**Exit gate:**
- Every source way remains represented and traceable.
- Shared-node connectivity is preserved exactly.
- No grade-separated crossing is classified as an at-grade junction in the fixture suite.
- Ambiguous topology is reported, not silently merged.
- Corridor boundaries remain within the documented geometric tolerance of their centerlines and width rules.

### Stage 3 — Unified road-surface construction

**Status:** The citywide corridor/union/constrained-triangulation compiler is integrated into the offline export workflow. The full-city build generated 5,283 ground surfaces and 1,268 separate-grade parts; 10 ambiguous same-grade overlap regions are locally quarantined rather than filled or allowed to overlap. The full runtime package contains 4,242,181 ground triangles. Stage 3 geometry is complete for the current source snapshot, subject to the terrain-coverage omissions recorded under Stages 4 and 5. See `research/ROAD_SURFACE_STAGE_3_UNIFIED_SURFACES.md` and `research/ROAD_SURFACE_STAGE_3_CITYWIDE_SAMPLE.md`.

**Purpose:** Remove the ribbon-under-junction architecture.

Work:
- Perform robust polygon union only among compatible at-grade corridors.
- Construct junction boundaries from actual corridor geometry; do not use convex hulls as a substitute for road union.
- Preserve legitimate holes, islands/medians where represented, and non-road spaces.
- Repair only well-understood numeric defects; quarantine irrecoverable geometries with diagnostics.
- Generate one non-overlapping surface per connected compatible road-surface component.
- Keep original road IDs and topology as sidecar attributes/mappings.
- Generate constrained triangulations that honor component boundaries and holes.
- Remove legacy junction caps/overlays from the production render path once parity is demonstrated.

**Deliverables:** Unified surface compiler; component/way mapping; geometry diagnostics; validated triangulated surface package.

**Exit gate:**
- No unintended positive-area overlap exists between same-grade road surface components.
- No triangle lies outside its source surface polygon beyond numeric tolerance.
- No holes or non-road gaps are filled unintentionally.
- Junctions have no circular cap artifacts.
- Source road identity and connectivity remain fully recoverable.
- Acute, skewed, and dense intersections pass fixtures.

### Stage 4 — Terrain-conforming mesh integration

**Purpose:** Restore and guarantee road-to-terrain anchoring.

**Status:** Exact terrain-facet clipping, area accounting, NoData handling, and EPSG:6344 anchor validation are implemented. On the first full-city build, maximum vertical residual was 0.000 m and NoData road omission was 0.00 m²; 51,831.36 m² (0.221%) was omitted because the old terrain grid did not extend far enough. PR #288 successfully acquired a larger 885 × 1,661 terrain grid covering all 1,027 road tiles plus 100 m, at approximately 20 m spacing. A full-city conformance rebuild against that new grid is still required to close the stage.

Work:
- Establish a single shared terrain sampling/conformance contract with the terrain renderer.
- Prefer exact intersection/subdivision against the actual terrain triangle mesh. If a sampled approach is retained, prove that all generated road triangles are sufficiently subdivided and that interpolation matches the terrain renderer exactly.
- Insert vertices at terrain triangle boundaries where required so a road triangle never interpolates across incompatible terrain facets.
- Apply one consistent documented clearance policy to road surfaces; avoid independent junction offsets.
- Preserve bridge deck elevation and tunnel semantics; do not drape bridge decks onto ground terrain.
- Test steep slopes, ridges, valleys, terrain tile boundaries, and road/terrain tile boundaries.
- Record maximum and percentile vertical residuals against the authoritative terrain surface.

**Deliverables:** Shared terrain-conformance API/contract; conforming mesh builder; residual validator; slope and seam test suite.

**Exit gate:**
- Ground-road mesh conforms to the rendered terrain surface within the agreed numeric tolerance (initial target: <= 0.05 m residual, excluding the single documented clearance offset; tighten if source precision supports it).
- No visible floating or buried road edges on representative slopes.
- No terrain cracks or road seams at tile boundaries.
- Bridge/tunnel behavior remains distinct and correct.
- Terrain and road renderers use the same interpolation definition, not merely similar formulas.

### Stage 5 — Citywide offline compilation, tiling, and validation

**Purpose:** Produce a complete, reproducible citywide asset package.

**Status:** First full-city package built successfully in CI run [52888225877](https://github.com/aigamedev1984/STL/actions/runs/52888225877): 993 tiles, 4,242,181 triangles, 12,726,543 vertices. Automated seam validation passed all 1,877 adjacent tile pairs with zero mismatches and 0.000 m maximum boundary residual. The package correctly remains fail-closed because it was built against the old terrain extent. PR #288 now makes the geometry workflow consume the exact source-workflow artifact (OSM and terrain from the same run); the next full-city build must demonstrate complete ground coverage before Stage 5 exits.

Work:
- Compile all road surfaces from one pinned OSM snapshot and pinned configuration.
- Use deterministic tile ownership and sufficient neighbor context for corridor unions and junctions crossing tile boundaries.
- Clip or partition geometry without cracks, overlaps, duplicate surfaces, or missing fragments.
- Preserve the existing 500 m tile index and independent tile streaming contract.
- Store source hashes, compiler version, schema version, algorithm parameters, width provenance, grade classification, and validation summaries.
- Generate package-wide reports for coverage, quarantined geometry, invalid polygons, component counts, triangle counts, overlaps, terrain residuals, and tile seams.
- Validate that every source way maps to one or more compiled surface components or has an explicit documented exclusion/quarantine reason.

**Deliverables:** Versioned citywide road-surface package; compiler/validator; reproducibility report; provenance manifest; migration/rollback instructions.

**Exit gate:**
- Two clean builds from identical inputs produce identical normalized geometry and hashes.
- Every source way is accounted for.
- All package validators pass.
- No unexplained missing road segments or tile-edge discontinuities.
- No overlap/terrain residual exceptions exceed approved thresholds without an explicit quarantine record.

### Stage 6 — Runtime integration and performance hardening

**Purpose:** Integrate the new assets without regressing streaming or browser performance.

**Status:** A versioned runtime tile loader/streamer exists, but the new road-surface package is not yet activated. Activation is blocked on Stage 5 coverage completion and separate-grade bridge/tunnel elevation handling. The earlier user-reported loading slowdown is being addressed separately through streamed citywide terrain chunks; see the runtime performance work in PR #289.

Work:
- Add versioned asset loading with manifest/schema/hash checks.
- Retain independent tile load/unload and avoid rebuilding unrelated visible tiles.
- Avoid runtime polygon union or triangulation.
- Keep geometry/material batching sensible without merging incompatible surfaces.
- Handle tile transitions without duplicate draw or transient holes.
- Measure memory, geometry count, draw calls, CPU build time, GPU time, frame-time percentiles, and load hitches.
- Compare against Stage 0 using identical camera paths and hardware/browser settings.
- Preserve existing terrain/building/road asset deployment safeguards.

**Deliverables:** Runtime integration; compatibility checks; performance report; failure-safe deployment pipeline.

**Exit gate:**
- No correctness regression in address navigation, terrain, buildings, or road streaming.
- No new visible tile pop, duplicate rendering, or seam during tile load/unload.
- No material performance regression against baseline; loading hitches remain at or better than the currently improved behavior.
- Production package validation fails closed if the new package is missing, stale, or incompatible.

### Stage 7 — Citywide visual QA and user verification

**Purpose:** Verify the actual rendered result beyond synthetic tests.

Test areas:
- Previously reported overlap location: 7336 Hampshire Dr.
- Multiple residential neighborhoods.
- Dense urban intersections and downtown grids.
- Curved streets, diagonal streets, irregular intersections, and cul-de-sacs.
- Steep terrain and road cuts.
- Bridges, tunnels, and grade-separated crossings.
- Tile boundaries and long-distance camera movement.

Review:
- Road placement and intersection geometry against the source map and recognizable local geography.
- Road edges against terrain, including both sides of the road.
- Residual overlap, circular patches, holes, floating, buried geometry, and z-fighting.
- Streaming hitches and distant tile transitions.

**Deliverables:** QA atlas; issue list with reproducible locations; visual comparison captures; user verification checklist; final sign-off report.

**Exit gate:**
- No known critical road overlap or terrain-anchoring defect remains.
- Representative citywide areas pass.
- The user confirms the previously reported location and broader visual behavior are corrected.

### Stage 8 — Production release and maintenance

**Purpose:** Make the new system the supported production baseline.

Work:
- Merge only after all automated gates and QA sign-off pass.
- Build and deploy a complete immutable road package with its matching manifest.
- Retain the prior known-good package for rollback.
- Update architecture documentation, source provenance, operational runbooks, and `STATUS.md`.
- Add scheduled or manually triggered data refresh as a separate operation from ordinary Pages deployment.
- Define compiler/schema migration policy and package compatibility checks.
- Monitor future source refreshes for topology/geometry changes before promotion.

**Deliverables:** Production release; rollback package; updated documentation; maintenance runbook; release evidence.

**Exit gate:**
- Deployed package hash matches the validated package.
- Browser smoke tests pass on the deployed site.
- Rollback procedure is documented and verified.
- Production status and known limitations are accurately recorded.

## 4. Required automated quality suite

The final pipeline must include, at minimum:

### Geometry validity
- No NaN/infinite coordinates.
- No self-intersecting surface rings.
- Valid polygon winding and hole relationships.
- No unintended zero-area or sliver components below a documented threshold.
- Triangles cover the intended surface and remain inside its boundaries.

### Overlap and coverage
- Same-grade road surface components have no unintended positive-area overlap.
- Intersections have no gaps between connected corridors.
- No circular cap geometry is generated.
- Every source way is accounted for in the surface mapping.
- Road surface area and width remain within expected bounds.

### Topology and grade separation
- Shared source node identities are preserved.
- Bridges, tunnels, and different layers remain separate.
- At-grade junction connectivity matches source topology.
- Proximity alone never creates a logical connection.

### Terrain conformance
- Ground road vertices and triangle interiors agree with the authoritative terrain surface plus one clearance offset.
- Road edges are tested, not just centerlines.
- Steep slopes and terrain triangle boundaries are covered.
- Terrain tile seams and road tile seams are tested together.

### Determinism and tiling
- Stable IDs and deterministic output.
- Stable geometry at tile boundaries.
- No duplicate ownership or missing fragments.
- Identical inputs/configuration yield identical normalized output and hashes.

### Runtime and performance
- No runtime Boolean operations or triangulation.
- No full-network rebuild on an individual tile load.
- Memory and draw-call budgets recorded.
- Frame-time and tile-load comparisons use repeatable camera paths.
- No regression to the existing improved distant-asset loading behavior.

## 5. Data contracts and package versioning

Keep three distinct products:

1. **Source network:** OSM ways, nodes, tags, source snapshot, license, and provenance.
2. **Semantic/topology graph:** road identity, connectivity, directionality, access, grade classification, and way-to-surface mapping.
3. **Render surface package:** derived corridor unions, junction boundaries, triangulated meshes, terrain-conformance metadata, and tile ownership.

The render package must declare its source hashes, compiler build, schema, coordinate reference system, local anchor, tile size, width policy, precision policy, terrain package hash, clearance policy, and validation results.

A new render package must not be paired with an incompatible terrain package. If terrain or anchor changes, the road surface package must be rebuilt or explicitly revalidated.

## 6. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Polygon union changes intended road coverage | Fixture suite, source centerline buffers, area/width bounds, visual diffs |
| Acute junctions create unstable/sliver polygons | Precision model, robust predicates, controlled bevels, quarantine diagnostics |
| Grade tags are incomplete or ambiguous | Conservative grouping; never infer connection from XY proximity alone |
| Triangulation violates boundaries | Constrained triangulation and per-triangle coverage validator |
| Terrain interpolation differs from renderer | Shared sampling contract and terrain-triangle conformance |
| Tile seams appear after union/clipping | Neighbor-context compilation, deterministic ownership, cross-tile validators |
| Offline compiler cost grows citywide | Profile early; spatial indexing; bounded per-tile work; cache stable intermediates |
| New geometry increases GPU cost | Batch by compatible material/tile; measure before optimizing; do not reduce geographic fidelity |
| Dependency/license risk | Pin versions, review licenses, keep compiler dependencies offline-only |
| New package fails in production | Fail-closed validation, immutable prior package, documented rollback |

## 7. Explicit non-goals

- Replacing the OSM street network or changing street geography to make geometry easier.
- Introducing a runtime physics engine or ECS for this problem.
- Performing polygon union/triangulation in the browser.
- Hiding defects with circular caps, polygon offsets, depth tricks, or address-specific patches.
- Merging bridge/tunnel crossings into ground intersections.
- Replacing the terrain system.
- Trading street fidelity for frame rate.
- Depending on live external mapping APIs at runtime.

## 8. Execution order and release policy

Stages are sequential where they establish correctness, but documentation, test fixture preparation, and performance instrumentation can proceed in parallel.

No production runtime change is released until Stages 0–6 pass. Stage 7 requires browser verification at the known defect location and representative city areas. Stage 8 promotes the exact validated package and retains rollback.

The implementation should be delivered in coherent pull requests, each with tests and evidence. Avoid one enormous change that mixes algorithm research, data migration, renderer replacement, and deployment.

## 9. Definition of done

The road system is production-ready only when:

- The source street network remains geographically faithful and fully traceable.
- Genuine intersections are continuous unified surfaces, without stacked road ribbons or circular overlays.
- Ground roads conform to the exact rendered terrain surface.
- Grade-separated roads remain separate.
- Citywide tiles have no unexplained gaps, overlaps, or seams.
- Deterministic offline builds and all validators pass.
- Runtime streaming remains independent and at least as smooth as the current improved version.
- The deployed package is hash-verified, documented, and rollback-capable.
- The known user-reported defect location and representative citywide areas pass visual QA.
