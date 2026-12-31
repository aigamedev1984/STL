# Architecture Decision Register

This register separates promoter-approved product decisions from technical hypotheses that still require evidence. Update it whenever a decision changes.

## Approved decisions

### D-001 — Product scope
**Decision:** v1 is a Saint Louis 3D explorer: walk, fly, orbit landmarks, change time of day, and take a guided cinematic tour.  
**Reason:** establish a polished, bounded foundation while leaving clean extension points.  
**Status:** Approved by project owner.

### D-002 — World scale and origin
**Decision:** 1 world unit = 1 metre. Origin is the ground-level midpoint between the Gateway Arch legs.  
**Status:** Approved by project owner.

### D-003 — Visual direction
**Decision:** clean stylized realism, emphasizing geographic accuracy, recognizable silhouettes, lighting, materials, and environmental composition rather than claiming photorealism.  
**Status:** Approved by project owner.

### D-004 — Hosting
**Decision:** GitHub Pages for production and Cloudflare Pages for pull-request previews, subject to free-tier and deployment validation.  
**Status:** Approved direction; technical validation pending.

### D-005 — Geographic sources
**Decision:** OpenStreetMap primary for suitable vector data; Overture Maps secondary; USGS 3DEP for terrain/elevation/lidar; City and County open data as supplements.  
**Status:** Approved source priority; source-by-source license and coverage checks pending.

### D-006 — Geographic expansion
**Decision:** Expand outward in gated geographic rings. Ring 5 (County-scale expansion) is a stretch goal, not a promise for the initial release.  
**Status:** Approved by project owner.

### D-007 — Performance goals
**Decision:** target 60 FPS at 1080p on a representative midrange laptop at Medium and at least 30 FPS on representative integrated graphics at Low.  
**Status:** Approved as goals; representative test hardware and acceptance methodology must be established.

## Technical decisions still open

### T-001 — Horizontal CRS
**Provisional source CRS:** EPSG:6344 (NAD83(2011) / UTM zone 15N), metre units. The live USGS WESM record for project MO_Saint_Louis_Lidar_2017_B17 / work unit MO_StLouis_2017 reports horiz_crs=6344 for the downtown-intersecting work unit.  
**Source CRS confirmed for all four AOI tiles:** each original LAS 1.4 WKT record 2112 explicitly contains EPSG:6344; WESM and VPC tile WKT agree. Each LAS header's point count, file size, and projected bounds match the VPC record. **Service metadata discrepancy:** the MSDIS ImageServer REST properties still expose WKID/EPSG:26915. Treat the original LAS/VPC/WESM CRS as authoritative for this source. Independent control/check-point accuracy and valid-return checks remain before final data-bake approval. See RESEARCH_AUDIT.md.  
**Status:** EPSG:6344 supported by WESM; original file headers, independent control points, transformation accuracy, and local-origin checks pending.

### T-002 — Vertical datum
**Confirmed for all four AOI tiles:** EPSG:5703 (NAVD88 height) appears in each original LAS WKT, with vertical CRS name “NAVD88 height - US Geoid Model of 2012 B” (GEOID12B); WESM and VPC metadata agree. Retain the geoid model explicitly in all transformations. The official 2017 project accuracy report reports DEM NVA RMSEz 0.037 m, VVA RMSEz 0.044 m, VVA 95th-percentile 0.080 m, and NVA 95% confidence 0.072 m; these meet the stated project limits. The report is project-wide and provides no numeric horizontal accuracy statistic. An independent 35-point NVA DEM sample returned RMSEz 0.04349 m (mean bias -0.01887 m), close to the official 0.037 m result and within the 0.10 m limit. The sample responses use Esri WKID 102384 (NAD83(2011)/UTM15N), consistent with EPSG:6344; the service REST metadata still exposes WKID 26915. The older 2012 work unit is reported by WESM as vertical Unknown/GEOID09, conflicting with an OpenTopography Geoid03 catalog record; do not use it until source files and metadata are reconciled.  
**Validation required:** inspect vertical CRS metadata for every elevation/height source. Never combine ellipsoidal and orthometric heights, or different geoid models, without an explicit documented transformation.

### T-003 — Spatial tile representation
**Candidates:** OGC 3D Tiles with glTF content; custom lightweight versioned tiles; potentially a clearly bounded hybrid.  
**Validation required:** benchmark size, request count, parse/decode cost, memory, rendering cost, LOD, metadata queries, toolchain maturity, and maintainability.

### T-004 — Tile dimensions and hierarchy
**Candidates:** 256 m, 512 m, and hierarchical subdivision.  
**Validation required:** test dense downtown, riverfront, and open-space content; measure request overhead, culling granularity, streaming churn, and memory.

### T-005 — Terrain representation and sampling
**Candidates:** tiled mesh/heightfield strategies at multiple levels of detail.  
**Validation required:** actual USGS coverage, quality level, vertical accuracy, source resolution, shoreline behavior, file size, and visual inspection.

### T-006 — Building height strategy
**Candidate priority:** lidar-derived measurement with verified source classes/ground model; Overture/OSM source-tagged heights with feature-level provenance and verified units; local assessor attributes only if units, method, accuracy, and redistribution rights are verified; floor-count-derived estimates; building-type/neighborhood estimates.  
**Validation required:** compare against known surveyed/published heights and lidar where available; carry provenance and confidence per building.

### T-007 — Preview hosting
**Current proposal:** Cloudflare Pages.  
**Validation required:** deploy a pull-request preview, verify asset paths, caching, CORS, file-count and per-asset limits, and teardown/retention behavior.

### T-008 — Automated test stack
**Candidates:** a maintained TypeScript unit-test runner and Playwright for browser automation.  
**Validation required:** maintenance, license, browser support, deterministic CI, setup complexity, and report artifacts.

### T-009 — City Assessor building layer
**Finding:** the public Assessor Buildings layer exposes polygon geometry and BLDGHEIGHT/EAVEHEIGHT/ROOFFORM/BASEELEV fields, but the REST schema does not specify units, measurement method, or accuracy; it also reports HasZ=false. The City's Mapping Division terms prohibit sale/redistribution without written permission.
**Decision:** do not include this layer or derivatives in public runtime data unless written permission or an applicable redistribution license is obtained. Internal QA use is also subject to the applicable terms.
**Status:** Excluded from public build pending permission and technical metadata.

## Decision policy
A technical choice is not locked merely because it appears in this register. Mark it **Approved** only after its validation criteria are met and the rationale/alternatives are recorded. Keep a dated change history for reversals.


## Overture Buildings — AOI evidence (2026-12-28)
- Pin release `2026-12-16.0`, schema `v2.1.0`, official client `2.2.0`; collection declares ODbL-1.0.
- Use the STAC-indexed client for AOI-only reads. Fail closed on STAC index warnings.
- Overture is accepted as a mixed-source footprint/semantic/part/provenance layer, not a complete height source: explicit parent heights cover 32.037% of 437 buildings in the Stage 1 bbox.
- The Gateway Arch is matched to OSM relation `r12813920@11`, 192 m height, approximately 74.4 m × 187.6 m bbox, and 32 linked parts. Ignore its 63-floor tag.
- Reject the 0.027 m Microsoft ML height and quarantine the 13 m roof-height / 8.5 m parent-height conflict.
- Full evidence: `research/results/overture-2026-12-16-arch-downtown-summary.json` and the associated 30-day workflow artifact.


## Coordinate reference system — evidence-based lock (2026-12-28)
- Project horizontal CRS: EPSG:6344, NAD83(2011) / UTM zone 15N, metres.
- 2017 lidar vertical reference: EPSG:5703 / NAVD88 height with GEOID12B.
- Evidence: all four original LAZ LAS 1.4 headers, VPC snapshot, checkpoint PRJ metadata, and ImageServer sample responses (Esri WKID 102384).
- The ImageServer REST service metadata advertises WKID 26915; this remains a recorded service metadata inconsistency. Never relabel the original data from that field.
- Exact project-origin coordinates at the Gateway Arch ground-level midpoint remain to be independently established during lidar/geometric QA.


## LiDAR research reader
- For the Stage 1 point-inventory experiment, use `laspy 2.7.0` with `lazrs 0.8.2` and `pyproj 3.8.0` in a separate research-only requirements file. The official laspy docs describe LAS 1.2–1.4 support and chunked reads; lazrs is the LAZ backend; pyproj is required for compound CRS parsing. This avoids introducing PDAL and its system-level toolchain for a simple inventory.
- This does not select the production geospatial processing stack. Reassess PDAL and other tools for filtering, ground models, surface generation, and reproducible baking after the initial point-cloud inspection.

- Dependency compatibility was confirmed from the actual resolver: laspy 2.7.0 requires lazrs `>=0.8.0,<0.9.0`; pin lazrs 0.8.2 and validate installation/imports in PR CI.


## Gateway Arch geometry and height handling — 2026-12-28
- **Decision:** exclude the Gateway Arch parent and all 32 linked building_part records from generic building-footprint roof-height extraction. Treat the Arch as a bespoke hero landmark with its own geometry/height validation pipeline.
- **Evidence:** the Arch's Overture parts are vertically segmented; several have non-zero min_height and roof:height attributes, and some 2D plan polygons overlap. Four of 32 parts produced class-1 candidate p95 heights below 1 m despite source heights of 82.5–122.5 m. The current OSM versions of all 32 part source records exactly match the Overture source versions, so the discrepancy is not explained by stale Overture records.
- **Rationale:** generic footprint containment plus local-ground subtraction assumes a conventional building footprint. It can select ground/vegetation below an elevated structural segment and cannot reconstruct the Arch's continuous catenary form. Do not shift candidate heights or reinterpret source values to force agreement.
- **Future path:** use authoritative published dimensions and independently validated geospatial control to build/validate the Arch's parametric or surveyed hero geometry; retain Overture/OSM part geometry as a provenance-bearing reference only.
- **Scope:** this is a data-processing exclusion, not a decision to omit the Arch from the game. The Arch remains the central landmark and world-origin reference.


## Building coverage and overlap reconciliation — 2026-12-28
- **Decision:** OSM is the primary building/building-part coverage source; Overture Buildings/BuildingPart is secondary for geometry, semantics, explicit attributes, and reconciliation. Overture is not an exhaustive substitute for current OSM coverage.
- **Evidence:** the pinned Overture release 2026-12-16.0 omits pre-release OSM parent way 1349287640 from source records and omits the pre-release Hilton West Tower building-part way 481119267. The latter is not represented by an Overture building_part. The named hotel parent polygon overlaps about 78% of the part's plan area; the union of all Overture parent-building polygons covers 99.998%, but this union includes a separate parking-garage polygon and does not encode the West Tower as a 69 m vertical part. The hotel parent itself has only 8.23 m height, not the tower's 69 m. The former is a nested overlap with a different 87 m/28-level Overture tower polygon, not an exact duplicate.
- **Reconciliation rule:** preserve per-feature OSM/Overture source IDs, versions, timestamps, tags, geometry, and vertical attributes. Do not deduplicate overlapping polygons by centroid or area overlap alone. Distinguish parent building, podium, tower, and building_part semantics; use explicit relations/part tags and independent geometry evidence before merging.
- **Height rule:** never transfer a parent-building height to a child tower/part or infer that a broad parent footprint represents every vertical component. Missing Overture parts may be supplied by OSM only with the correct ODbL attribution and downstream database-license review.
- **Scope:** this governs data acquisition/conflation and does not lock the final runtime schema or tile format.


## T-010 — Engine-neutral world dataset contract
**Decision:** use a versioned, renderer-independent dataset envelope with local [east, north, up] metre coordinates, stable feature IDs, provenance, and explicit building-height quality metadata. Keep source CRS and per-source vertical reference in provenance.  
**Rationale:** geographic truth must not depend on Three.js, and missing height values must remain explicit rather than becoming fabricated geometry.  
**Origin gate:** the Gateway Arch ground-level midpoint is the approved anchor, but exact EPSG:6344 coordinates/elevation are unresolved. No placeholder coordinates may be used.  
**Status:** contract v1.0.0 implemented with a standard-library validator; topology, transformation, tile, and runtime contracts remain open.


### T-011 — Coordinate transformation contract
**Decision:** use a dedicated Python/pyproj preprocessing boundary for horizontal source-CRS conversion to EPSG:6344 and local-origin subtraction. Enforce longitude/latitude ordering for geographic inputs, record the selected operation and its reported accuracy, and reject ballpark-only operations. Require a resolved evidence-backed origin and exact vertical-reference agreement; the first implementation performs no vertical datum conversion.  
**Rationale:** axis swaps, silent unit assumptions, and mixed vertical datums can produce plausible but materially displaced city geometry. A strict fail-closed transform is safer than silently producing local coordinates.  
**Status:** implementation and regression tests added; origin resolution and independent validation of any vertical operation remain open.


### T-012 — Deterministic tile ownership contract
**Decision:** define a renderer- and payload-format-neutral tile manifest on a global EPSG:6344 metre grid. Use half-open tile bounds and floor-based indices; each stable feature ID has exactly one owner derived from a versioned representative-point anchor. Preserve cross-tile fragments as non-owning references. Bind every manifest to a pinned source snapshot and canonical feature-ID-set hash.  
**Rationale:** deterministic ownership prevents duplicate/missing features at tile seams and supports repeatable builds without selecting a renderer or payload format.  
**Status:** manifest validator and tests added; grid tile size, hierarchy, payload format, and runtime streaming remain open.


### T-013 — Geometry transformation and origin metadata
**Decision:** extend the pyproj preprocessing boundary to vector-transform supported 3D geometry collections while preserving nesting and metadata. A resolved dataset origin must explicitly declare EPSG:6344 horizontal CRS, vertical CRS identifier, finite coordinates, and evidence; validate these requirements in both schema and transformation code.  
**Rationale:** coordinate conversion must operate consistently over complete features, not only isolated points, and the origin's vertical reference must be explicit before any height offset.  
**Status:** implementation and regression tests added; vertical datum conversion and geometry topology repair remain separate gated work.


### T-014 — Reproducible bake identity and production gate
**Decision:** require a canonical, content-addressed bake manifest covering every source snapshot, license, dataset checksum, coordinate operation, resolved local origin/evidence, tile manifest, bake setting, and output checksum. Reject production bake manifests with unresolved origins or ballpark coordinate operations.  
**Rationale:** reproducibility and source lineage must survive rebuilds and future pipeline changes; an unresolved coordinate anchor must not leak into production assets.  
**Status:** standard-library validator and tests added; actual geometry baking and release hosting remain subsequent work.


### T-015 — Deterministic owner-tile geometry bake baseline
**Decision:** implement a renderer-neutral JSON owner-tile baker using Shapely/GEOS representative-point methods and the existing global tile ownership contract. Preserve complete feature geometries in the canonical owner tile for the first baseline; do not silently clip geometry or invent seam fragments.  
**Rationale:** establish reproducible feature-to-tile packaging and payload checksum verification before introducing geometry clipping, LOD, or renderer-specific formats.  
**Status:** implementation and regression tests added; output remains research-only and is not a production streaming format.


### T-016 — Reproducible bake integration
**Decision:** bind the deterministic owner-tile bake to explicit source snapshot/license/checksum and coordinate-operation/version records; emit a canonical build identity and verify output bytes.
**Rationale:** the tile package must be reproducible and auditable from the source records and transformation decisions that created it.
**Status:** implementation and regression tests added; geometry clipping, LOD, and runtime streaming remain future work.


### T-017 — Geometry clipping and seam validation primitive
**Decision:** isolate 3D geometry clipping from canonical feature ownership. Clip geometry to tile rectangles with interpolated Z, discard lower-dimensional boundary-only contacts, and require partition QA to prove complete source coverage with no positive-dimensional overlaps.
**Rationale:** geometry fragments must meet exactly at tile seams without gaps, duplicate surface area, or lost vertical coordinates.
**Status:** research primitive and tests added; tile payload integration and runtime neighbor references remain open.



### T-018 — Tile fragment payload contract
**Decision:** separate canonical feature metadata from geometry fragments. Feature metadata is emitted only in the canonical owner tile; each intersected tile stores a deterministic fragment record referencing that owner.
**Rationale:** allow geometry to be streamed by tile without duplicating semantic feature records or losing global feature identity.
**Status:** contract validator and tests added. Production baker integration remains a separate gated change.


### T-019 — Integrate fragment payloads into deterministic baking
**Decision:** migrate tile payloads to v1.1.0 with one canonical metadata owner and per-tile geometry fragments, while preserving stable feature identity and source-backed partition validation.
**Rationale:** allow roads and buildings to stream only the geometry intersecting requested tiles without duplicating semantic records.
**Status:** implementation and integration tests added; merge gated on full spatial CI.



### T-020 — Deterministic geometry LOD preparation
**Decision:** simplify complete source feature geometry before clipping into tiles; validate topology, geometry type, 3D preservation, and Hausdorff error against declared horizontal tolerances.
**Rationale:** independently simplified tile fragments can diverge at seams; whole-feature simplification guarantees adjacent tiles derive from the same LOD geometry.
**Status:** standalone deterministic primitive and tests added; payload integration and visual/performance calibration remain open.


### T-021 — Integrate whole-feature LODs into tile fragments
**Decision:** each tile fragment carries all declared LOD geometries derived from whole-feature simplification before clipping.
**Rationale:** preserve exact shared seam construction while allowing future runtime LOD selection.
**Status:** implementation and validation tests added; payload cost and visual calibration remain open.


### T-022 — Deterministic tile spatial lookup
**Decision:** derive neighbor relationships and AABB/point lookup from canonical integer tile coordinates and half-open grid bounds.
**Rationale:** streaming should resolve tile adjacency and spatial queries without scanning every payload or inferring missing cells.
**Status:** standalone tested primitive; bake artifact and runtime integration remain open.


### T-023 — Include spatial lookup in reproducible bake outputs
**Decision:** emit the deterministic tile spatial index as a checksum-verified bake output and report raw/gzip tile sizes plus per-LOD geometry byte totals.
**Rationale:** streaming metadata must be versioned and reproducible alongside the geometry it indexes; payload optimization needs measured baselines.
**Status:** implemented in the research baker; runtime fetch/cache profiling remains open.


### T-024 — Separate tile residency planning from streaming execution
**Decision:** implement a pure deterministic planner that outputs desired/load/evict tile IDs, while keeping I/O and renderer lifecycle outside the policy.
**Rationale:** deterministic selection can be tested independently from browser scheduling, network behavior, and GPU resource ownership.
**Status:** planner and unit tests implemented; runtime execution remains future work.


### T-025 — Deterministic byte-budgeted resource cache planning
**Decision:** keep resource-cache admission as a pure engine-neutral policy. Apply a byte budget to caller-supplied resident-memory estimates; reserve capacity for in-flight work; prioritize pinned resources, explicit requested order, then resident resources by last-used sequence and stable ID.
**Rationale:** tile count is not a useful proxy for memory in a city with highly variable downtown, residential, park, and infrastructure density. A byte-oriented contract allows a future runtime to manage memory without coupling policy to Three.js or browser APIs.
**Status:** planner and unit tests implemented. Runtime measurement, reservation ownership, asynchronous loading, actual eviction, and GPU disposal remain future work.


### T-026 — Deterministic resource request scheduling policy
**Decision:** define asynchronous request scheduling as a pure state-planning contract before connecting browser fetch and renderer operations. Bound concurrency; prioritize the caller's desired-resource order; cancel obsolete work; use monotonic request identities; cap retries with deterministic exponential backoff; and accept completions only when the exact request remains active and desired.
**Rationale:** moving focus can invalidate requests while the network is still completing them. Exact request identity prevents stale responses from overwriting newer resource state, while a pure planner makes concurrency and retry rules independently testable.
**Status:** planner and unit tests implemented. Browser fetch/abort execution, timeout/error classification, persisted state, payload verification, decoding, and GPU lifecycle remain future work.


### T-027 — Independently addressable tile LOD resources
**Decision:** keep base geometry and canonical feature metadata in the tile payload, and package each tile/LOD geometry set as a separate deterministic resource. Bind every LOD resource to its tile, LOD ID, source snapshot, fragment identities, byte count, and SHA-256 checksum.
**Rationale:** the runtime must be able to request coarse or detailed geometry independently rather than downloading every LOD whenever it loads a tile. Whole-feature simplification remains upstream of clipping, and validators reconstruct every LOD partition across tile seams.
**Status:** tile payload schema 1.2.0 and LOD resource schema 1.0.0 implemented in the research baker. Runtime selection, request integration, and visual/performance calibration remain open.


### T-028 — Screen-space tile LOD selection
**Decision:** choose tile LOD from a caller-supplied projected pixel-error budget rather than fixed world-distance bands. Estimate projected error from horizontal tolerance, viewport height, vertical FOV, and camera distance. Apply a hysteresis margin when coarsening or refining.
**Rationale:** the same world-space geometric error occupies different screen area at different viewport sizes and camera FOVs. A pixel-error contract adapts more coherently to resolution and camera settings, while hysteresis prevents repeated resource swaps near a threshold.
**Status:** deterministic policy and tests implemented. Runtime camera integration, per-tile state, resource loading/transitions, and visual/performance calibration remain open.


### T-029 — Same-input LOD packaging comparison
**Decision:** benchmark independent LOD packaging against the former monolithic payload using identical tile IDs, metadata, base geometry, whole-feature LOD geometry, and source snapshot. Compare both selected-LOD downloads (base plus one LOD resource) and full all-LOD package totals.
**Rationale:** independent resources only improve transfer efficiency if the selected-resource package is measurably smaller for the same geometry. Comparing unrelated datasets or different LOD quality would produce misleading results.
**Status:** same-input raw/gzip packaging metrics implemented in the research baker. HTTP/CDN, browser decode, GPU, and frame-time benchmarking remain separate validation work.


### T-030 — CityWorks building layer is a gated candidate, not an approved source
**Decision:** the original metadata-only restriction is superseded by T-031. Do not sell or redistribute City source records. Permit only the bounded, noncommercial, aggregate-only research pilot authorized in T-031; no raw records, IDs, addresses, or source geometry may be published or bundled in runtime assets.
**Rationale:** public metadata exposes BLDGHEIGHT, EAVEHEIGHT, ROOFFORM, BASEELEV, and roof direction fields over an apparently citywide polygon layer. However, the City Mapping and Graphics terms prohibit sale or redistribution without written permission, and the layer metadata does not document units, vertical reference, accuracy, acquisition method, or data lineage. The separate Assessor Buildings layer exposes the same height/roof fields, so apparent agreement between the two endpoints may not be independent.
**Status:** metadata-level research documented in research/CITY_BUILDING_LAYER_VALIDATION.md. Permission, technical data dictionary, source lineage, and independent validation are unresolved. No feature records have been ingested.


### T-031 — Bounded noncommercial CityWorks building-layer research
**Decision:** permit a capped Arch/downtown research query under the project owner's explicit direction that the project is free/noncommercial and will not sell or redistribute City source records. Keep raw records in memory during processing; publish aggregate QA only; do not bundle source features or geometry in the game.
**Rationale:** the layer may provide local height and roof-form attributes that could improve the known 32% explicit-height coverage. Aggregate-only research tests technical value without turning the repository or game into a mirror of the City's dataset.
**Caveat:** this project decision is not a legal opinion or grant of rights. If City guidance prohibits the limited evaluation, stop. Public runtime use must not reproduce source records; commercialization or source-exposing downloads require renewed review.
**Status:** aggregate-only query tool and tests added; units, semantics, vertical datum, accuracy, lineage, and production eligibility remain unresolved.


### T-032 — CityWorks aggregate-only height enrichment result
**Decision:** retain CityWorks/CW_PRINT as a candidate height-enrichment source for spatially matched buildings only. In the downtown pilot, 124 one-to-one matches produced 40 CityWorks-only height attributes, 78 with both CityWorks and Overture values, 2 Overture-only, and 4 with neither. Preserve CityWorks as optional enrichment; do not replace Overture footprints or promote City heights to production truth.
**Rationale:** within the matched subset, the union has a non-null height attribute for 120/124 buildings (96.8%), compared with 80/124 (64.5%) for Overture alone. The layer still leaves 43 existing CityWorks polygons and 313 Overture parents unmatched.
**Caveat:** City height units, measurement reference, vertical datum, acquisition method, accuracy, and lineage remain unresolved. Height-scale ratios are widely dispersed and cannot support a universal conversion. EAVEHEIGHT is mostly zero. The result is aggregate-only research, not independent accuracy validation.
**Status:** aggregate reports committed; production eligibility remains false.


### T-033 — CityWorks service schema does not define height semantics
**Decision:** do not infer units or height reference from the CityWorks field names/types. Retain the service as an optional candidate enrichment source only.
**Evidence:** the public layer description and copyrightText are empty; BLDGHEIGHT/EAVEHEIGHT/BASEELEV are Double fields with no domain or unit metadata; the service exposes no height measurement definition or vertical reference in the layer schema.
**Consequence:** candidate heights remain unconverted and unapproved until independent technical documentation and validation establish units, measurement reference, vertical datum, method, accuracy, and lineage.


### T-034 — Immutable static world releases; no provider-driven runtime population

**Decision:** treat the city model as a prebuilt, immutable, versioned static dataset. Source acquisition and baking are isolated from the browser runtime. The browser may load only same-origin static manifests/tiles from the pinned world release; it must not query geographic providers or populate city features from remote responses. App-only deployment must not select the latest source workflow artifact or trigger a new city bake. A release must have a single root manifest, stable IDs, checksums, source/version/license provenance, coordinate-frame contracts, and cross-layer compatibility checks. Keep the existing JSON/gzip and Float32 payloads until a representative benchmark justifies a format change.

**Rationale:** temporary Actions artifacts are not durable world data. Baking the city into a permanent immutable package makes the application reproducible, auditable, rollback-capable, and independent of geographic provider availability. It also prevents source changes from silently changing the world between application deployments.

**Safeguards:** raw source downloads and intermediates remain outside the release. Unclear/restricted data is withheld rather than bundled by default. The current candidate includes residential estimates only as non-authoritative gameplay priors and includes a privacy-preserving static address index. Assessor-derived business/zoning enrichment and the separate terrain-conformed road-surface replacement remain withheld. The candidate remains non-deployable until the remaining coverage, quality, and license gates pass.

**Status:** Stage 0 audit documented; deterministic candidate run 7 succeeded; local address search is merged and deployed. Permanent release publication, deployment pinning, and the Assessor-enrichment decision remain open.


### T-035 — Privacy-preserving provider-independent address search

**Decision:** remove runtime Nominatim/geocoder requests. Build the local address index from the existing OSM SHA-256 base/unit address keys, source feature IDs, geometry roles, boundary relation, and coordinates. Do not publish raw address tags or contact/owner fields. The browser normalizes and hashes the submitted address locally with Web Crypto and queries only same-origin static assets. No remote fallback is permitted.

**Rationale:** address navigation is useful for map QA and gameplay navigation, but sending submitted address text to a third-party geocoder violates the provider-independent runtime goal. The source export already contains deterministic hashes, so local matching can preserve the raw-address exclusion while removing the runtime provider dependency.

**Safeguards:** the index is ODbL-attributed and bound to the exact OSM source snapshot. It validates source/index SHA-256 hashes and excludes raw address strings. Missing addresses are reported as absent from the pinned OSM snapshot, not as proof that the real-world address does not exist. Duplicate base keys are spatially clustered; unit hashes disambiguate where mapped; distant ambiguous candidates are rejected rather than guessed.

**Status:** implemented in PR #303 and deployed. The index contains 14,630 records (14,101 unique base keys, 421 duplicate base keys, 103 unit hashes). A source-level audit of the citywide data loaders imported by src/main.ts found only same-origin relative data URLs. Browser verification and a browser-level third-party-network audit remain open.
