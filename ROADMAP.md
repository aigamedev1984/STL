# Project Roadmap

Each stage is delivered in a focused pull request. The assistant owns technical review, corrections, merging, and deployment. The promoter only performs browser/real-world verification that the assistant cannot reliably perform. A stage is not complete merely because it builds: its acceptance evidence and promoter-facing tests must pass.

## Stage 0 — Engineering Foundation
**Goal:** establish architecture, rules, decision register, quality gates, documentation, and research/experiment plan.  
**Scope:** documentation and repository governance only; no city runtime or generated data.  
**Gate:** approved documentation; unresolved choices clearly identified; reproducible Stage 1 experiment plan; no premature lock-in of tile format or tile dimensions.

## Stage 1 — Downtown Feasibility Laboratory
**Goal:** prove the hardest assumptions on a small, real downtown sample before building a city-scale pipeline.  
**Sample:** a few contiguous blocks around the Gateway Arch/downtown, with actual source footprints/roads, available terrain/elevation, and a deliberately small landmark subset. The source review has identified four AOI-intersecting 2017 LAZ tiles (24.28 million points; 108.54 MiB total). The MSDIS/USGS 2017 MO St. Louis QL2 collection provides 0.71 m nominal pulse spacing, a 1 m bare-earth DEM, and classified LAS 1.4. All four original LAS headers confirm EPSG:6344 + EPSG:5703/GEOID12B. The ImageServer metadata advertises WKID 26915, but its sample responses return Esri WKID 102384, consistent with EPSG:6344.  
**Experiments:**
- Compare OGC 3D Tiles/glTF and a custom documented tile format.
- Compare 256 m, 512 m, and hierarchical tile layouts.
- Measure compressed/uncompressed transfer, request count, parse/decode time, peak memory, GPU resource counts, draw calls, triangles, and frame times.
- Validate the 2017 lidar's CRS and vertical accuracy against original LAS headers, checkpoint PRJ files, official QC tables, and independent 35-point NVA DEM sampling. Project-wide DEM QC reports NVA RMSEz 0.037 m and VVA RMSEz 0.044 m; the independent NVA DEM sample RMSE is 0.04349 m. Preserve the ImageServer WKID 26915 metadata discrepancy and returned WKID 102384 evidence. Numeric horizontal accuracy is not reported and remains an independent QA task.
- Compare building footprints/road centerlines to OSM/Overture and relevant municipal parcel/block data; derive candidate building heights from classified lidar/ground surfaces only where source classes and footprints support it, and compare selected landmarks against independent published dimensions. Initial Overture query found 437 buildings (all with geometry), but explicit height coverage is only 32.0%; 66 building parts have 81.8% height coverage. A per-feature audit spatially matched the 192 m OSM-tagged parent and its 32 parts to the Gateway Arch; its 63-floor tag is rejected. Use Overture as a mixed-source footprint/semantic input, not a complete height truth layer. A raw OSM comparison matched all 433 Overture parent and 66 part source IDs; raw OSM coverage is 99.77% for parents and 98.507% for parts. Polygon geometry agreement is the next gate; an opt-in EPSG:6344 geometry comparison found IoU >=0.98 for all 499 matched OSM/Overture parent/part pairs. Because the features reference the same OSM source objects, this is preservation QA only; independent LiDAR/ground validation remains.
- Inspect all four LAZ tiles in bounded chunks; validate class/return distributions, point density, and source/header agreement. The measured inventory contains no class 6 building points. The corrected footprint-constrained class-1 experiment assigned each point once to the smallest overlapping footprint and analyzed 451 footprints; 167 had enough candidate support, with 108/167 p95 values within 5 m and 137/167 within 10 m of explicit Overture heights. Ground-reference coverage was 72.727%; the candidate distribution still has extreme outliers, and four Gateway Arch parts produced near-ground candidates despite tall source heights. The method remains research-only; class 1 is unclassified, Overture heights are mixed-source, and the ground surface comes from the same LiDAR. Continue with the targeted NGS headwall/spire point-cloud checks, independent geometry validation, and robust roof classification before adopting any derived heights. Test loading under throttled network, missing/corrupt tile recovery, fast camera travel, repeated tile eviction/reload, quality switching, refresh, and extended sessions.
- Use the MSDIS six-inch statewide imagery as a licensed visual QA source, not a height source. Seamline geometry confirms the Arch/downtown AOI acquisition date 2024-02-23; the statewide NSSDA workbook reports 0.539 m 95% horizontal accuracy from 60 checkpoints, but no downtown-local checkpoint exists. Two 512 m samples (Arch and Old Courthouse) were exported at 0.14997 m/pixel; live overlays show 11 OSM/11 Overture parent footprints at the Arch and 76/75 at the Courthouse, with no obvious gross mismatch at overview scale. This is qualitative only. The live cross-collection audit (run 52321799941) found a nested OSM two-level residential polygon containing an Overture 87 m/28-level tower geometry (61.5% area overlap, not an exact duplicate), and an OSM Hilton West Tower part absent from Overture BuildingPart; the Overture hotel parent overlaps 78% of the part's plan but has only 8.23 m height. OSM is therefore locked as primary building/part coverage and Overture as secondary; do not deduplicate overlapping polygons or substitute parent heights without resolving vertical relationships. All 32 Arch part source versions match current OSM; four low-return anomalies carry non-zero min_height and/or unusual roof:height tags. Keep the Arch out of generic roof-height derivation. The 4 m WGS84-to-image coordinate-operation estimate and lack of downtown-local control prohibit sub-metre offset claims or downtown-local RMSE. Next, inspect the nested building/part topology and continue the Stage 1 3D Tiles/custom format and 256 m/512 m/hierarchical tile benchmarks.
- The live cross-collection/union audit found that OSM parent way 1349287640 has only 61.481% same-type Overture union coverage and partially overlaps an 87 m/28-level Overture candidate despite its own two-level tag. Hilton West Tower part way 481119267 has no intersecting Overture building_part, but 99.998% of its horizontal footprint is covered by the union of a hotel parent and adjacent parking parent. Treat the first as an unresolved footprint/classification discrepancy and the second as a vertical segmentation gap; do not auto-reconcile or transfer parent heights.
- The 5 km NGS inventory found six modern NAD83(2011) adjusted controls with 95% horizontal network accuracy of 0.91–1.48 cm. Three good-condition Missouri sidewalk disks (AA8572/73/74) are 2.85–3.67 km from the Arch search center; all are outside the current four-tile LiDAR inventory. Export 256 m MSDIS samples around the candidates and verify physical monument identification before accepting any as image control.
- The Gateway Arch has a dedicated mathematical reference: 630 ft overall height/width, equilateral triangular cross-section tapering from 54 ft at the base to 17 ft at the apex, and a published flattened/weighted-catenary centroid curve with linear cross-sectional-area taper. Keep it separate from generic building extraction and validate a parametric research mesh before runtime integration.
- Capture fixed-camera screenshots for visual review.
**Gate:** evidence-based tile/LOD/height strategy; measured data size and load performance; geographic accuracy report including the remaining horizontal/geometric QA; reproducible build/bake; source license/provenance records; documented risks and tradeoffs. If evidence fails, revise architecture before expanding.

## Stage 2 — Production Geospatial Pipeline
**Goal:** reproducible acquisition, cleaning, transformation, validation, baking, versioning, and publication.  
**Gate:** clean-environment bake is repeatable; source provenance/license records are complete; schema and geometry validation are automated; no unbounded generated data in source history.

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
