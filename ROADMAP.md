# Project Roadmap

Each stage is delivered in a focused pull request. The assistant owns technical review, corrections, merging, and deployment. The promoter only performs browser/real-world verification that the assistant cannot reliably perform. A stage is not complete merely because it builds: its acceptance evidence and promoter-facing tests must pass.


## Approved Unity production migration

Unity is the approved production engine for the Windows PC Saint Louis survival RPG. The existing Python geographic preparation pipeline and engine-neutral world data remain the foundation; Three.js is retained as a reference and geographic QA environment, not the final gameplay runtime. The staged migration plan is in [docs/UNITY_MIGRATION_ROADMAP.md](docs/UNITY_MIGRATION_ROADMAP.md); the governing modular survival-game design is in [docs/UNITY_SURVIVAL_GAME_ARCHITECTURE.md](docs/UNITY_SURVIVAL_GAME_ARCHITECTURE.md); and the current repository baseline is in [docs/PHASE_0_UNITY_MIGRATION_INVENTORY.md](docs/PHASE_0_UNITY_MIGRATION_INVENTORY.md). The Phase 0 inventory is substantially complete but records evidence gaps that must be closed before its exit gate is claimed.

## Playable Saint Louis survival-map completion — existing browser-reference workstream

The next release objective is a complete, usable city map for a future survival game. Work is prioritized by visible world coverage and gameplay usefulness, not by perfecting one geometry subsystem in isolation.

1. **Continuous city base:** render citywide terrain, the connected street network, and commercial/residential/other building footprints across the city. Keep the 500 m streaming and stable source identity contracts. Use source-backed geometry first; preserve explicit estimated and unknown states rather than inventing certainty.
2. **Recognizable land cover and places:** add tiled park, recreation, woodland, grass, cemetery, wetland, and other meaningful green-space polygons; distinguish water from land and preserve source tags. Add simplified tree/canopy indicators only where area evidence supports them.
3. **Gameplay-facing building categories:** provide distinct, queryable residential, commercial, civic, industrial, and ancillary classifications. Visual category markers are an overlay, not a replacement for building geometry. Residential landuse context alone must never label individual buildings as residential.
4. **Gameplay-facing geography:** expose stable feature IDs, category tags, source confidence, terrain position, and spatial queries so later systems can place loot, shelter, resources, encounters, and navigation without rewriting the map pipeline.
5. **Visual and functional QA:** verify representative downtown, residential, commercial, industrial, park, riverfront, and edge-of-city locations. Check that roads meet terrain, buildings sit on terrain, tiles stream and unload cleanly, and no large geographic gaps or overlaps appear.
6. **Accuracy refinement:** improve footprints, heights, terrain, road surfaces, and vegetation using public evidence while retaining the coverage-first playable world. A small unresolved edge-coverage issue must be documented and isolated; it must not indefinitely block unrelated city layers.

Road-surface engineering remains important, but the completed geometry compiler is a supporting subsystem. Its remaining production gates should be addressed alongside the broader map, not treated as the entire project. The map is not ready for survival mechanics until citywide coverage and the gameplay-facing feature catalog are usable.

## Stage 0 — Engineering Foundation
**Goal:** establish architecture, rules, decision register, quality gates, documentation, and research/experiment plan.  
**Scope:** documentation and repository governance only; no city runtime or generated data.  
**Gate:** approved documentation; unresolved choices clearly identified; reproducible Stage 1 experiment plan; no premature lock-in of tile format or tile dimensions.

## Stage 1 — Downtown Feasibility Laboratory
**Goal:** prove the hardest assumptions on a small, real downtown sample before building a city-scale pipeline.  
**Sample:** a few contiguous blocks around the Gateway Arch/downtown, with actual source footprints/roads, available terrain/elevation, and a deliberately small landmark subset. The source review has identified four AOI-intersecting 2017 LAZ tiles (24.28 million points; 108.54 MiB total). The MSDIS/USGS 2017 MO St. Louis QL2 collection provides 0.71 m nominal pulse spacing, a 1 m bare-earth DEM, and classified LAS 1.4. All four original LAS headers confirm EPSG:6344 + EPSG:5703/GEOID12B. The ImageServer metadata advertises WKID 26915, but its sample responses return Esri WKID 102384, consistent with EPSG:6344.  
**Current runtime checkpoint:** the deployed browser scene consumes a persistent, locally generated STL map package committed under public/data/. The package contains 437 parent-building footprints from pinned Overture release 2026-12-16.0 (138 unvalidated explicit display-height tags, 297 unknown-height footprints, 2 quarantined tags), 2,986 transportation features, and a 512×544 resampled 2017 USGS/MSDIS bare-earth terrain grid. The seven payloads total 9,690,061 bytes and are content-addressed by SHA-256. The 8,605-entry persistent identity registry is gzip-compressed to 881,084 bytes (8,119,783 bytes uncompressed); the semantic graph is gzip-compressed to 1,196,221 bytes (7,097,086 bytes uncompressed), and the separate connector point layer is gzip-compressed to 693,773 bytes (3,657,436 bytes uncompressed). All 5,182 connector positions pass a 5 cm shared-reference consistency check; maximum observed spread is 1.28 mm. A manifest records source releases, CRS, attribution, limitations, file sizes, and checksums. The browser fetches only the local manifest and same-site static assets; it does not call source-provider APIs. The explicit refresh workflow acquires/builds/commits map data; normal deployment uses the committed package. Terrain is rendered in the provisional HAER frame, with building footprints and road ribbons draped against valid samples. Geometry outside the terrain grid or over NoData is skipped rather than assigned invented elevations. The origin remains unsurveyed, height tags remain unvalidated, road widths are cartographic, and the semantic graph is populated with 10,280 evidence-backed road-to-connector edges across 5,182 Overture connector identities, but this is not yet a complete routable graph because directionality, access rules, pedestrian connectivity, and physical intersection classification remain unvalidated. Persistent identity registry schema 1.2.0 is included as a gzip-compressed, checksummed preview asset and validated by a runtime feature-to-identity index; the refresh pipeline verifies the prior registry checksum and migrates 1.1.0 identities without changing their UUIDv5 IDs. No gameplay save system consumes it yet. The semantic graph schema 1.1.0 and derived connector point layer are packaged as separate gzip assets and loaded lazily; neither is fetched during ordinary scene startup. A runtime road-network index builds on demand from these assets and exposes topology adjacency and connector coordinates, but intentionally does not claim routable paths until directionality and access rules are validated. Building/block/entrance and pedestrian-access relationships remain unpopulated pending evidence. Aggregate topology QA finds 14 road-feature components via shared connector IDs (largest: 2,970 roads; next: 4; 12 singleton roads). Connector degree is 869 degree-1, 3,692 degree-2, 475 degree-3, 129 degree-4, 16 degree-5, and 1 degree-6. This is connectivity evidence only, not a complete route graph.

**Experiments:**
- Initial reproducible format benchmark (437 buildings + 2,986 roads, 256 m tile size): source JSON geometry is 6,266,795 bytes raw / 1,047,722 gzip. Single GLB geometry is 3,936,504 raw / 989,391 gzip, but with the complete 2,726,427-byte semantic sidecar the package is 6,662,931 raw / 1,529,511 gzip (+6.32% raw, +45.98% gzip versus JSON). The 76-tile GLB/3D Tiles candidate is 6,663,915 raw / 1,671,057 gzip (+6.34% raw, +59.49% gzip). Therefore the current unoptimized GLB candidates do not replace JSON; benchmark meshopt compression and actual runtime decode/memory before deciding. Terrain is a common separate asset and is excluded from this comparison. The benchmark's centroid-owned tile assignment does not clip cross-tile geometry and is not production-ready.
- Compare 256 m, 512 m, and hierarchical tile layouts.
- Measure compressed/uncompressed transfer, request count, parse/decode time, peak memory, GPU resource counts, draw calls, triangles, and frame times.
- Validate the 2017 lidar's CRS and vertical accuracy against original LAS headers, checkpoint PRJ files, official QC tables, and independent 35-point NVA DEM sampling. Project-wide DEM QC reports NVA RMSEz 0.037 m and VVA RMSEz 0.044 m; the independent NVA DEM sample RMSE is 0.04349 m. Preserve the ImageServer WKID 26915 metadata discrepancy and returned WKID 102384 evidence. Numeric horizontal accuracy is not reported and remains an independent QA task.
- Compare building footprints/road centerlines to OSM/Overture and relevant municipal parcel/block data; derive candidate building heights from classified lidar/ground surfaces only where source classes and footprints support it, and compare selected landmarks against independent published dimensions. Initial Overture query found 437 buildings (all with geometry), but explicit height coverage is only 32.0%; 66 building parts have 81.8% height coverage. A per-feature audit spatially matched the 192 m OSM-tagged parent and its 32 parts to the Gateway Arch; its 63-floor tag is rejected. Use Overture as a mixed-source footprint/semantic input, not a complete height truth layer. A raw OSM comparison matched all 433 Overture parent and 66 part source IDs; raw OSM coverage is 99.77% for parents and 98.507% for parts. Polygon geometry agreement is the next gate; an opt-in EPSG:6344 geometry comparison found IoU >=0.98 for all 499 matched OSM/Overture parent/part pairs. Because the features reference the same OSM source objects, this is preservation QA only; independent LiDAR/ground validation remains.
- Inspect all four LAZ tiles in bounded chunks; validate class/return distributions, point density, and source/header agreement. The measured inventory contains no class 6 building points. The corrected footprint-constrained class-1 experiment assigned each point once to the smallest overlapping footprint and analyzed 451 footprints; 167 had enough candidate support, with 108/167 p95 values within 5 m and 137/167 within 10 m of explicit Overture heights. Ground-reference coverage was 72.727%; the candidate distribution still has extreme outliers, and four Gateway Arch parts produced near-ground candidates despite tall source heights. The method remains research-only; class 1 is unclassified, Overture heights are mixed-source, and the ground surface comes from the same LiDAR. Continue with the targeted NGS headwall/spire point-cloud checks, independent geometry validation, and robust roof classification before adopting any derived heights. Test loading under throttled network, missing/corrupt tile recovery, fast camera travel, repeated tile eviction/reload, quality switching, refresh, and extended sessions.
- Use the MSDIS six-inch statewide imagery as a licensed visual QA source, not a height source. Seamline geometry confirms the Arch/downtown AOI acquisition date 2024-02-23; the statewide NSSDA workbook reports 0.539 m 95% horizontal accuracy from 60 checkpoints, but no downtown-local checkpoint exists. Two 512 m samples (Arch and Old Courthouse) were exported at 0.14997 m/pixel; live overlays show 11 OSM/11 Overture parent footprints at the Arch and 76/75 at the Courthouse, with no obvious gross mismatch at overview scale. This is qualitative only. The live cross-collection audit (run 52321799941) found a nested OSM two-level residential polygon containing an Overture 87 m/28-level tower geometry (61.5% area overlap, not an exact duplicate), and an OSM Hilton West Tower part absent from Overture BuildingPart; the Overture hotel parent overlaps 78% of the part's plan but has only 8.23 m height. OSM is therefore locked as primary building/part coverage and Overture as secondary; do not deduplicate overlapping polygons or substitute parent heights without resolving vertical relationships. All 32 Arch part source versions match current OSM; four low-return anomalies carry non-zero min_height and/or unusual roof:height tags. Keep the Arch out of generic roof-height derivation. The 4 m WGS84-to-image coordinate-operation estimate and lack of downtown-local control prohibit sub-metre offset claims or downtown-local RMSE. Next, inspect the nested building/part topology and benchmark meshopt-compressed GLB plus actual browser decode, memory, and frame costs. The first raw GLB/3D Tiles package comparison is complete and retains JSON as the current winner when complete semantics are counted.
- **Cross-collection audit:** OSM parent way 1349287640 has only 61.481% same-type Overture union coverage and conflicts semantically with an overlapping 87 m/28-level Overture candidate. Hilton West Tower part way 481119267 has no same-type Overture BuildingPart, although the union of parent-building polygons covers 99.998% of its plan area (including a separate parking-garage polygon, not a dedicated tower part). Do not auto-merge or transfer parent heights.
- **Independent visual QA:** 2024-02-23 MSDIS overlays cover 11/11 Arch and 76/75 courthouse OSM/Overture footprints. Overview comparison shows no obvious gross mismatch, but 4 m coordinate-operation uncertainty and no local checkpoint prevent positional accuracy claims. Focused Overpass relation query failed with HTTP 504; parent/part topology remains unresolved.
- **NGS control candidates:** 5 km query found six modern adjusted controls with 95% horizontal network accuracy 0.91–1.48 cm. Three Missouri sidewalk disks and one Illinois disk are outside the current LiDAR tile inventory. Export 256 m imagery samples and positively identify the monument/recovery ties before accepting any as checkpoints.
- **Gateway Arch:** use a dedicated parametric landmark pipeline based on NPS/Osserman dimensions and curve; do not pass its segmented parts through generic building roof-height derivation.
- Capture fixed-camera screenshots for visual review.
**Gate:** evidence-based tile/LOD/height strategy; measured data size and load performance; geographic accuracy report including the remaining horizontal/geometric QA; reproducible build/bake; source license/provenance records; documented risks and tradeoffs. If evidence fails, revise architecture before expanding.




### Browser runtime vertical slice (automated-verified; terrain visual review pending)

The deployed Vite + TypeScript + Three.js runtime renders the parametric Gateway Arch design-reference mesh, the generated USGS terrain mesh, Overture building footprints/massing, and road centerlines. It supports keyboard movement, drag-to-look, time-of-day lighting, and FPS/camera telemetry. The flat placeholder ground plane has been removed. The terrain grid is 512×544, has 240,142 valid samples and 38,386 NoData samples, and is normalized to the provisional site locator in local coordinates. Building polygons and road edges are draped to valid terrain samples; unsupported portions are skipped. This is still a downtown preview, not a production city tile or validated survey surface.

The local map-data production pipeline is operational. A separate refresh workflow acquires pinned source snapshots, transforms and packages the outputs, validates checksums and metadata, and commits content-addressed files to public/data/. The browser loads the local manifest and same-site static assets only; it has no live source-provider API calls. The normal deployment workflow does not acquire geospatial data. The committed package contains 437 buildings, 2,986 road features, and approximately 6.9 MB of generated assets. GitHub Actions run 52393711746 successfully built and deployed the local-data scene to https://aigamedev1984.github.io/STL/.

The terrain, buildings, roads, and controls have been promoter-verified. The current origin remains a provisional HAER site locator, not the surveyed Arch leg midpoint. Building heights are unvalidated, road widths are illustrative, and the road network is not routable. Persistent gameplay identity and semantic graph contracts are implemented and CI-tested; next integrate them into the generated local map package, then benchmark GLB and OGC 3D Tiles against the existing canonical world/tile pipeline.
### Current engine-neutral framework progress (automated-verified)
The Stage 1 research/framework layer now has a deterministic world-dataset schema and horizontal coordinate-transform contract; fragment-based tile baking; a reproducible spatial index; whole-feature LOD generation before clipping; independently addressable, checksummed per-tile LOD resources; byte-budgeted cache planning; bounded request scheduling with retry/cancellation/stale-response rules; screen-space LOD selection with hysteresis; and same-input package-size comparison against the former monolithic payload. These are Python research/framework components. They do not constitute a browser runtime, production city dataset, real-network benchmark, GPU resource manager, or promoter-verified visual result.

### Gateway Arch world-origin resolution
The approved origin remains the ground-level midpoint between the two Arch legs; its projected coordinates and ground elevation are still unresolved. The NPS fact sheet provides design dimensions, but dimensions alone do not georeference the as-built midpoint. The NPS [Gateway Arch Drawings finding aid](https://home.nps.gov/jeff/learn/historyculture/arch-drawings.htm) confirms that the archive holds construction, as-built, master-plan, general-survey, grading, and topographic drawings. Its full finding aid is available by contacting the park archives; the page also requires written permission before unpublished materials are published or exhibited. The nearest local NGS benchmark, JC0188, is a vertical-reference candidate with approximately ±3 m horizontal position uncertainty and a monument disk about 0.5 m above ground; it is not suitable as the horizontal origin.

Next origin-resolution steps: identify the most relevant as-built/foundation/site survey records with NPS Archives; obtain copies and confirm use/redistribution permissions before incorporating archival-derived geometry into public builds; extract surveyed north/south leg ground reference points; transform them into EPSG:6344 using documented operations; compute the midpoint from the two measured points; derive the ground elevation with the documented EPSG:5703/GEOID12B reference; and cross-check against the 2017 LiDAR and licensed imagery while retaining uncertainty. Do not substitute a public map pin, bounding-box midpoint, or design-only coordinate for the measured origin.

### Building-height recovery and confidence policy
The 32.037% explicit parent-height coverage in the pinned Overture AOI is a data-quality gate, not permission to fabricate massing. Keep geometry and vertical attributes separate. For every building, resolve height in this order: (1) validated LiDAR roof-minus-ground measurement with documented classification/ground support and vertical datum; (2) independently sourced authoritative height with feature linkage, units, method, accuracy, and rights verified; (3) source-tagged OSM/Overture height after semantic, outlier, topology, and source-lineage checks; (4) floor-count-derived estimate only when floor count is credible and a locally calibrated floor-to-floor model exists; (5) explicitly labelled low-confidence contextual estimate, never represented as measured truth. Preserve raw candidates, selected value, method, source IDs/versions, confidence class, uncertainty interval, review status, and rejection reasons. Do not combine parent and part heights blindly; resolve building/part topology first. Exclude the Gateway Arch from generic roof-height derivation and use its dedicated landmark model. The City Assessor layer remains excluded from public redistribution pending written permission and technical metadata. Do not use the same LiDAR surface both as a derivation source and as independent validation. Unknown heights remain unknown/footprint-only until evidence supports a value.

**Sequencing decision:** establish the engine-neutral world schema, coordinate transforms, tile ownership/streaming contracts, and build/bake validation framework first. In parallel, continue Stage 1 source experiments and implement the height-recovery pipeline as a separate research/data-preparation workstream. Do not make a citywide building-massing bake or production-accuracy claim until the framework is stable and the height/geometric QA gates pass. The initial GLB/tile benchmark may use a clearly declared controlled subset, but both candidate formats must contain identical geometry, height-status metadata, source snapshot, and feature ownership.

## Stage 2 — Production Geospatial Pipeline
**Goal:** reproducible acquisition, cleaning, transformation, validation, baking, versioning, and publication.  
**Gate:** clean-environment bake is repeatable; source provenance/license records are complete; schema and geometry validation are automated; bounded, content-addressed runtime assets are versioned in the repository; raw source extracts and transient build artifacts are not committed.

## Stage 3 — Ring 0 Geographic Foundation
**Goal:** build the downtown/riverfront core with terrain, road network, building massing, water, and tile streaming.  
**Coverage:** Gateway Arch and grounds, Old Courthouse, Old Cathedral, Busch Stadium, Laclede's Landing, riverfront, downtown bridges/elevated highways, Mississippi River, and a lower-detail Illinois bank.  
**Gate:** geography/scale checks pass; streaming and recovery pass; performance budgets established from Stage 1 remain within limits.

## Stage 4 — Landmark and Environmental Art
**Goal:** replace generic massing for hero landmarks and develop coherent district art profiles, lighting, materials, vegetation, and street-level detail.  
**Gate:** landmark dimensions and silhouettes checked; visual review at fixed viewpoints; no unverified asset provenance.

## Stage 5 — Explorer Systems
**Goal:** walking, flying, orbit camera, input/accessibility settings, day/time controls, guided cinematic tours, and data-driven tour stops.  
**Gate:** all controls tested with plain-language promoter steps; camera transitions and movement robust at varied frame rates; domain logic remains renderer-independent.

## Stage 6 — Production Release Foundation
**Goal:** loading UX, quality presets, diagnostics/reporting, browser compatibility, deployment pipeline, performance profiling, accessibility, and recovery behavior.  
**Gate:** release checklist, automated regression suite, reproducible deployment, tested diagnostics, known limitations disclosed.

## Geographic expansion (after Ring 0)
- **Ring 1:** Downtown West, Soulard, Lafayette Square, Midtown.
- **Ring 2:** Central West End and Forest Park.
- **Ring 3:** The Hill, Tower Grove, and south city.
- **Ring 4:** north city.
- **Ring 5 (stretch goal):** St. Louis County at intentionally lower detail and a separate performance/content budget.

Ring boundaries must be explicit, documented polygons. Do not begin a new ring until the previous ring passes its quality and performance gate. New rings should primarily require new data and configuration, not ring-specific code.

## Stage review protocol
1. **Research audit:** verify primary sources, maintenance, licensing, alternatives, and current limits.
2. **Architecture challenge:** identify hidden coupling, scale risks, failure modes, and future extension costs.
3. **Experimental validation:** build the smallest test that can disprove a major assumption.
4. **Failure testing:** test bad data, slow networks, missing assets, memory churn, and browser differences.
5. **Release audit:** inspect diff, run checks, inspect visuals, update docs, and provide exact promoter test steps.

## Status vocabulary
- **Automated-verified:** a named automated test/check passed.
- **Promoter-verified:** the project owner tested the deployed result and confirmed it.
- **Unverified:** not tested or evidence insufficient.
Never report an unverified item as complete.


### Floor-count calibration feasibility audit
The pinned AOI has 63.6% explicit parent floor-count coverage versus 32.0% explicit parent height coverage. A standard-library audit now evaluates paired OSM-only height/floor records after parent/part replacement and Gateway Arch exclusion. It reports robust overall/subtype ratios and leave-one-out internal consistency, and can emit low-confidence candidates for floor-only records. This is not an accepted height source: OSM/Overture lineage is not independent, height semantics are not fully resolved, and the p10–p90 ratio range is not a full prediction interval. The audit runs only with the explicit pinned Overture refresh workflow.


### Floor-count fallback decision — rejected for the current downtown sample
The pinned Overture refresh produced 49 valid OSM-only paired samples. The overall leave-one-out MAE was 7.02 m, p90 absolute error 14.62 m, and only 48.98% of predictions were within 5 m. Commercial, residential, and unspecified subtype models also failed the conservative screening gate. The audit now emits zero floor-count height candidates unless leave-one-out MAE is at most 3 m, p90 error at most 6 m, and at least 80% of predictions are within 5 m. These are screening thresholds, not production acceptance criteria. The current downtown floor-count fallback is rejected; unknown heights remain unknown.


The machine-readable floor-height audit summary is committed at research/results/floor-height-calibration-summary.json. The pinned source refresh is required to match its input SHA-256, 49 paired samples, leave-one-out metrics, failed quality gates, and zero emitted candidates; any drift triggers review rather than silently updating the height model.


### City building-height source investigation
A CityWorks BUILDINGS polygon layer (CITYWORKS/CW_PRINT, layer 3) advertises BLDGHEIGHT, EAVEHEIGHT, ROOFFORM, BASEELEV, and roof-direction fields. It may offer a local alternative to the failed floor-count fallback, but the City Mapping and Graphics terms prohibit redistribution without written permission. Units, vertical reference, measurement method, accuracy, and source lineage are undocumented in the layer metadata. The Assessor Buildings layer exposes the same fields, so independence is not established. **Next gate:** obtain written permission for retention, derivative geometry, and public browser-game distribution, plus the data dictionary and lineage. Do not ingest features until that gate passes. See research/CITY_BUILDING_LAYER_VALIDATION.md.


### CityWorks building-layer research pilot
The project owner has authorized a bounded noncommercial evaluation of the CITYWORKS/CW_PRINT BUILDINGS layer. The query is restricted to the existing Arch/downtown AOI and emits aggregate field/geometry QA only. No source records, IDs, addresses, or geometries are committed or bundled. This pilot does not approve CityWorks as production height truth: units, height semantics, vertical datum, accuracy, source lineage, and independent validation remain gates. See `research/CITY_BUILDING_LAYER_VALIDATION.md`.


### CityWorks source enrichment — bounded pilot complete
The downtown pilot found 40 CityWorks-only height attributes among 124 one-to-one CityWorks/Overture matches. Continue technical metadata and independent validation research, but keep CityWorks out of production geometry until units, height reference, vertical datum, accuracy, lineage, and applicable use boundaries are verified. The layer is a subset and must not replace the broader Overture footprint base.


### CityWorks schema semantics remain unresolved
The live ArcGIS schema confirms numeric types but supplies no height units or measurement definitions. Do not infer feet/metres from values. Continue independent validation research; keep CityWorks-derived heights out of production geometry until a defensible reference is established.


### Independent LiDAR validation source
Investigate the separate USGS `MO_STLOUIS_2012` acquisition as a historical, independent comparison dataset. Header-only inventory precedes any point-cloud download; vertical datum and source metadata must be reconciled first. Do not treat the Northern SEMO 2021 county-scale DEM service as City coverage without a positive AOI work-unit intersection.


## Production engine transition — Unity survival game

The product direction has evolved from a browser-based city explorer to a downloadable Windows PC survival RPG set in Saint Louis. Unity is the proposed production engine; the existing Three.js application remains a temporary geographic reference and QA viewer during migration. The engine-neutral world-data pipeline, coordinate contracts, persistent feature identities, provenance, and deterministic tile packages are to be preserved rather than rewritten.

The staged conversion plan, including technical boundaries, phases, deliverables, and acceptance gates, is maintained in [docs/UNITY_MIGRATION_ROADMAP.md](docs/UNITY_MIGRATION_ROADMAP.md). Its immediate critical path is: freeze a reproducible world-package baseline, audit the package for engine neutrality, select the Unity LTS/render pipeline and hardware target, prove coordinate mapping, then import one representative downtown district before scaling to citywide streaming or gameplay systems.

The address-search feature is not a core survival-game requirement and must not drive migration scope. The initial geography target is the existing City of St. Louis coverage; wider metropolitan expansion requires a separate scope decision.
