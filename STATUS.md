# Project Status

**Last updated:** 2026-12-31  
**Active architecture workstream:** Static World Release and Runtime Independence — deterministic candidate run 7 succeeded; provider-independent hashed-address search is merged and deployed. Production address navigation no longer calls Nominatim. The remaining gates are permanent release publication/deployment pinning, Assessor-enrichment redistribution review, a full runtime network audit, and user browser verification. Current gates are recorded in [research/STATIC_WORLD_RELEASE_PROGRAM.md](research/STATIC_WORLD_RELEASE_PROGRAM.md). The historical status inventory below contains earlier snapshots and should be read as dated evidence, not as the current static-release implementation status.  

**Last updated:** 2026-12-29  
**Current stage:** Stage 1 — Citywide source integration and compilation  
**Overall state:** Stage 0 is complete. Stage 1 has verified the 2017 USGS LiDAR source CRS and project-wide vertical QA, independent NVA sampling, 3DEP terms, pinned Overture source extracts, OSM source reconciliation, and geometry preservation. The LiDAR roof-height experiment remains research-only because class-1 returns are unclassified and outliers persist. A persistent local downtown map package has now been generated, validated, committed to GitHub, and deployed. The corrected footprint-constrained roof-candidate experiment is complete but remains research-only because class-1 returns are unclassified and height outliers persist. The targeted NGS control-point LiDAR inspection also completed successfully: it found nearby returns around the Arch headwall and Old Courthouse dome, but neither mark qualifies as a direct independent accuracy checkpoint. A new Missouri GRS/NOAA NGS audit (PR #208, merged 2026-12-29) has now identified a centimetre-level regional horizontal-control network and first-order NAVD 88 benchmarks on the Arch grounds, Eads Bridge, and U.S. Courthouse. These are candidate QA controls, not yet accepted production checkpoints; the exact Gateway Arch horizontal origin remains unresolved. No emails or external permission requests will be made; citywide compilation proceeds with a clearly documented provisional simulation anchor, while authoritative origin resolution remains a separate later accuracy gate. The runtime now loads 437 Overture parent-building footprints from release 2026-12-16.0: 138 plausible explicit 1–150 m tags are extruded for preview, 297 unknown heights remain footprint-only, and 2 anomalous tags are quarantined. The preview uses a provisional HAER site-level locator, not the surveyed Arch midpoint. The local package contains 437 parent-building footprints (138 explicit 1–150 m source tags displayed as unvalidated heights, 297 unknown heights retained as footprints, and 2 anomalous tags quarantined), 2,986 transportation road features, and a 512×544 grid from the 2017 USGS/MSDIS 1 m bare-earth DEM resampled to approximately 4 m spacing. The terrain has 240,142 valid samples and 38,386 explicit NoData cells. The seven versioned payloads total 9,690,061 bytes. The identity registry contains 8,605 stable entities (437 buildings, 2,986 roads, and 5,182 connectors) in an 881,084-byte gzip asset (8,119,783 bytes uncompressed). The semantic graph contains 10,280 evidence-backed road-to-connector edges in a 1,196,221-byte gzip asset (7,097,086 bytes uncompressed). A separate lazy-loaded connector geometry asset contains 5,182 2D local points (all accepted, none quarantined), compressed to 693,773 bytes; the maximum disagreement among shared source-road references is 0.00128 m against a 0.05 m tolerance. Connector QA finds 14 road-feature components by shared connector IDs: one component of 2,970 roads, one of 4 roads, and 12 singleton roads; this is topology QA, not proof of navigability. The browser renders the terrain mesh and drapes supported building footprints and road ribbons to valid terrain samples. Independent horizontal/geometric validation, robust building-height validation, production origin resolution, production geometry-format selection, runtime decode/performance measurements, and real-device testing remain. The Meshopt preview benchmark is complete: compressed single/tiled packages remain larger than JSON after gzip, so JSON remains the production format.  
**Implementation state:** Stage 1 now includes the automated-tested engine-neutral world schema, coordinate transforms, deterministic fragment-based tile baker, spatial index, independent LOD resources, byte-budget cache, request scheduler, screen-space LOD selector, persistent gameplay identity registry, semantic graph contract, runtime feature-to-identity resolver, lazy road-network adjacency index, and reproducible JSON/GLB/3D Tiles packaging benchmark. The first browser runtime vertical slice is implemented and its strict TypeScript/Vite production build and unit tests pass in GitHub Actions. It renders the parametric Gateway Arch design-reference mesh, a terrain mesh generated from the USGS 2017 1 m bare-earth DEM, Overture building footprints and road centerlines, camera movement/look controls, time-of-day lighting, and FPS/position telemetry. The controls, building layer, road layer, and terrain integration have been promoter-verified. It is not anchored to the resolved Arch midpoint and is not the canonical production world dataset. Production Saint Louis geometry and production city bake remain unimplemented.

## Microsoft Global ML building footprints — source assessment

- Direct Microsoft Global ML Building Footprints release indexed 2026-11-12 is now acquired through an automated, SHA-256-pinned L9 tile workflow. Only the St. Louis AOI tile `023111311` (74,698,571 compressed bytes) is downloaded; raw global data is never fetched or committed.
- The 2026 Census city + 1,500 m context extract contains 152,283 Microsoft footprints: 113,349 inside the city polygon, 245 crossing it, and 38,689 context features. 152,143 have positive model-derived height estimates (99.908%); 140 are unmeasured and five invalid/unsupported records are quarantined. No confidence attribute is provided.
- Source CRS is EPSG:4326 and geometry is preserved unchanged. The recorded 4 m coordinate-operation estimate applies only to research boundary classification; it is not a claim about footprint positional accuracy. Microsoft height estimates remain unvalidated visual-massing inputs, not surveyed heights.
- A reproducible comparison against the Overture 2026-12-16.0 Microsoft ML subset found 105,070 near-identical geometry matches (IoU at least 0.99), 117,124 high-overlap matches (IoU at least 0.8), and 12,877 more direct Microsoft records than Overture's Microsoft-derived subset. Of 117,074 high-overlap pairs with both heights, 117,073 are identical within 0.000001 m. The two distributions are not independent sources and must not be double-counted.
- Decision: use the standalone Microsoft layer as the primary broad-footprint candidate, with OSM retained separately for explicitly mapped building semantics, parts, and supplemental geometry. Microsoft does not classify occupancy; OSM residential landuse is neighborhood context only, not proof that each building is residential. Microsoft (CDLA Permissive 2.0), Overture (ODbL-1.0), and OSM (ODbL-1.0) remain separately attributed/licensed.
- The Microsoft acquisition and comparison pipeline is research-only at this point. No canonical world assets, browser runtime, or deployment were changed. Full integration still requires OSM residential-context reconciliation, persistent identity assignment, geometry/height QA, and tile-bake validation.

## Microsoft-to-OSM residential semantic context — research verified

- The Microsoft and OSM source snapshots were spatially reconciled without geometry or identity merging. The sidecar contains one row per Microsoft footprint and source references only.
- Initial run: 133,168 of 152,283 Microsoft footprints (87.448%) have a representative point within an OSM landuse=residential polygon. Within the city boundary, 100,913 of 113,349 footprints (89.029%) are in that residential context. This is neighborhood context, not an occupancy label.
- 14,712 Microsoft footprints have a mutual, unique OSM building match with IoU >= 0.8. Across city + context, explicit OSM tags classify 2,756 as residential, 707 as non-residential, 793 as ancillary structures, and 10,456 as unclassified. Within the city, the corresponding counts are 2,562, 644, 677, and 9,916. All other Microsoft footprints remain semantically unknown.
- Tag transfer is conservative: both sources must select each other as their unique best match, with IoU >= 0.8. Generic building=yes and missing tags are not interpreted as residential. Garages/sheds are ancillary, not automatically non-residential.
- The sidecar contains no geometry and is licensed ODbL-1.0 because it contains OSM-derived semantic relationships; Microsoft footprints remain a separate CDLA-Permissive-2.0 asset.
- This is a research-only overlay. It does not modify canonical world geometry or the browser runtime. The world schema still needs an explicit imagery_ml_estimate height method before Microsoft height values can enter canonical world features.

## Citywide source inventory — preflight complete

- Pinned Overture release: `2026-12-16.0`; public boundary: U.S. Census TIGER/Line 2026 St. Louis city (GEOID `29510`); acquisition context margin: 1,500 m.
- Broad buffered-bbox inventory: 241,767 parent buildings and 300 building parts. These are not exact City-limits totals. A separate polygon-filtered research snapshot is now available; its 4 m coordinate-operation uncertainty is recorded per feature and strict production EPSG:6344 processing remains a later gate.
- Parent buildings: 218,759 positive height attributes (90.483%), but 218,501 are attributed specifically to Microsoft ML Buildings and only 258 to OpenStreetMap. No per-source confidence values were supplied for the ML heights in this release. Floor counts occur on 4,117 parents (1.703%), all attributed to OpenStreetMap.
- Building parts: 143 height attributes and 195 floor-count attributes, all attributed to OpenStreetMap; 25 part heights exceed 150 m and require review.
- Attribute provenance now follows Overture JSON Pointers (for example `/properties/height`) through the research audit and preview source records. Missing source confidence remains missing; no synthetic confidence is assigned.
- Query-only NAD83-to-WGS84 bbox conversion reports 4.0 m operation accuracy and is used only for a generously buffered acquisition query. Exact clipping and production geometry must use the original Census boundary with the project's strict coordinate operation.
- The OSM preflight downloaded the 2026-12-28 Geofabrik Missouri snapshot (202,867,146 bytes), extracted the buffered AOI to 10,030,281 bytes with Osmium smart strategy, and passed `osmium check-refs` with zero missing way-node references. The aggregate inventory contains 57,734 building areas, 284 building parts, 70,052 highway ways, 1,323 railway ways, 13,193 landuse areas, 7,583 leisure areas, 3,835 natural areas, 304 water areas, and 65,153 tree nodes. Seventeen area objects have ring-quality warnings for later review.
- The combined Overture/OSM inventory is versioned at `research/results/citywide-data-inventory-2026-12-28.json`. Raw PBF and raw citywide feature geometry are not committed or promoted to runtime.
- A validated OSM semantic-geometry snapshot is now available as a 14-day GitHub Actions artifact: 289,815 valid features, 1,869,288 vertices, 19.95 MB compressed geometry, and 1,090 route/restriction relations (339 KB). It includes 70,526 network ways with source node IDs aligned to every line geometry; zero parser quarantine.
- The OSM export has 69,276 transportation lines, 1,285 railway lines, 57,717 building areas, 284 building parts, 13,190 landuse features, 15,617 leisure features, 65,177 vegetation features, 419 water areas, and other amenity/barrier/landmark layers. Address, contact, phone, email, username, user ID, and changeset fields are excluded.
- Of 818 turn-restriction relations, 813 have all member references present and 5 are incomplete. Of 235 route relations, 113 are complete and 122 are incomplete; 36/37 route_master relations are complete. Incomplete relations are preserved and flagged, not treated as usable routing constraints.
- Osmium reported 17 area-geometry build warnings. The PBF preflight also found 17 area ring-quality warnings, but zero invalid area-ring node references and zero invalid highway-way node references. All 289,815 emitted geometries passed the snapshot validator; warning-affected source areas are not counted as successfully exported.
- Overture/OSM identity reconciliation: 57,349 of 57,975 Overture OSM geometry source IDs (98.92%) match current OSM building features. 57,210 matched footprints have identical geometry (IoU 1.0); 139 differ, including 12 below IoU 0.8. 626 Overture OSM source IDs are absent from the current PBF snapshot and must not be discarded automatically.
- The current OSM extract has 368 building IDs without an exact Overture OSM source-ID match. 222 are spatial-overlap candidates (41 with IoU at least 0.8, 181 between 0.5 and 0.8); 146 have low/no overlap and are candidates for supplemental footprints. These are not automatic identity merges. Building-part IDs match 275/276 Overture parts; 9 additional OSM parts remain candidates.
- OSM source geometry and relation snapshots remain research inputs. The road graph has not yet been built, OSM-only building candidates have not been merged, and no source geometry has been promoted to the browser runtime.
- PRs #209–#212 established the citywide source strategy, per-property provenance, Geofabrik/PyOsmium preflight, and automatic validation. World-data tests, repository-wide tests, USGS source preflight, and the browser build passed. The live Geofabrik PBF preflight completed successfully and its aggregate artifact was published.
- PR #216 (merge commit `c0486fe6fde70da0dce50c3ece8d767f68edd5d3`) added the full reproducible Overture/OSM building reconciliation pipeline, a full-extract stale-ID audit, dual-tagged building/part regression coverage, bounded Geofabrik download retries, and `research/CITYWIDE_BUILDING_RECONCILIATION.md`. The latest full reconciliation workflow (run 52430854063) and world-data pipeline checks (run 52430861405) both passed. The 57,975 Overture OSM parent-source IDs partition into 57,349 exact matches and 626 absent from the full current PBF; the 57,717 OSM parent buildings partition into 57,349 exact matches, 222 spatial review candidates, and 146 supplemental candidates. For parts, 275/276 Overture IDs match exactly; nine additional OSM parts remain supplemental candidates and one Overture source ID is absent from the PBF. All stale source geometry is retained; no spatial candidates are automatically merged. These outputs remain research-only because geometry selection and independent source-position validation remain open. The 4 m figure belongs to the AOI acquisition bounding-box inverse-projection calculation, not building-geometry accuracy; source-specific operations into EPSG:6344 are 2.0 m for WGS84 ensemble (Overture/OSM) and 0.2 m for verified NAD83 EPSG:4269 after installing the NADCON5 grids.
- PR #217 (merge commit `649960a36568ec29370779ff246efc7242a6491b`) added the source-specific EPSG:6344 operation audit and pinned NOAA NADCON5 grid bundle. Four grid files totalling 95,308,700 bytes are SHA-256 pinned in `research/NADCON5_GRID_MANIFEST.json`, downloaded and verified in preprocessing CI, and not committed as binaries or loaded by the browser. Verified PROJ operation accuracies are 2.00 m for WGS84 ensemble (EPSG:4326/Overture/OSM), 0.20 m for NAD83 (EPSG:4269 and EPSG:26915), 0.15 m for NAD83(HARN) (EPSG:4152), 0.05 m for NAD83(NSRS2007) (EPSG:4759), and direct projection for NAD83(2011) (EPSG:6318). Three source-frame NGS controls match published NCAT transformations within 0.0006 m; these are transformation reproducibility residuals, not source monument accuracy. The latest world-data pipeline, repository-wide tests, and USGS preflight passed. No browser runtime or canonical geometry was changed; the Gateway Arch origin and source-feature positional accuracy remain unresolved.

## Browser runtime — downtown terrain, buildings, and roads

<badge status="prototype" /> **Controls, buildings, roads, and terrain promoter-verified.**

- Vite + TypeScript + Three.js WebGL runtime scaffold is in the repository.
- The first scene renders a parametric Gateway Arch exterior design-reference mesh in metre units, with a terrain mesh generated from the committed USGS elevation asset.
- WASD movement, Q/E vertical movement, Shift speed boost, drag-to-look, time-of-day slider, and live FPS/camera-position readouts are implemented.
- The Arch mesh follows published design parameters and is explicitly not an as-built survey reconstruction. Its placement is a local prototype; the exact geodetic Arch origin has not been resolved or applied.
- Strict TypeScript build, Vite production build, and deterministic Arch/clock unit tests passed in GitHub Actions run 52374695732.
- The preview includes a 512×544 terrain grid sampled from the 2017 USGS 1 m bare-earth DEM, plus 437 Overture parent-building footprints (138 plausible source-tagged heights extruded as unvalidated display values, 297 unknown heights footprint-only, 2 quarantined outliers) and Overture transportation road centerlines with class-based cartographic widths. Buildings and roads sample terrain elevations at their base. It does not yet include validated LiDAR building heights, a routable graph, or production tile streaming. Do not use this preview to claim citywide geographic coverage or validated building heights.

**Next acceptance gate:** implement the citywide exact-polygon compiler: clip source geometry to the Census boundary using the strict EPSG:6344 project operation, reconcile source duplicates, preserve property-level provenance, and integrate 3DEP terrain. Then build representative multi-resolution tiles and benchmark load, memory, and frame time. Navigation semantics remain a parallel task only where source topology supports verified directionality, access restrictions, and pedestrian connectivity; the current road-to-connector graph is not a complete routable graph. The Meshopt package-size and POSITION-precision benchmark is now complete. Meshopt reduces raw bytes but remains 23.85% larger for a single package and 37.93% larger for tiled delivery after gzip, so JSON remains the runtime format. Revisit browser decode/memory/frame testing only if a later representative production dataset or a measured runtime-performance case justifies the larger transfer package. Continue independent horizontal/height QA and production-origin resolution in parallel.


## Local map-data pipeline

- Source acquisition is isolated in the explicit Refresh local map datasets workflow.
- Generated building, road, terrain-header, terrain-binary, persistent-identity, semantic-graph, and connector-point assets are committed under public/data/ with content-addressed filenames and SHA-256 metadata.
- The browser fetches one local manifest and five same-site static assets (buildings, roads, terrain header, terrain data, and compressed identity registry); the 1.2 MB semantic graph and 694 KB connector point layer are loaded lazily only when a gameplay/navigation system requests them; a renderer-neutral runtime index then exposes road-to-connector membership, shared-connector road adjacency, and accepted connector positions. No external geospatial providers are called.
- Normal game deployment builds from committed files and does not reacquire geographic data.
- The manifest and package validator preserve source release, CRS, attribution, limitations, sizes, and checksums.
- Persistent gameplay identity registry schema 1.2.0 is generated and packaged with deterministic geometry-independent UUIDv5 IDs, source aliases, lifecycle/successor policy, feature-to-identity bindings, and fail-closed merge/split handling. Partial AOI refreshes retain missing identities rather than retiring them. The browser validates the registry and exposes a runtime index that resolves normalized feature IDs to persistent IDs; unknown or ambiguous lookups fail closed.
- Semantic world graph schema 1.1.0 is implemented with typed, evidence-backed relationships. The packaged downtown graph currently contains only source-backed road_uses_connector edges; it deliberately does not infer physical intersections, building/block membership, entrances, or pedestrian access. The builder validates endpoint types, identity references, deterministic edge IDs, duplicate/self edges, and evidence. A deterministic topology QA pass reports connector degree and road-feature components; the largest shared-connector component contains 2,970 of 2,986 road features.
- The persistent identity registry is part of the local map package as a gzip-compressed content-addressed asset. The refresh process verifies the prior registry against the previous manifest SHA-256 before preserving IDs. Its runtime resolver is unit-tested. The semantic graph now contains 10,280 evidence-backed road-to-connector relationships across 5,182 unique connector identities. A separate connector layer derives one 2D point for each connector by interpolating its normalized position along source road geometry; all 5,182 shared-reference checks pass the 5 cm consistency threshold (maximum spread 1.28 mm). These are Overture network connector nodes, not assumed physical intersections. Block, entrance, pedestrian-access, and physical-intersection relationships remain unpopulated pending evidence. No gameplay save system consumes persistent IDs yet.
- Current preview package: 437 buildings, 2,986 road features, 512×544 terrain, 8,605 persistent identities, 8,605 validated feature bindings, 10,280 semantic road-to-connector edges, and 5,182 derived connector points; seven content-addressed assets total 9.690 MB. The identity registry and semantic graph are independently gzip-compressed and verified against both compressed and decompressed SHA-256 values. The graph is not downloaded during ordinary scene startup. A reproducible JSON/GLB/3D Tiles/Meshopt candidate benchmark is documented in `docs/RUNTIME_GEOMETRY_FORMAT_BENCHMARK.md`; current JSON remains smaller after gzip when full semantics are included.

## Approved product baseline
- Browser-based, accurately scaled 3D Saint Louis explorer.
- Version 1: walk, fly, orbit landmarks, change time of day, and guided cinematic tour.
- No-cost development approach; use free/open-source tooling and free hosting tiers where technically and legally suitable.
- Stack direction: TypeScript + Vite + Three.js + WebGL 2; Python geospatial data pipeline; glTF/GLB for suitable 3D assets.
- World scale: 1 unit = 1 metre.
- Origin: ground-level midpoint between the Gateway Arch legs.
- Art direction: clean stylized realism.
- Production hosting: GitHub Pages. Pull-request preview hosting: Cloudflare Pages, subject to confirming free-tier limits and deployment behavior.
- Data priorities: OpenStreetMap primary for suitable vectors; Overture secondary after its exact license/schema is verified; USGS 3DEP for terrain/elevation/lidar; Saint Louis City and County open data as supplements.
- Geography expands outward in gated rings. Ring 5 (County-scale expansion) is a stretch goal.
- Performance goals: 60 FPS at 1080p on a midrange laptop at Medium; at least 30 FPS on integrated graphics at Low. These are goals to validate, not current achievements.

## Repository baseline
- Repository: https://github.com/aigamedev1984/STL
- Default branch: main.
- Stage 0 PR #1 merged by assistant using squash merge; merge commit: `57ddd6f22e6f9e62aa5ee861abcf693dba5b7000`.
- Missouri GRS/NOAA NGS control-point audit PR #208 merged by assistant using squash merge; merge commit: `446b3b62e9e36d3b98c54aeec0fbc9cbd2eff58e`. Research-only; no production geometry or browser runtime changed.
- Stage 0 established project-governance, architecture, research, data-governance, performance, and roadmap documents.
- Assistant is responsible for coding, repository operations, review, merging, and deployment. Promoter performs only browser/real-world verification that cannot be reliably done assistant-side.

## Stage 0 — Engineering Foundation
- [x] Establish engineering rules and project governance documentation.
- [x] Record approved baseline and unresolved technical decisions.
- [x] Define stage roadmap and verification labels.
- [x] Perform preliminary research/architecture audit.
- [x] Review, correct, and merge PR #1.
- **Validation:** documentation-only stage; application build/runtime tests were not applicable.

## Stage 1 — Downtown Feasibility Laboratory

### Verified source and accuracy
- [x] Query the 2017 St. Louis 3DEP WESM work unit: horizontal EPSG:6344, vertical EPSG:5703, GEOID12B, QL2, 1 m DEM.
- [x] Identify four AOI-intersecting LAZ tiles: 24,282,616 points and 108.54 MiB total; all four source assets returned HTTP 200.
- [x] Verify all four original LAS 1.4 headers by HTTP Range: LASF signature, LAZ compression, WKT record 2112, EPSG:6344 + EPSG:5703, file size, point count, and projected bounds agree with the VPC snapshot.
- [x] Review the official 2017 project accuracy report and NVA/VVA checkpoint tables:
  - Derived DEM overall: 60 points, RMSEz 0.040 m, 95% confidence 0.078 m, 95th percentile 0.079 m.
  - NVA: 35 points, RMSEz 0.037 m, 95% confidence 0.072 m, 95th percentile 0.079 m.
  - VVA: 25 points, RMSEz 0.044 m, 95% confidence 0.086 m, 95th percentile 0.080 m.
  - Unclassified swath NVA: 35 points, RMSEz 0.033 m, 95% confidence 0.064 m.
  - Calibration control table: 20 points, RMSEz 0.020 m, 95% confidence 0.035 m.
  - All stated project vertical limits are met. These are project-wide results, not per-tile/per-building guarantees.
- [x] Independently sample the 1 m DEM at all 35 NVA checkpoint locations: 35/35 valid, no NoData. Nearest-neighbor and bilinear requests returned identical values. RMSE 0.043492 m, mean bias -0.018872 m, MAE 0.033573 m, 95th-percentile absolute residual 0.084463 m, maximum absolute residual 0.089469 m.
- [x] Confirm source CRS: original LAS/VPC use EPSG:6344 + EPSG:5703/GEOID12B. ImageServer metadata advertises WKID 26915, but sample responses return Esri WKID 102384 (NAD83(2011)/UTM15N), consistent with EPSG:6344.
- [x] Review USGS 3DEP program terms. USGS states 3DEP products are free of charge and without use restrictions; the Science Data Catalog identifies 3DEP point clouds as public domain. Project FGDC XML itself records access/use as “Unknown”, which is preserved as a metadata limitation.
- [x] Exclude auxiliary data with separate restrictions: the St. Louis County grid has an explicit no-sharing condition; the project boundary shapefile has placeholder terms. NVA/VVA/calibration checkpoints remain internal QA only.
- [x] Preserve source terms, accuracy, checkpoint, and LAS-header evidence in versioned research summaries and workflow artifacts.

### Remaining Stage 1 gates
- [x] Query NOAA NGS for published survey-control marks within 2.5 km of the Arch-area search center. 26 records returned with valid positions. Only two have ADJUSTED horizontal positions (JC1598, ST LOUIS COURTHOUSE, 394.5 m away; JC1590, ST LOUIS BOHEMIAN CHURCH, 2,228.3 m away), both NAD 83(1997), position order 3. The other 24 are HD_HELD1 (4), HD_HELD2 (8), or SCALED (12), and are not suitable as precise horizontal controls. See `research/results/ngs-control-arch-area-summary.json`.
- [x] Transform all three candidate marks to NAD83(2011)/UTM15N using NGS NCAT. JC0188 transformed from NAD83(1986); the two spires transformed from Missouri's NAD83(1997:MO) HARN using NCAT's NAD83(HARN) input label. Transformation local errors: JC0188 0.0228 m latitude / 0.0191 m longitude; JC1598 0.0009 m / 0.0033 m; JC1590 0.0011 m / 0.0036 m. These are transformation errors only, not original survey-position accuracy. See `research/results/ngs-control-ncat-summary.json`.
- [x] Inspect 2017 LAZ returns around JC0188 (Arch subway headwall) and JC1598 (Old Courthouse dome ball) using transformed EPSG:6344 coordinates and original NGS datasheet descriptions. Main workflow run 52300801306 completed successfully; two checksum-verified source tiles were decoded (tiles 7448_4278 and 7433_4278). JC0188 has two class-2 ground returns within 3 m, with median elevation 135.858 m versus the 136.310 m disk elevation. The 0.452 m difference is consistent with the datasheet's statement that the disk is approximately 0.5 m above ground, but the ±3 m horizontal source position prevents exact monument identification; this is a ground-surface consistency check, not a direct benchmark residual. JC1598 has a high first return 0.246 m from its transformed position at 201.382 m, consistent with the dome/spire feature, but no published orthometric height is available. JC1590 remains outside the current approved tile inventory. See `research/results/ngs-control-lidar-inspection-summary.json`.
- [x] Complete the expanded Missouri GRS/NOAA NGS control-point audit (PR #208). The 10 km NGS search returned 157 marks: 22 with horizontal network accuracy, 13 with published horizontal order, 87 first-order vertical marks, and 37 second-order vertical marks. Strong horizontal candidates include AJ8307/AC8843 (0.74/0.95 cm at 95% confidence, stability B, 2019 recovery, 0.61 cm local relative accuracy) and nearby CSL-14/AA8574 (1.12 cm, 2021 occupation photo). The strongest local vertical reference is JC0188/A 311 on Arch grounds (NAVD 88 136.310 m, first class I, recovered 2026-07-29); JC0044/A 226 at Eads Bridge and JC0192/V 205 at the U.S. Courthouse provide recent nearby first-class vertical ties. These are candidates, not accepted production checkpoints. Full report: research/MISSOURI_GRS_CONTROL_AUDIT.md.
- [ ] Perform independent horizontal/geometric checks. The 2017 accuracy report provides only qualitative visual checks on selected points, not a numeric horizontal accuracy statistic. The new NGS/MDA control network supplies candidate checkpoints, but no independent residual-based validation has yet been run against the canonical city geometry.
  - MSDIS Missouri 2023/2024 statewide six-inch imagery is a licensed visual QA source (0.15 m pixel size, CC BY 4.0), not a height source. Seamline geometry confirms the Arch/downtown AOI acquisition date 2024-02-23. The statewide 2024 accuracy workbook has 60 checkpoints and recomputed NSSDA 95% horizontal accuracy of 0.539 m (RMSEr 0.311 m), but its single `St Louis` checkpoint is not explicitly the City and is ~25.87 km from the Arch; there is no downtown-local checkpoint. The workbook's E/N coordinate columns appear reversed, so radial metrics are usable but axis-specific RMSE labels need source clarification. Both 512 m Arch and Old Courthouse samples were exported via NCAT at 0.14997 m/pixel; five-point identify checks confirmed primary 15 cm coverage. Live overlays passed (run 52316904655): 11 OSM/11 Overture footprints at the Arch and 76/75 at the Courthouse. Visual review found no obvious gross shape/orientation mismatch at overview scale. This does not establish positional accuracy; the WGS84-to-EPSG:26915 operation reports 4 m accuracy and the imagery has no downtown-local checkpoint. Follow-up source diagnostics are being added to investigate the one unmatched OSM parent way and one unmatched building-part way, and to inspect current tags/versions for all 32 Arch parts. The separate City STL_ORTHO2024 service has blank access/license metadata and is not approved. See `research/results/missouri-2023-2024-imagery-qa-source.json`.
- [x] Run the pinned Overture 2026-12-16.0 AOI query and review local height/floor/roof coverage, source distribution, geometry counts, part relationships, and ODbL provenance.
- [x] Inspect all Overture features flagged for extreme height/floor/roof values and preserve bbox/source metadata. The 192 m OSM-tagged feature is spatially matched to the Gateway Arch (32 linked building parts); its 63-floor tag is rejected. A 0.027 m Microsoft ML height is rejected; one conflicting roof-height value is quarantined.
- [x] Compare raw OSM and pinned Overture source IDs for the same AOI: all 433 Overture parent-building OSM source IDs and all 66 building-part source IDs exist in current OSM. Raw OSM coverage is 99.77% for buildings (433/434) and 98.507% for parts (66/67). One raw parent and one raw part are not represented in Overture source records; three parent source versions differ. See `research/results/osm-overture-2026-12-16-source-id-comparison-summary.json`.
- [x] Compare OSM and pinned Overture polygon geometry for 433 parent buildings and 66 building parts. All 499 pairs have IoU >=0.98; all geometries are present and valid before repair. Median IoU is 1.0 for both groups; the largest parent difference is IoU 0.997443 / 1.38 m Hausdorff. This is source-geometry preservation, not independent positional accuracy, because Overture cites the same OSM objects. See `research/results/osm-overture-2026-12-16-geometry-comparison-summary.json`.
- [ ] Review the two raw OSM objects absent from Overture source records (`way:1349287640` and `way:481119267`) and validate selected footprints against independent LiDAR/ground evidence.
- [x] Resolve duplicate point-to-footprint assignment in overlapping selected polygons. PR #44 uses the smallest containing footprint, with stable footprint-index tie-breaking, preserves raw duplicate diagnostics, and uses a vectorized NumPy path for million-point chunks. PR CI passed the standard suite, isolated spatial dependencies, and roof extraction tests.
- [x] Review the complete extraction call path after PR #44. PR #46 initializes the overlap accumulators and per-footprint area lookup; added an end-to-end synthetic LAS test that executes `extract_footprint_returns`, verifies unique candidate counts, and confirms ground references. Isolated CI ran 11 roof-extraction tests successfully.
- [x] Rerun the checksum-verified live roof-candidate experiment after the overlap and integration fixes. Run 52291011691 completed on all four source tiles. The correction removed 42,289 duplicate matches, leaving 1,222,983 unique candidates; 72.727% had a ground reference within 15 m. Of 167 footprints with at least 20 ground-referenced candidates, 108 (64.67%) were within 5 m and 137 (82.04%) within 10 m of explicit Overture heights; median p95 difference +1.906 m, with extreme outliers. For the Arch, 31/32 parts had support, 21/31 were within 5 m, four had near-ground candidate heights, and one had no support. Research-only; no production heights approved. See `research/results/usgs-2017-footprint-roof-candidate-overlap-resolved-summary.json`.
- [ ] Investigate the four anomalous Gateway Arch parts and extreme building-height residuals, and compare selected ordinary buildings against independent height references.
- [ ] Define and version the reproducible Arch/downtown AOI and source inventory before baking.
- [x] Run the isolated chunked LAZ inventory against all four AOI tiles; 24,282,616 points decoded successfully in one-million-point chunks, with download checksums and VPC/header bounds validated. Ground points (class 2) are present in all tiles, but no building points (class 6) occur. Class 17 is bridge deck, not building. See `research/results/usgs-2017-lidar-point-inventory-summary.json`.
- [x] Run the first footprint-constrained roof-candidate experiment. The live run evaluated 451 selected footprints, with 31 parent footprints skipped for insufficient LiDAR coverage. Of 168 footprints eligible for comparison with explicit Overture heights, 106 candidate p95 values were within 5 m and 137 within 10 m; the median difference was +2.024 m, but outliers ranged from -122.274 m to +101.81 m. The Gateway Arch had 31/32 parts with at least 20 ground-referenced returns; 20/31 p95 values were within 5 m of Overture heights, while four parts produced near-ground p95 values and one had no candidate returns. The experiment also found 42,289 duplicate point-to-footprint matches and 27.337% of candidate matches lacked ground support within 15 m. These results are feasibility evidence only. See `research/results/usgs-2017-footprint-roof-candidate-summary.json`.
- [ ] Benchmark OGC 3D Tiles/glTF against a custom documented tile format using the same sample content.
- [ ] Execute the comparative benchmark using identical pinned content across formats and 256 m / 512 m / adaptive hierarchy. Protocol: `research/TILE_BENCHMARK_PROTOCOL.md`; no format or tile size is approved yet.
- [ ] Benchmark 256 m, 512 m, and hierarchical tile strategies; do not commit to a production tile size before measurements.
- [ ] Establish measured browser load, memory, rendering, and streaming results before committing to production architecture.
- [ ] Validate Cloudflare Pages preview deployment and limits.
- [ ] Establish a representative real-GPU benchmark environment; CI results alone are not GPU performance evidence.
- [ ] City Assessor geometry/height data remain excluded from public runtime outputs unless a clearly applicable redistribution license is established. No permission outreach or email requests will be made; use public Overture/OSM/3DEP data and explicit procedural simulation for gaps.

## Stage 1 evidence files
- `research/results/usgs-2017-arch-aoi-vpc-inventory.json`
- `research/results/usgs-2017-aoi-laz-header-inspections.json`
- `research/results/usgs-2017-accuracy-report-summary.json`
- `research/results/usgs-2017-source-terms-summary.json`
- `research/results/usgs-2017-lidar-point-inventory-summary.json`
- `research/results/osm-overture-2026-12-16-source-id-comparison-summary.json`
- `research/results/osm-overture-2026-12-16-geometry-comparison-summary.json`
- `research/results/usgs-2017-footprint-roof-candidate-summary.json`
- `research/results/ngs-control-lidar-inspection-summary.json`
- `research/results/missouri-2023-2024-imagery-qa-source.json`
- Overture 2026-12-16.0 AOI feature inventory is preserved in the main-branch workflow artifact; compact metrics, the Gateway Arch match, outlier decisions, and provenance are in `research/results/overture-2026-12-16-arch-downtown-summary.json`.
- Main-branch GitHub Actions artifacts preserve the full source inventory and parsed report output for 30 days; compact evidence summaries are committed in the repository.

## Stage 1 tooling
- Routine CI runs the standard-library unit suite and the live WESM preflight query.
- Full LAS-header and accuracy/checkpoint inspections are opt-in through merge-title refresh tokens to avoid redundant public-source downloads and rate limits.
- Latest verified research suite: 59 standard tests, 5 dedicated OSM/Overture geometry tests, and 6 dedicated LiDAR roof extraction tests passed in PR #41. The opt-in main-branch LAZ run (52208246101) decoded all 24,282,616 points across four tiles; each download matched the VPC byte count and SHA-256 was recorded, decoded point counts matched VPC, and LAS bounds matched VPC within 5 cm. The combined classification is 63.242% unclassified (class 1), 30.940% ground (class 2), 2.150% water (class 9), 3.569% bridge deck (class 17), 0.059% low-point noise (class 7), and 0.039% rail (class 10). No class 6 building points were present. The new compact summary is committed. The inspector now records the actual installed laspy/lazrs/pyproj versions and names the LAS classes instead of hard-coding an incorrect lazrs version string. The raw OSM-versus-Overture source-ID comparison is complete and committed. It matched 433/433 parent OSM source IDs and 66/66 building-part source IDs; one raw OSM object in each category is not represented in Overture source records. Three parent source versions differ. Polygon geometry comparison is complete: all 499 matched source pairs have IoU >=0.98. This confirms preservation of the linked OSM geometry, not independent accuracy.

## Current blockers / risks
- Horizontal accuracy is not numerically quantified by the 2017 report; independent geometric QA remains.
- The 2017 data are project-wide and do not guarantee every individual building's height or shape.
- Independent 2012 USGS St. Louis LiDAR is a separate historical acquisition (2012-01-29 through 2012-02-01; 2.10 points/m² reported by OpenTopography). A partial header inventory found tile 000054 intersecting the Arch/downtown AOI: 30,938,612 points in a 97,509,996-byte compressed LAS 1.2 / point-format-1 file. Original USGS FGDC metadata for tile 000054 (SHA-256 `03299b3f7933dd0ca381029fd0138ccf9c0d6d06abbbe80467d7155bb4976325`) confirms horizontal NAD83 / UTM zone 15N, but gives vertical accuracy as N/A, omits the vertical datum, and records processing lineage as unknown. Its use constraints disclaim accuracy warranties; access constraints are listed as None and fees as NONE, but no explicit project-specific license statement is supplied. The metadata for tile 000055 and complete AOI tile coverage remain unverified due HTTP 429 rate limiting. No point records were decoded and no heights were derived. The 2012 source remains research-only and is not eligible for vertical height comparison. See `research/results/usgs-2012-lidar-header-inventory-partial-summary.json` and `research/results/usgs-2012-tile-000054-metadata-summary.json`.
- City Assessor redistribution requires written permission.
- Overture AOI coverage is verified, but only 32.0% of parent building features have explicit heights; the remaining buildings require lidar-derived or clearly labeled estimates. The identified Microsoft sub-metre height is rejected and the roof-height conflict quarantined.
- The 2017 downtown LAZ tiles contain no class 6 building points. Class 1 returns are unclassified and cannot be assumed to be buildings; footprint-constrained extraction and QA are required before deriving heights.
- OSM/Overture source-ID and polygon geometry comparisons are complete, but they are not independent positional validation because Overture cites the same OSM objects. LiDAR/ground validation is still required.
- Tile format and dimensions remain experimental.
- Cloudflare Pages preview and real-GPU performance are not yet validated.

## Next action
The live cross-collection/union audit is complete. OSM parent way 1349287640 is a two-level residential polygon (2,011.803 m²); its best Overture parent candidate is an 87 m / 28-level feature with IoU 0.614812, and all same-type Overture parent polygons cover only 61.481% of the OSM polygon. This is an unresolved footprint/classification/vertical relationship, not an exact duplicate. Do not auto-merge. OSM Hilton West Tower part way 481119267 is a 69 m / 22-level building part with 0% same-type Overture BuildingPart coverage. Overture parent polygons cover 99.998% of its plan footprint, but the hotel parent's 8.235 m height is not a valid tower height; this is a vertical segmentation/semantics gap.

The NOAA NGS 5 km search found 61 valid marks, including six adjusted NAD83(2011) controls with 95% horizontal network accuracy estimates of 0.91–1.48 cm. Three good-condition Missouri sidewalk disks (AA8572, AA8573, AA8574; last recovered 2011) and one Illinois candidate (DF7917; last recovered 2002) are candidates only. Their network accuracy is not orthophoto identification accuracy. All four are outside the current LiDAR tile inventory. Export 256 m MSDIS samples around each and visually inspect the monument or recovery ties; do not accept any as a checkpoint without positive identification.

The 2024-02-23 MSDIS overlays were successfully exported and inspected: Arch sample 11 OSM / 11 Overture footprints; Old Courthouse sample 76 OSM / 75 Overture footprints. No obvious gross mismatch appears at overview scale. This is qualitative visual QA only: the WGS84-to-EPSG:26915 operation reports a 4 m accuracy estimate and there is no downtown-local surveyed checkpoint. The official OSM API parent-relation CLI initially failed under direct script execution because Python did not include the repository root on sys.path. A sibling-module import fallback is being added; relation membership remains unresolved until that corrected run returns data.

The Gateway Arch has a separate NPS/Osserman mathematical design reference in `research/results/gateway-arch-design-reference-summary.json`: 630 ft overall height/width, equilateral triangular section tapering from 54 ft at base to 17 ft at apex, flattened/weighted-catenary centroid curve, linear area taper, and 142 construction sections. Use a dedicated research-only landmark pipeline; this is not an as-built survey and is not approved runtime geometry.

Next execution sequence:
1. Treat the three Missouri control imagery exports as completed, but not accepted checkpoints. The 256 m samples around AA8572, AA8573, and AA8574 were visually inspected from the successful workflow #236 artifact. None provides an unambiguous monument or recovery-tie identification at overview scale; do not use them to claim independent horizontal accuracy. See `research/results/ngs-control-imagery-visual-inspection-2026-12-28.md`.
2. The official OSM API parent-relation audit now completed successfully in workflow #236. It returned no parent relations for any of the six queried focus ways (including ways 1349287640, 313319770, 481119267, 108704211, 307094662, and 481119266), with zero API errors. This settles only explicit parent-relation membership for those queried ways at query time; geometric containment remains a separate spatial association and must not be reinterpreted as OSM relation topology. See the run artifact `osm-parent-relations.json`.
3. Review the generated Arch mesh envelope and cross-section orientation against authoritative engineering drawings and independent survey evidence; only then consider a runtime landmark asset.
4. Continue independent horizontal/geometric QA using a better-identifiable independent reference or surveyed checkpoints; the three NGS orthophoto samples did not supply positive monument identification.
5. Execute the reproducible benchmark defined in `research/TILE_BENCHMARK_PROTOCOL.md`; use identical pinned content across formats and spatial strategies. Measure browser streaming, memory, rendering, failure recovery, and deployment behavior.

Do not begin production city-data baking or runtime integration until source, accuracy, format, performance, and deployment gates are documented.


### Pinned building-geometry packaging input
- [x] Confirmed the Overture inspector retains full parent-building geometry in its feature audit; a deterministic exporter now creates GeoJSON plus a provenance/checksum manifest from that pinned report.
- [x] Run the pinned Overture geometry export from release `2026-12-16.0` / schema `v2.1.0`: 437 parent-building features, all 437 with geometry, zero duplicate IDs, and only valid Polygon/MultiPolygon geometries accepted by the exporter. GeoJSON SHA-256: `5a693512b06178cdc5896c7efadb08d1b8971fbde2d4fe0e83384550d3b6c062`; feature-ID-set SHA-256: `d5b56b07d37d3b3b70df51e851fe723a70a2b9986c8ba7c60d4c9fd1f0e89503`. Workflow run `52336283531` passed and uploaded the GeoJSON, manifest, and source report as artifact `18065583941` (30-day retention). Keep output in workflow artifacts, not normal Git history.


## Building-height coverage and next implementation focus
- **Current evidence:** pinned Overture release 2026-12-16.0 / schema v2.1.0 contains 437 parent buildings with geometry; 140 have explicit parent heights (32.037%). Of 66 building parts, 54 have explicit heights (81.818%). These are coverage statistics, not validation rates.
- **Decision:** no fabricated dimensions and no silent floor-count conversion. Preserve unknown height as unknown. Each selected height must carry its feature-level source lineage, method, confidence class, uncertainty, vertical reference, validation status, and rejection history.
- **Recovery order:** validated LiDAR roof-minus-ground measurement; independently sourced authoritative height with verified units/method/redistribution rights; validated OSM/Overture source-tagged height; locally calibrated floor-count estimate; finally a visibly labelled low-confidence contextual estimate where appropriate. Parent/part topology must be resolved before transferring or inheriting values.
- **Important exclusions:** Gateway Arch remains a dedicated landmark model; do not use its 63-floor tag. City Assessor height fields remain excluded from public data pending written permission and missing technical metadata. Do not validate a LiDAR-derived height against the same LiDAR surface used to derive it.
- **Sequencing:** finish and validate the engine-neutral world schema, coordinate transforms, tile ownership/streaming contracts, and build/bake framework before citywide massing production. Height recovery continues as a separate Stage 1 research workstream. A controlled GLB/tile benchmark can proceed only with identical, explicitly classified geometry across candidates; no runtime integration or accuracy claim is authorized yet.


## Engine-neutral world schema foundation
- [x] Define versioned dataset envelope and local [east, north, up] metre coordinate contract, independent of Three.js.
- [x] Preserve EPSG:6344 as horizontal project CRS; do not guess the Gateway Arch ground-level origin coordinates. Dataset validation permits only an explicit unresolved origin until evidence-backed coordinates are established.
- [x] Require stable unique feature IDs, geometry, provenance/license records, and explicit building-height method/confidence/review state.
- [x] Add standard-library validator and regression tests for finite coordinates, polygon closure, provenance, duplicate IDs, origin evidence, and height-confidence rules.
- **Automated validation:** pending PR CI. This is a schema foundation, not a completed world pipeline or runtime.


## Coordinate transformation framework (2026-12-28)
- [x] Add an isolated, renderer-independent source-to-project/local-coordinate transform using pinned pyproj 3.8.0.
- [x] Enforce EPSG:6344 metre output, explicit axis ordering, finite inputs/outputs, evidence-backed resolved origin, and matching vertical CRS metadata.
- [x] Record transformation operation, accuracy metadata, source/target CRS, and dependency version in deterministic reports.
- [x] Add regression tests and execute them in the isolated projection dependency environment during PR CI.
- **Limit:** no vertical datum conversion is implemented; mismatched vertical references are rejected. The actual Gateway Arch origin remains unresolved, so no production dataset can yet be transformed into local coordinates.


## Deterministic tile ownership contract (2026-12-28)
- [x] Define a renderer-neutral global EPSG:6344 tile grid with half-open bounds and deterministic floor-based tile indices.
- [x] Require one owner per stable feature ID, a versioned representative-point anchor, exact tile membership, and source-snapshot feature-ID-set hash.
- [x] Validate tile IDs/bounds, payload path safety, SHA-256 metadata, duplicate/missing ownership, and optional on-disk payload checksums.
- **Limit:** tile size, hierarchy, payload format, geometry clipping, and runtime streaming are not selected or implemented. This contract does not create city geometry.


## Geometry transformation contract extension (2026-12-28)
- [x] Add vectorized transformation for 3D Point, MultiPoint, LineString, MultiLineString, Polygon, and MultiPolygon coordinates, preserving nesting and feature metadata.
- [x] Validate programmatically supplied origin objects, including evidence and finite coordinates.
- [x] Require resolved world-dataset origins to declare EPSG:6344 horizontal CRS and explicit vertical CRS; add schema tests.
- **Limit:** no vertical datum conversion, topology repair, source-accuracy assertion, or production origin selection.


## Reproducible bake manifest foundation (2026-12-28)
- [x] Define canonical content-addressed build identity over pipeline/schema versions, source snapshots/licenses/checksums, world dataset hash, coordinate operations, resolved origin evidence, tile manifest, and settings.
- [x] Require deterministic sorted source/operation/output inventories and per-output size/SHA-256 metadata.
- [x] Add optional on-disk output verification with path traversal protection.
- [x] Enforce a production bake gate requiring the independently resolved Gateway Arch origin and rejecting ballpark transformations.
- **Limit:** no geometry baker, payload format, tile size, production origin, or runtime streaming system is implemented.


## Deterministic owner-tile geometry baker (2026-12-28)
- [x] Add a Shapely/GEOS-based deterministic owner-tile baker for validated local-coordinate world datasets.
- [x] Use polygon point-on-surface, line length midpoint, and point representative ownership anchors; restore project EPSG:6344 coordinates through the resolved origin.
- [x] Emit canonical sorted JSON payloads, ownership manifest, SHA-256 payload checksums, and bake report.
- [x] Verify manifest and payload bytes using the existing tile validator.
- **Limit:** full feature geometries remain in owner tiles; no clipping, seam fragments, LOD, 3D Tiles, or runtime streaming. This is a research baseline only.


## Reproducible bake integration (2026-12-28)
- [x] Require complete source snapshot/license/checksum and coordinate-operation metadata as explicit bake inputs.
- [x] Emit STLBakeManifest with canonical build ID and validate listed output bytes.
- [x] Include bake-manifest digest and build ID in bake report.
- **Limit:** provenance records must be supplied by trusted preprocessing; the baker does not fabricate source or transform evidence.


## Geometry clipping primitive (2026-12-28)
- [x] Add 3D GeoJSON polygon/line/point clipping against tile rectangles using Shapely/GEOS.
- [x] Preserve interpolated Z values at cut edges and reject output fragments that lose Z.
- [x] Add partition QA for missing coverage and positive-dimensional overlap.
- [x] Add isolated spatial-dependency CI tests for seams, Z interpolation, gaps, overlaps, and boundary-only contacts.
- **Limit:** clipping is not integrated into owner-tile payloads; ownership, fragment references, and streaming remain unchanged.



## Tile fragment payload contract (2026-12-28)
- [x] Define schema 1.1 owner metadata and per-tile geometry fragment records.
- [x] Add deterministic fragment identity and canonical owner references.
- [x] Permit fragment-only tiles with no locally owned feature metadata.
- [x] Add source-backed partition validation for missing coverage, overlap, owner metadata duplication, and invalid references.
- **Limit:** validator-only baseline; production baker continues emitting schema 1.0 until atomic integration and bake-manifest updates are complete.


## Integrated tile fragments (2026-12-28)
- [x] Migrate the deterministic baker to payload schema 1.1.0.
- [x] Store semantic feature metadata once in the canonical owner tile, without duplicate source geometry.
- [x] Emit deterministic per-tile geometry fragments and owner references.
- [x] Partition MultiPoint components by half-open tile ownership.
- [x] Validate fragment partition, no positive-dimensional overlap, unique metadata ownership, and source feature ID agreement before finalizing the bake manifest.
- [ ] Run full spatial CI and review seam/geometry edge cases before merge.



## Geometry LOD foundation (2026-12-28)
- [x] Add deterministic whole-feature topology-preserving simplification.
- [x] Add monotonic LOD tolerance validation and 2D Hausdorff error-budget checks.
- [x] Preserve geometry type, validity, and 3D coordinate values.
- [x] Add isolated spatial-dependency tests for lines, polygons, points, deterministic output, invalid tolerances, and 2D rejection.
- **Limit:** LODs are not yet integrated into the tile baker or runtime; the 0.5/2/8 m tolerances are provisional research defaults.


## LOD-to-fragment integration (2026-12-28)
- [x] Generate complete-feature LODs before tile clipping.
- [x] Store lod0–lod3 geometry per fragment.
- [x] Validate each LOD fragment partition against independently regenerated whole-feature LOD geometry.
- [ ] Measure payload growth and compression trade-offs before choosing runtime packaging.
- [ ] Add camera-distance LOD selection only after visual calibration.


## Tile spatial index foundation (2026-12-28)
- [x] Deterministic tile coordinate lookup and eight-way neighbor graph.
- [x] Half-open point-to-tile resolution and AABB tile query.
- [x] Reject malformed tile coordinates, bounds, and duplicate cells.
- [ ] Integrate index artifact into bake manifest and streaming package.
- [ ] Add runtime prioritization, request scheduling, cancellation, and cache policy.


## Spatial index bake artifact and payload baseline (2026-12-28)
- [x] Emit deterministic `tile-spatial-index.json` from the canonical tile manifest.
- [x] Include spatial-index path, schema, SHA-256 and byte count in reproducibility outputs.
- [x] Report deterministic gzip size per tile and aggregate totals.
- [x] Report canonical uncompressed geometry byte sums per LOD.
- [ ] Split LOD resources only after package-level network/cache benchmarks establish a benefit.


## Tile residency planning foundation (2026-12-28)
- [x] Deterministic distance-based tile selection with stable tie-breaking.
- [x] Optional importance weights and mandatory pinned tiles.
- [x] Explicit load/eviction candidates and bounded tile-count budget.
- [ ] Add frustum/visibility filtering in the renderer adapter.
- [ ] Add asynchronous request scheduler, cancellation, retries, byte-budget cache and GPU lifecycle.


## Byte-budgeted resource cache policy (2026-12-28)
- [x] Add deterministic cache selection using caller-supplied resident-memory byte estimates.
- [x] Prioritize mandatory pinned resources, then requested resources in explicit priority order, then resident resources by last-used sequence.
- [x] Account for memory reserved by in-flight loads before admitting additional resources.
- [x] Emit explicit load, eviction, and deferred resource lists; reject unknown IDs, invalid byte values, and pinned over-budget states.
- **Limit:** policy only. It does not measure heap/GPU memory, perform I/O, cancel requests, mutate a cache, or dispose renderer resources. Resource byte estimates and in-flight reservations must come from a future runtime adapter. See research/TILE_RESOURCE_CACHE_POLICY.md.


## Deterministic resource request scheduler policy (2026-12-28)
- [x] Add bounded-concurrency request planning in caller-supplied priority order.
- [x] Identify obsolete in-flight requests for cancellation and preserve still-desired work.
- [x] Define deterministic request IDs, retry limits, retry deadlines, and capped exponential backoff.
- [x] Reject late completions unless the exact request identity remains active and its resource is still desired.
- **Limit:** policy only. The browser runtime must execute fetch/abort, persist state, classify errors, validate payloads, and own decode/GPU lifecycle. See research/TILE_RESOURCE_REQUEST_SCHEDULER.md.


## Independent tile LOD resources (2026-12-28)
- [x] Upgrade tile payloads to schema 1.2.0: retain owner metadata and base geometry only.
- [x] Emit one independently addressable, source-snapshot-bound LOD resource per tile and declared LOD.
- [x] Include resource paths, byte counts, and SHA-256 checksums in tile payload references and the reproducible bake output inventory.
- [x] Validate resource identity, integrity, fragment references, and complete source-derived geometry partitions at every LOD.
- [x] Report raw and deterministic gzip sizes for tile payloads, individual LOD resources, and combined package totals.
- **Limit:** selective resource fetching and runtime LOD selection are not implemented. Gzip sizes are local estimates, not HTTP measurements. See research/DETERMINISTIC_TILE_BAKER.md.


## Screen-space tile LOD selection policy (2026-12-28)
- [x] Add a renderer-neutral selector based on projected pixel error, viewport height, vertical FOV, and camera-to-tile distance.
- [x] Select the coarsest declared LOD that satisfies a caller-supplied pixel-error budget.
- [x] Add hysteresis margins to reduce rapid LOD oscillation during movement.
- **Limit:** policy only. The runtime must provide conservative distances, per-tile previous LOD state, resource requests, transitions, and GPU lifecycle. LOD tolerances remain provisional until visual calibration. See research/TILE_LOD_SELECTION_POLICY.md.


## LOD package byte comparison (2026-12-28)
- [x] Reconstruct the legacy monolithic v1.1 tile payload from the exact same bake inputs and geometry fragments.
- [x] Compare legacy all-LOD bytes with v1.2 base-plus-one-selected-LOD bytes for each declared LOD.
- [x] Report raw and deterministic gzip totals and deltas for selected-LOD and all-LOD downloads.
- **Limit:** packaging-only comparison. It excludes HTTP/CDN behavior, browser decoding, GPU memory, and frame time; no end-to-end performance conclusion is claimed.


## Gateway Arch origin resolution — open data gate
- The approved anchor remains the ground-level midpoint between the north and south Arch legs; projected EPSG:6344 coordinates and EPSG:5703/GEOID12B elevation remain unresolved.
- NPS design dimensions are not a georeferenced as-built survey and must not be used alone to assign the origin.
- The NPS Gateway Arch Drawings collection (1938–1987) includes general surveys, topographic/grading records, construction drawings, master plans, and as-built material. The full finding aid is available through NPS Archives; written permission is required before unpublished materials are published or exhibited.
- NGS mark JC0188/A 311 is a first-order class I NAVD 88 benchmark physically on Gateway Arch grounds, set in the east end of the pedestrian-subway headwall connecting the Arch legs, about 75 ft north of the north corner of the south leg. Its NAVD 88 height is 136.310 m; it was recovered GOOD on 2026-07-29. A 2015 NGS location photograph shows the mark with an Arch leg in view. Its horizontal position is handheld-GPS, approximately ±3 m; it is a strong vertical/site tie, not a horizontal origin.
- Nearby vertical controls include JC0044/A 226 at the Eads Bridge west abutment (first class I, NAVD 88 138.167 m, stability B, recovered 2026-05-16) and JC0192/V 205 at the U.S. Courthouse (first class I, NAVD 88 142.695 m, stability B, recovered 2024-09-11). Their horizontal coordinates are approximate; use heights and physical descriptions for vertical QA only.
- Regional horizontal-control candidates include AJ8307/CPS A and AC8843/CPS Control Point C at St. Louis Downtown-Parks Airport (0.74 cm and 0.95 cm 95% horizontal network accuracy, stability B, recovered 2019; 0.61 cm local relative accuracy). Airport access may require permission. Nearby Missouri-side CSL-14/AA8574 is 1.12 cm, stability C, and has 2021 occupation photographs. These remain research candidates pending source/monument verification.
- The MDA CSL-12/13/14 station sheets match superseded NAD 83(1997) positions. Comparing their published NAD 83(1997) and NAD 83(2011) coordinates shows an approximately 6.5 cm horizontal difference. The generic EPSG:26915 label does not identify the source realization; MDA must confirm the layer datum/epoch and current coordinates. MDA service licenseInfo is blank, so reuse terms also require written confirmation.
- **Next user-only gate:** send the prepared requests to the Missouri Land Survey Program (current recovery/datum/license confirmation) and NPS Archives (Gateway Arch as-built/site-control drawings and reuse permission). Then derive the two ground reference points, transform them into EPSG:6344, compute their midpoint, derive ground elevation in the documented vertical reference, and retain uncertainty. Until then, do not use a map pin, bounding-box midpoint, or design-only estimate as the resolved origin.
- Research note: research/GATEWAY_ARCH_ORIGIN_RESEARCH.md and research/MISSOURI_GRS_CONTROL_AUDIT.md.


## Floor-count height calibration audit (2026-12-28)
- [x] Add a standard-library research audit for local floor-count/height paired records.
- [x] Exclude mixed-source records, the Gateway Arch, and parent records replaced by available building parts.
- [x] Report robust overall/subtype metres-per-floor models and leave-one-out internal consistency.
- [x] Emit only low-confidence, unreviewed candidate estimates with empirical ranges; never mark them production-eligible.
- **Limit:** calibration uses OSM-derived source attributes and is not independent validation. Actual pinned-snapshot results must be reviewed before considering this fallback. See research/FLOOR_COUNT_HEIGHT_CALIBRATION.md.


### Floor-count calibration result — fallback rejected for current AOI (2026-12-28)
- [x] Run the audit against the pinned Overture 2026-12-16.0 AOI.
- [x] Measure 49 valid OSM-only height/floor pairs after strict exclusions.
- [x] Quantify leave-one-out performance: MAE 7.021 m, p90 absolute error 14.615 m, only 48.98% within 5 m.
- [x] Check subtype models; commercial, residential, and unspecified groups also fail conservative screening.
- [x] Add a hard quality gate so poor models emit zero candidate heights.
- **Decision:** do not use floor-count estimates to fill the downtown height gap. The 193 floor-only features remain unknown until supported by LiDAR/independent authoritative sources. See research/FLOOR_COUNT_HEIGHT_CALIBRATION.md.


### Committed floor-height audit summary and quality gate
- [x] Preserve the pinned input hash, workflow/artifact provenance, coverage, overall and subtype leave-one-out metrics in research/results/floor-height-calibration-summary.json.
- [x] Add source-input SHA-256 to generated audit reports.
- [x] Verify the next pinned Overture refresh against the committed summary; fail closed if the input hash, calibration sample, error metrics, or zero-candidate decision changes.
- **Decision remains:** no floor-count height fallback for the current downtown AOI.


## CityWorks building-layer research (2026-12-28)
- [x] Identify the CityWorks BUILDINGS polygon layer and verify advertised height, eave, roof-form, base-elevation, and roof-direction fields from public service metadata.
- [x] Record its advertised CRS, extent, and lack of Z-enabled geometry.
- [x] Identify the City's no-redistribution-without-written-permission terms.
- [x] Identify an Assessor Buildings layer with the same height/roof field family; independent lineage is not established.
- [ ] Obtain written City permission explicitly covering research retention, derivative building geometry, and public browser-game distribution.
- [ ] Obtain units, vertical datum, height reference definition, measurement method, accuracy, acquisition date, update cadence, and source lineage.
- [ ] Only after the preceding gates pass, run a bounded downtown pilot and independent LiDAR validation.
- **Hard gate:** no CityWorks feature records have been downloaded or ingested into STL. Public endpoint access is not redistribution permission. See research/CITY_BUILDING_LAYER_VALIDATION.md.


### CityWorks bounded building-layer pilot
A capped query tool inspects the CITYWORKS/CW_PRINT BUILDINGS layer over the Arch/downtown AOI. It emits aggregate field completeness/distributions and geometry counts only; feature IDs, addresses, raw attributes, and geometries are excluded from output. Units, height semantics, vertical datum, accuracy, and lineage remain unverified. No source records are committed or attached as public artifacts. Production eligibility remains false.


### CityWorks first live aggregate result (2026-12-28)
The capped query returned 177 polygon features (167 Existing, 10 Demolition) in the downtown AOI. BLDGHEIGHT is populated on 165 records; ROOFFORM and BASEELEV are likewise populated on 165. The layer's count is substantially below the 437 Overture parent-building features in the broad AOI, so its 165 height values cannot be described as citywide coverage. BLDGHEIGHT median is 70.017 and p90 is 225.113 in unverified source units. EAVEHEIGHT has a zero median and p90 and remains suspect. Units, height reference, vertical datum, accuracy, lineage, and independent validation are unresolved; no City values are production eligible. See research/CITY_BUILDING_LAYER_VALIDATION.md.


### CityWorks-to-Overture spatial comparison (2026-12-28)
The live matcher compared 167 Existing CityWorks polygons to 437 pinned Overture parent polygons. At IoU >= 0.50 it found 124 one-to-one matches, 43 unmatched CityWorks polygons, 313 Overture polygons without any CityWorks candidate, and zero ambiguous CityWorks matches. Median IoU was 0.813 (p90 0.931). Of the 167 CityWorks Existing records, 158 have BLDGHEIGHT. The ratio between City raw height and Overture metres across 46 high-IoU pairs had median 5.585 and range 0.381–32.528, which does not support a universal unit conversion. This is correspondence/scale diagnostics only; no independent accuracy validation or production approval. See research/CITY_BUILDING_LAYER_VALIDATION.md.


### CityWorks aggregate research result committed (2026-12-28)
The bounded CityWorks sample contains 167 Existing polygons, of which 158 have BLDGHEIGHT. Of 124 one-to-one CityWorks/Overture footprint matches, 78 have height attributes in both sources, 40 are CityWorks-only, 2 are Overture-only, and 4 have neither. The union has height attributes for 120/124 matched buildings (96.8%), compared with 80/124 (64.5%) from Overture alone. CityWorks therefore contributes 40 candidate height attributes in this matched subset, but the values remain unverified. CityWorks is a subset (43 unmatched existing City polygons; 313 unmatched Overture parents), not a footprint replacement. EAVEHEIGHT is zero on 149/165 non-null records. Units, measurement reference, vertical datum, accuracy, and lineage remain unresolved; no City values are production eligible. Aggregate-only reports are committed in research/results/.


CityWorks aggregate output now captures the public ArcGIS layer and field schema metadata (descriptions, copyright text, aliases, types, domains, geometry type, and spatial reference) to test whether the service itself documents units and measurement semantics. No source feature records are included.


CityWorks layer schema metadata has now been inspected. The ArcGIS layer description and copyrightText are empty; BLDGHEIGHT/EAVEHEIGHT/BASEELEV are Double fields with no units or measurement definitions; ROOFFORM is String; ROOFDIR/RoofDirAdj are Integer. No units, vertical datum, reference point, method, or accuracy are documented in the layer metadata. This does not change the research-only gate.


### Independent 2012 LiDAR source investigation
The USGS 3DEP AOI index identifies a separate `MO_STLOUIS_2012` point-cloud acquisition intersecting the Arch/downtown AOI. A header-only inventory tool and opt-in workflow now prepare to inspect all 99 source tile headers without downloading point records. Its vertical reference is unresolved: the USGS index reports Unknown while a secondary catalog reports NAVD88/GEOID03 metres. No heights are derived or approved. The newer Northern SEMO 2021 dataset was not returned as intersecting the Arch/downtown AOI and is not assumed to cover the City.


## Initial citywide Microsoft building tile compilation — superseded by 500m runtime package (2026-12-29)

The first validated Microsoft + OSM package contained **152,283 Microsoft footprints in 297 occupied 1 km tiles**. That package established the source and semantic pipeline; it was subsequently re-tiled into the 500m runtime package documented below. The tile geometry layer is 25,431,185 bytes gzip; the separate OSM-derived semantic layer is 6,603,214 bytes gzip; combined tile payloads are 32,034,399 bytes compressed (175,685,080 bytes uncompressed). 151,470 footprints carry imagery-derived height estimates and 813 remain unknown. These heights are low-confidence, unreviewed visual estimates—not surveyed heights. 133,168 footprints fall within residential-landuse context, while only 14,712 have an explicit mutual-unique OSM building-semantic match. The workflow's source tests, Microsoft and OSM exports, semantic analysis, deterministic compilation, package validation, and source checksum checks all passed. The 78.9 MiB CI artifact is retained until 2027-01-12. The initial 1km tile package used the provisional HAER-based local anchor. It has been superseded by the 500m package below and is retained only as the first pipeline validation artifact. Neither package resolves the production Gateway Arch origin.

## Citywide terrain and 500m building tiles — overlap QA passed (2026-12-29)

- The current source workflow run 52517348368 completed successfully and retained artifact `stl-microsoft-osm-residential-context` (88,277,264 bytes; 14-day retention). The citywide runtime payload is approximately 37 MB compressed: 4.07 MB terrain binary plus 32.92 MB building geometry/semantic tile payloads.
- Microsoft + OSM output contains 152,283 stable Microsoft footprints in **1,025 occupied 500m tiles**. Tile feature counts: median 117, p95 427, p99 536, maximum 606. The 16-tile / 7,000-feature runtime budget therefore limits per-tile geometry work while preserving nearby coverage. Geometry and OSM semantic sidecars remain separate and independently checksummed.
- Citywide terrain is **768×1536 Float32**, with 20.552m east-west and 19.587m north-south spacing. It contains 1,179,646 valid samples and 2 explicit NoData samples. The previous 1024×768 draft was rejected because its 15.4m × 39.2m spacing was unnecessarily anisotropic.
- The strict NADCON5-backed Census boundary transformation into EPSG:6344 reports 0.20m operation accuracy. This is coordinate-operation metadata, not DEM measurement accuracy.
- The USGS 3DEP source catalog query returned 46 intersecting candidate records: 32 explicitly report NAVD88 and 14 omit vertical-datum metadata. The package preserves those unknowns. Candidate records are not per-pixel source attribution.
- Citywide terrain was compared to the existing downtown 2017 LiDAR surface across all 240,142 valid downtown samples (100% overlap coverage), restoring each grid's recorded anchor elevation before comparison. Results: median bias −0.042m, mean bias −0.222m, RMSE 0.706m, MAE 0.469m, 95th-percentile absolute difference 1.040m, 99th-percentile 1.966m, and maximum absolute difference 11.410m. The extreme maximum remains a tail outlier for later spatial inspection; the overlap comparison is not independent survey truth and does not establish absolute vertical accuracy.
- The runtime streaming changes from PR #225 are merged. Main-branch source workflow run 52518682137 completed successfully; Pages workflow_run deployment 52519291342 downloaded its artifact, validated the citywide terrain and all building-tile assets, staged the 768×1536 terrain grid and 1,025 500m tiles, passed the Vite build and runtime tests, and deployed successfully to https://aigamedev1984.github.io/STL/. The browser runtime is now deployed but still requires user browser verification.
- The simulation anchor remains provisional. Neither the overlap QA nor the 0.20m transformation accuracy resolves the production Gateway Arch origin or makes imagery-derived Microsoft heights authoritative.

## Player-visible geographic accuracy policy (2026-12-29)

- Added `research/VISUAL_ACCURACY_BUDGET.md`, indexed from `research/README.md). This defines distance-aware game acceptance targets for building placement/heights, roads, terrain, and major landmarks; a screen-space projection method; cross-layer coherence checks; and how to evaluate outliers beyond global RMSE.
- The policy explicitly separates source accuracy, geometric accuracy, and player-visible accuracy. It is a game-world acceptance standard, not a survey specification or a claim that source datasets are authoritative.
- Current citywide 3DEP terrain is accepted as the broad city-context foundation, not as a universally detailed walkable surface. Its approximately 20m grid spacing cannot represent curbs, sidewalks, steps, road crowns, or small retaining walls. Playable areas need progressively higher-resolution terrain and authored micro-detail.
- The downtown comparison's 0.706m RMSE is acceptable as broad-context agreement, but does not alone qualify every location for close gameplay. The 11.410m maximum remains a spatial-inspection item; median/percentile statistics do not excuse an isolated visible defect.
- The Pages workflow preservation fix (PR #226) is merged. Main push run 52520494125 successfully downloaded and validated the latest citywide artifact, staged the terrain and all building tiles, passed the Vite build/runtime tests, and deployed successfully. The follow-on source regeneration run 52520494146 is in progress; it is rebuilding the citywide package with 90-day artifact retention.

## Geographic fidelity correction — 2026-12-29

- The project acceptance priority is now explicitly centered on a recognizable, geographically faithful Saint Louis throughout the playable city, not only accurate landmarks or nearby scenery.
- Streets and the street network receive the highest geographic priority: preserve real routes, curves, block shapes, intersections, connectivity, continuity across tiles, and road/building/terrain relationships. A local difference of about one foot in street length is normally immaterial, but this does not permit shifted streets, wrong intersections, missing links, false connections, or accumulated route drift.
- Preserve general building footprints, orientation, placement, building count, and block-by-block distribution as faithfully as source coverage allows. A high-rise being about one metre too tall is normally immaterial; missing buildings, wrong-block placement, and materially distorted footprints are not.
- Terrain should preserve Saint Louis's broad landforms and realistic street grades/ground relationships. Small elevation residuals are acceptable if they do not create visible road-grade errors, floating/buried buildings, abrupt movement steps, or misplaced hills/bluffs.
- LOD and streaming may simplify tessellation, facades, roof equipment, and other rendering detail. They must not progressively alter the underlying street network, intersections, building footprints, or neighborhood layout with distance.
- The detailed policy is in `research/VISUAL_ACCURACY_BUDGET.md`. This supersedes the earlier overly distance-relaxed footprint/road tolerances. It remains a game-world standard, not a survey specification.

## Geography-preserving tile LOD update — 2026-12-29

- PR #229 merged: whole-feature geometry LOD tolerances are now 0 m, 0.1 m, 0.25 m, and 0.5 m, replacing the previous 0 m, 0.5 m, 2 m, and 8 m defaults.
- This applies to streets and building footprints, with topology-preserving simplification performed on the complete source feature before tile clipping. Each candidate is checked against its declared Hausdorff error bound; shared tile seams are derived from the same simplified source geometry.
- The previous 2 m / 8 m levels were too permissive as a default for a city residents should recognize. Rendering LOD may remove redundant vertices, but must not materially change street curves, intersections, block geometry, building footprints, or building distribution.
- Verification: World data pipeline workflow run 52522372736 passed; browser explorer build and runtime tests passed in run 52522372703. PR preview staged and validated the current citywide terrain and building package as part of the build. This is a build-tool policy change; the current browser runtime still uses the existing preview assets and does not yet consume these tiled LOD resources.
- The stricter bounds are a correctness-first baseline. Benchmark package sizes and performance before any later relaxation; if a future asset class needs different simplification, introduce explicit feature-class profiles rather than globally loosening road/building geometry.

## Citywide street-network research and road tile compiler (2026-12-29)

- Full Missouri OSM PBF snapshot (Geofabrik last-modified 2026-12-28 23:59:29Z; replication timestamp 2026-12-28 21:21:02Z) was extracted with a 1,500m Saint Louis city context. OSM source is ODbL-1.0; contributor usernames, user IDs, and changeset metadata are excluded.
- Citywide OSM geometry export passed: 289,815 exported features, 69,276 highway line ways, 265,494 unique highway nodes, 315,583 unique road segments, 0 highway node/geometry alignment errors, and 0 quarantined features. The 17 Osmium warnings were generic area-geometry construction warnings; preflight reported 0 invalid highway way node references.
- Road-network QA found 31,367 motor-vehicle-class highway ways, 37,848 non-motor highway ways, and 61 construction/proposed ways. The largest connected component contains 68,816 of 69,276 highway ways (about 99.34%); this all-highway graph includes pedestrian/cycle links and is not a routability guarantee. The separate city-intersecting motor-vehicle-class analysis found 25,428 ways, 116,018 referenced nodes, and 29 components, with 115,584 nodes in the largest component (about 99.63%).
- Name coverage among city-intersecting motor-vehicle-class ways is strong for named street classes: residential 98.6%, primary 99.1%, secondary 99.6%, tertiary 98.5%. Service roads are mostly unnamed, which is expected for driveways/loading/internal access.
- OSM relation completeness is preserved explicitly: 818 turn restrictions, of which 5 are incomplete; 235 route relations, of which 122 are incomplete; and 37 route_master relations, of which 1 is incomplete. Incomplete restrictions must not be applied to a future routing graph. This does not block street rendering.
- PR #232 merged: `scripts/world/compile_citywide_osm_road_tiles.py` and validator compile highway lines into deterministic 500m EPSG:6344 tiles using the same provisional Arch anchor as buildings/terrain. No simplification is applied. Original OSM node IDs and projected positions are stored in separate topology sidecars. Shared node coordinate spread was 0m in the full-source prototype.
- Full-source road tile prototype: 69,276 ways, 265,494 nodes, 1,027 occupied tiles, 86,831 clipped fragments, maximum 753 fragments per tile. Geometry compressed to about 9.2MB; topology node/way sidecars about 8.5MB; compact runtime index about 0.6MB.
- PR #232 world pipeline tests and browser explorer build/runtime tests passed. Main source run 52526080222 completed successfully and produced artifact 18148400074 (about 107MB archive), including the road package. The artifact was downloaded and inspected: road/building anchors are identical; tile size is 500m; road geometry is 9.17MB compressed, topology node/way sidecars are about 8.55MB, and the index is about 0.6MB. The source artifact is retained for 90 days.
- PR #233 merged: the browser now loads the citywide road index, streams nearby road tiles with bounded concurrency/residency, combines resident fragments into per-class meshes, and keeps downtown Overture roads as fallback until citywide OSM tiles are resident. It uses OSM width tags where valid, then lane estimates, then stylized road-class widths. Browser runtime type-check and unit tests passed on the PR.
- Pages deployment now stages and validates the citywide OSM road package alongside terrain/building assets, and fails closed on main pushes if the successful source artifact lacks road tiles. Deployment run 52527812859 completed successfully on 2026-12-29 and published https://aigamedev1984.github.io/STL/. User browser verification is complete; the citywide street render was judged a believable GPS-map-like 3D street layout.

## Terrain-conforming road surface correction (2026-12-29)

- Browser verification identified citywide road ribbons dipping below the visible terrain. Root cause: road height samples used bilinear interpolation while the rendered DEM mesh uses a fixed top-right-to-bottom-left triangle diagonal. The two surfaces therefore differed between grid vertices; long OSM edges also bridged multiple terrain cells using only endpoint elevations.
- PR #234 merged: terrain sampling now uses barycentric interpolation over the exact same triangle split as the rendered terrain mesh. Rendered road ribbons are subdivided at a maximum 6m interval and sample terrain at each sub-ribbon corner, with a modest 0.3m clearance. The source OSM centerlines, coordinates, identities, widths, connectivity, and intersections are unchanged.
- Added regression tests for the terrain triangle diagonal, long-edge intermediate elevation following, subdivision counts, and NoData handling. Browser runtime CI run 52529772141 passed type-check, production build, and all 40 unit tests.
- User-reported performance remains healthy: 60 FPS with only brief 56 FPS dips during rapid building generation. This change increases road mesh vertices but not draw calls; do not reduce geographic coverage or building detail based on the reported result. Monitor FPS during the next browser verification.
- Browser runtime CI run 52529885786 passed; production build/deploy run 52530155254 passed all citywide asset validators, build/runtime tests, and GitHub Pages publication. Updated explorer is live at https://aigamedev1984.github.io/STL/; User confirmed the deployed road-terrain draping correction is functional; this issue is closed.
- Isolated GitHub Pages concurrency by branch (`github-pages-${{ github.ref }}`) so a stalled PR preview cannot hold up production deployment. This resolved a queued production deployment while preserving independent PR previews.

## Terrain overlap outlier and overlay-boundary QA (2026-12-29)

- User confirmed the terrain-conforming citywide road correction works in the browser. The road-surface issue is closed.
- Inspected the prior 11.410m maximum terrain overlap residual using the actual deployed downtown 2017 high-resolution terrain and the citywide source artifact. The high-resolution reference shows a narrow, steep terrain break; the approximately 20.55m × 19.59m citywide grid smooths it. It is inside valid downtown detail coverage, which is drawn above the citywide base and preferred by the composite terrain sampler. No global vertical shift is warranted.
- When overlap QA uses the same top-right-to-bottom-left triangle interpolation as the runtime mesh, current comparison statistics are: median bias -0.042m, mean bias -0.222m, RMSE 0.703m, MAE 0.468m, p95 1.040m, p99 1.925m, max 11.526m.
- Maximum residual is at local preview-frame east +190.384m / north +490.364m; absolute EPSG:6344 east 745258.684m / north 4279360.922m (approximately 38.628884°N, 90.182557°W). Downtown reference is 142.191m NAVD88; citywide base is 130.665m at the same point.
- Overlay boundary QA on 1,967 valid samples adjacent to NoData or the high-resolution grid edge: mean -0.226m, RMSE 0.614m, p95 absolute 1.073m, max absolute 2.501m. This is the more relevant transition metric; it remains a potential visible seam to inspect before expanding detailed terrain.
- PR #235 merged as `18fca537cfd8d612fd14e9b369a4ea85d3d6f56f`. It adds runtime-matched interpolation, explicit local and absolute projected residual coordinates, overlay-boundary metrics, regression tests, and the investigation in `research/VISUAL_ACCURACY_BUDGET.md`. World pipeline tests passed (200 tests; one pre-existing skip), and the Pages preview build plus runtime tests passed. No runtime assets or player-visible behavior changed.
- Future terrain strategy: preserve the citywide grid as broad context, and introduce selectively higher-resolution streamed terrain for major bluffs, steep grades, riverfront transitions, landmarks, and player-accessible ground. Do not load a much denser citywide DEM as one monolithic mesh.

## Common vertical-anchor normalization (2026-12-29)

- The downtown 2017 terrain and citywide 3DEP terrain share EPSG:5703/NAVD88 but store relative elevations against different anchors: 136.244423m and 136.373973m, a 0.129550m difference.
- The prior runtime composed their relative samples without converting frames. This introduced a small unintended vertical offset in the downtown overlay and in road/building placement where downtown samples were preferred.
- PR #236 adds explicit anchor metadata to the shared terrain header contract, normalizes downtown samples into the citywide frame, and positions the high-resolution overlay using the anchor correction plus only 0.05m clearance. Downtown-only fallback remains unchanged.
- Tests cover anchor conversion, fallback, overlay clearance, and missing metadata. Browser runtime CI and preview build are in progress. This is a small cross-layer alignment correction; no source geometry or road routing changes.

## Common vertical-anchor normalization (2026-12-29)

- PR #236 merged as `56a428cf7566fa6847d8e2d2c11546628e690906`. Downtown 2017 terrain and citywide 3DEP terrain share EPSG:5703/NAVD88 but store relative elevations against different anchors: 136.244423m and 136.373973m, a 0.129550m difference.
- The prior runtime composed relative samples without converting frames. The fix exposes and validates `anchor_elevation_metres`, converts downtown samples into the citywide frame for road/building placement, and positions the high-resolution overlay using the anchor correction plus only 0.05m clearance.
- Downtown-only fallback remains unchanged. Browser runtime type-check/build and all unit tests passed; Pages preview build and runtime tests passed. This changes only a small vertical alignment (about 0.13m); source geometry, road routes, footprints, and terrain source values are unchanged.
- Production deployment run 52556103438 completed successfully on 2026-12-29 and published https://aigamedev1984.github.io/STL/. Browser visual verification of the anchor-normalized downtown terrain overlay and road/building ground contact is pending.

## Address navigation and Gateway Arch alignment QA (2026-12-29)

- PR #238 adds a development-only address navigation control. A user enters a Saint Louis street address and explicitly submits it; the app geocodes one bounded result, moves the camera to the local EPSG:6344 preview position, and places a visible ground marker.
- Address navigation now uses a same-origin static OSM hash index. The browser normalizes and SHA-256 hashes the submitted address locally; no raw address text is transmitted to a geocoder, and no Nominatim request or fallback remains. The index contains 14,630 records and only hashed keys, OSM feature IDs, geometry roles, boundary relation, and coordinates. Coverage is limited to addresses mapped in the pinned OSM snapshot.
- Navigation-only WGS84-to-UTM15N projection is implemented in pure TypeScript with GRS80 Transverse Mercator equations. It is not used by offline source-data transforms or geometry compilation.
- The HUD now indicates north and identifies the Mississippi River as east of downtown. NPS confirms the Arch legs align north-south and that the park is on the river's west bank.
- The Gateway Arch design-reference geometry previously extended along the east-west world axis. It is now rotated to align north-south and vertically positioned from terrain samples at both feet, instead of remaining at world Y=0. The alignment logs sampled foot elevations and fails safely when terrain is unavailable.
- Address input focus no longer triggers WASD camera movement.
- Browser runtime type-check/build passed and all 51 tests passed (12 test files). GitHub Pages preview build also passed with the current citywide data package. PR #238 merged as `dd306b0e7a7110da07b6d339769fb6919c90c2df`; production GitHub Pages deployment succeeded at https://aigamedev1984.github.io/STL/. Browser verification of address navigation and the Arch's new ground/orientation placement is now the remaining gate.
- Remaining caveat: the Arch anchor is still the provisional HAER site locator, not a surveyed ground-level midpoint. The address navigation tool makes it easier to verify and refine this placement later.

## Residential footprint completeness investigation (2026-12-29)

- Browser verification confirmed address navigation works and exposed a missing residential footprint at a St. Louis QA location. The geocoder result is an interpolated street-address point, not a surveyed rooftop centroid.
- The Microsoft/OSM source package has no clear building polygon near the approximate marker. The nearest Microsoft footprint was about 54 m away; the local OSM extract had no directly matching building polygon. Treat this as a source-coverage signal, not a definitive parcel-to-footprint match.
- A 250 m FEMA/ORNL query returned 161 nearby structures: 138 residential, 9 commercial, 13 industrial, and 1 unclassified. A 2012 NGA Unverified single-family candidate is approximately 29.9 m from the interpolated point and has no strong Microsoft overlap; another candidate approximately 31.3 m away has about 0.54 IoU with a Microsoft footprint and is likely a duplicate. Neither candidate is accepted as the test home's footprint.
- A 2023/2024 six-inch imagery chip was exported for visual QA. Tree canopy obscures part of the older NGA candidate, so its identity remains unconfirmed.
- The City Assessor Buildings layer remains a QA/source candidate only; its redistribution terms do not permit incorporation without appropriate permission or an applicable open license.
- No geometry was fabricated or changed during this investigation. The next step is multi-source footprint recovery using validated LiDAR/imagery candidates, with source provenance and exact geometric conflation.


## Residential building-footprint source expansion (2026-12-29)

- PR #239 (FEMA/ORNL address-area audit) and PR #240 (ORNL residential candidate conflation) are merged. PR #240 merge commit: `5dff1a5b68ae91f909df3c0099819f49b84f2937`.
- The source workflow uses a separate research workflow that downloads the latest successful Microsoft/OSM source artifact; it does not rebuild the core citywide world pipeline. FEMA source/candidate research artifacts are retained separately for 30 days.
- FEMA/ORNL Missouri release 2025-09-13, queried in the same citywide context AOI as Microsoft (municipal boundary plus 1.5 km margin), returned 230,661 features: 212,018 residential. Source lineage: 20,869 ORNL records (14,747 Manual, 6,122 Automated) and 209,792 older NGA Unverified records.
- The candidate pipeline produced 5,043 ORNL Manual residential footprint candidates with no Microsoft or explicit OSM building centroid within 3 m. Of these, 4,859 use 2024-10-09 imagery and 184 use 2024-04-15 imagery. One invalid candidate polygon was quarantined. The AOI includes context outside the municipal boundary, so 5,043 is not an exact City-only count.
- Candidate polygons preserve FEMA/ORNL UUID, source release, source validation method, imagery date, area, license attribution, and input/output SHA-256 hashes. No height is inferred; the package is explicitly research-only and not loaded by the runtime.
- FEMA's documentation describes an approximate 450 sq ft inclusion threshold; some returned polygons have smaller recorded areas, and small structures/accessories may be underrepresented.
- The the residential QA location address-area audit found a 763.94 sq ft 2012 NGA Unverified residential candidate approximately 29.9 m from the Census interpolated address point, with no strong Microsoft overlap. A nearby 980.09 sq ft FEMA polygon overlaps a Microsoft footprint at IoU ~0.54 and is likely already represented. The 763.94 sq ft candidate is plausible but not confirmed; its geometry is partly obscured by tree canopy in the newer imagery. The address point is street-interpolated and must not be treated as the rooftop centroid.
- A 1024×1024 chip from MSDIS 2023/2024 6-inch imagery (CC BY 4.0) was exported around the test address at approximately 19.5 cm/pixel. It has been used for visual overlay QA, not as runtime imagery.
- Overture's citywide building extract contains 161,145 features sourced from 103,170 Microsoft-derived and 57,975 OSM-derived records; this snapshot did not provide an independent building-footprint source to fill the gap.
- Real-estate vendors such as Regrid are paid/licensed rather than a no-cost redistributable source. City Assessor/CityWorks geometry has redistribution restrictions and is not incorporated. No scraping or external permission outreach is used.
- Next research steps: run a pinned open-source U-Net++ building segmentation model against the high-resolution MSDIS imagery; test 3DEP LiDAR-derived height recovery for unknown-height candidate footprints; classify candidates against the exact municipal boundary and imagery before any production integration.
- No runtime, deployed world geometry, or browser behavior changed in this work. No user browser verification is needed yet.


## Residential footprint recovery model experiment (2026-12-29)

- PR #241 adds two reproducible, research-only building-extraction experiments against the MSDIS Missouri 2023/2024 six-inch imagery chip: WHU U-Net++/EfficientNet-B4 semantic segmentation and a US-specific GeoAI Mask R-CNN ResNet-50 FPN instance detector.
- The WHU model's corrected, model-compatible inference produced three roof-mask components (20.16–62.91 m²). Their centres were 76.6–109.6 m from the interpolated address point; nearest FEMA polygons were 8.98–14.22 m away with zero IoU. They are not a match for the missing home.
- The US-specific Mask R-CNN model produced zero building polygons at a 0.5 confidence threshold on the same chip. Its training labels derive from Overture, so it is not an independent footprint source.
- Neither model's predictions are accepted as building geometry. The aerial imagery remains useful for manual QA, but the tested models have not resolved the local coverage gap.
- The FEMA/ORNL citywide audit produced 5,043 unmatched ORNL Manual residential candidates across the city-equivalent plus context AOI; these are candidates, not all confirmed omissions. Their source IDs, validation methods, imagery dates, and provenance are preserved.
- Additional sourcing research evaluated game-world production methods, state aerial imagery, FEMA/ORNL, LiDAR point clouds, public city permit/parcel records as temporal signals, street-level imagery for manual façade QA, and commercial real-estate footprint products. Commercial vendors and restricted City GIS layers are not used as no-cost production sources.
- PR #243 merged the validated residential-area 2017 LiDAR tile audit. A tile intersecting the residential QA area contains 8,185,480 points at approximately 3.638 points/m², with ground and unclassified returns but no class-6 building points. The raw LAZ was deleted after validation; only sanitized aggregate results remain.
- No image-model candidate geometry or LiDAR-derived geometry has been added to the runtime. Production source policy remains unchanged pending source-specific validation and license review.

## Residential source expansion and LiDAR validation update (2026-12-29)

- The FEMA/ORNL candidate package contains 5,043 Manual residential candidates across the city-plus-context AOI. Census tract GEOIDs identify 3,004 inside St. Louis city and 2,039 in St. Louis County context.
- Exact polygon conflation against 152,283 Microsoft footprints and 57,717 explicit OSM building polygons found, among the 3,004 city candidates: 75 strong duplicates (IoU >= 0.5 or candidate coverage >= 0.8), 1,052 possible overlaps requiring review, 270 near-adjacent candidates within 1 m, 633 candidates 1–5 m away, 765 candidates 5–10 m away, and 209 candidates more than 10 m away. The latter two groups total 974 low-overlap candidates more than 5 m from existing geometry, including 755 single-family, 185 multi-family, and 34 unclassified candidates. These are research candidates, not accepted production buildings.
- The nearest 2024 ORNL Manual candidate to the residential QA point is approximately 231.7 m away; this source does not resolve that particular missing home, but may fill other citywide gaps.
- The 2017 St. Louis LiDAR VPC catalog identified an intersecting tile and the official USGS LAZ file was downloaded and validated. The tile contains 8,185,480 points at approximately 3.638 points/m²: 5,048,479 class-1 unclassified, 3,127,392 class-2 ground, 5,452 class-17 bridge-deck, and 4,157 class-7 low-noise points. It contains no class-6 building points. Horizontal CRS EPSG:6344; vertical CRS EPSG:5703 (NAVD88), geoid GEOID12B. The streamed file size was 41,569,945 bytes; HTTP Content-Length was unavailable, but streamed SHA-256, LAS header, VPC point count, CRS, and bounds were validated. Raw LAZ was deleted after the audit; only aggregate results were retained.
- A public MSDIS archive lists a St. Louis 3D Buildings geodatabase and scene package derived from 2022 impervious-surface data and 2017 LiDAR. Its redistribution license is not stated; it remains research-only.
- A separate MSDIS 2022 St. Louis Imagery Consortium ImageServer is publicly accessible at 0.5 US survey-foot pixel size (approximately 15.2 cm), but its service metadata does not state a reuse license. It is QA-only until rights are clarified.
- The 2023/2024 Missouri six-inch statewide imagery ImageServer is available in EPSG:26915 at approximately 0.15 m pixel size and is listed under CC BY 4.0. It is the preferred openly licensed imagery input for future footprint extraction, subject to preserving attribution and checking service terms.
- No ORNL candidate, LiDAR-derived footprint, or MSDIS 3D Buildings geometry has been added to the runtime. No browser verification is required for this research-only phase.

## Multi-source building recovery investigation (2026-12-29)

- New research plan: research/BUILDING_RECOVERY_PIPELINE.md. It separates observed footprints, corroborated candidates, estimated footprints, and unresolved buildings; only validated geometry can enter runtime.
- The Missouri 2023/2024 six-inch statewide imagery is the best currently identified openly licensed image source for roof extraction (CC BY 4.0, with attribution). Keep source imagery out of runtime and store only derived geometry/metadata.
- The first WHU aerial segmentation run on the 200 m QA chip produced three high-confidence roof masks and missed many visibly present roofs. Lowering its threshold increases candidate count but also false-positive risk. A US-trained NAIP/Overture Mask R-CNN produced zero candidates on the same chip. Neither model is approved as a standalone source.
- SpaceNet 2 Mask R-CNN is the next model trial. It is trained on 30 cm imagery and has published multi-city results, but St. Louis transfer accuracy is unknown and its weights/training data are CC BY-SA 4.0. Any outputs remain research-only and must retain attribution/share-alike obligations.
- Newly identified corroboration source: USACE NSI 2026 public API. It supplies point structures and public footprint-source, footprint-area, building-height, and story-count attributes. USACE cautions it is a modeled regional screening inventory, not authoritative building-by-building truth. Use as secondary attribute evidence, never as footprint outlines.
- Open City Model (2019-jun) includes three St. Louis City LOD1 partitions and source-tagged heights/footprints under ODbL. Most geometry shares Microsoft 2017/OSM lineage; heights partly use area-to-height regression. Treat as a height cross-check/fallback, not independent coverage.
- KartaView and Mapillary street imagery can corroborate facade, roofline, and apparent storeys where local coverage exists, under CC BY-SA 4.0. They cannot accurately define full building footprints. Google Street View/Google satellite imagery is excluded from persistent geometry extraction because Maps Platform terms restrict scraping and digitizing content into external 3D datasets.
- A new exact-geometry refinement script and tests are being added to the FEMA/ORNL candidate workflow. It compares the ORNL Manual candidates against 152,283 Microsoft and 57,717 explicit OSM polygons using IoU, candidate coverage, and nearest-polygon distance. It retains only the 974 low-overlap city candidates more than 5 m from existing polygons in a research-only package. The workflow can persist this file to research/results/ after a deliberate workflow dispatch; it is never automatically added to runtime.
- No candidate geometry, model output, or inferred height has been added to deployed runtime. Browser verification is not required for this research-only work.

## Residential estimation implementation update (2026-12-29)

- Residential modeling policy is now explicitly tiered: source-observed footprints, image-supported estimates, block-pattern estimates with structure evidence, and unresolved locations. Approximate massing is acceptable for ordinary houses; street topology, block layout, neighborhood density, and placement remain protected.
- Added `scripts/research/estimate_residential_building_attributes.py`. It preserves each of the 974 low-overlap ORNL Manual residential candidate polygons and adds deterministic, low-confidence height/storey/roof priors. Single-family and multi-family types receive distinct broad priors. Every estimate is marked `research_only_not_measured`; it is not yet a runtime asset.
- The candidate workflow now validates both the 974-footprint ODbL share-alike research layer and the separate approximate-attribute sidecar. It does not blend Microsoft, OSM, or ORNL data into a single unlicensed source.
- A new south-city residential QA audit found 325 FEMA/ORNL structures within 250m of the address geocoder point and no direct address-attribute match. The nearest 2012 NGA/Unverified polygon is 9.06m from the geocoder point; other old footprints are nearby. The aerial chip places the geocoder point on the street rather than on a roof. This is a geocoder/identity ambiguity, not proof of a missing building. No individual polygon was promoted from this result.
- The address audit script no longer appends a stale ZIP code from the previous test location, and its aerial image filename is now generic.
- An unconstrained LiDAR roof-surface extractor already in the research branch is now wired to receive temporary LAZ tiles. It filters class-1 first returns against a class-2 ground model, tests planarity, and outputs only low-confidence surface candidates. Raw LAZ is deleted before artifact upload; no candidate is called a building without aerial corroboration.
- Current research workflow validation is running. No residential estimate has been added to the deployed runtime yet.

## Residential gap recovery — first runtime layer deployed (2026-12-29)

- PR #244 merged as `0d3b8fc4a9b1ff6f66cf9feb3ee9b8d8c6ac740b`. The exact-geometry FEMA/ORNL-to-Microsoft/OSM audit retained 974 low-overlap citywide residential candidates: 765 are 5–10m from the nearest existing footprint and 209 are more than 10m away. The candidate package and estimate sidecar were committed to `research/results/` with an ODbL-1.0 manifest and checksums.
- The deterministic attribute sidecar estimates low-detail height/storeys/roof priors for 974 footprints: 755 single-family, 185 multi-family, 34 generic residential. Estimated heights span 4.00–9.57m. These are explicit priors, not measurements.
- PR #245 merged as `7de33a053234c1f4f8ba1ac2a69fc5501609a04c`. The new compiler builds a separate ODbL tile package in the EPSG:6344 preview frame. Geometry and semantic sidecars remain separate from Microsoft CDLA assets.
- Runtime now streams the separate estimated-residential tiles near the camera, with checksum/provenance checks, bounded tile/feature budgets, terrain-conforming building bases, and a muted distinct material. Estimated height is restricted to 3.4–12m. The source footprints are preserved; only massing attributes are estimated.
- GitHub Pages deployment for `7de33a0` completed successfully at `https://aigamedev1984.github.io/STL/`. Browser/visual verification of the new layer is pending.
- South-city QA: the current address geocoder point lies on the street in the six-inch aerial chip. There are 325 FEMA/ORNL records within 250m; the nearest 2012 NGA/Unverified footprint is 9.06m from the point. This is an address-point identity ambiguity, not proof of a missing footprint. The 974 ORNL Manual gap layer has no candidates within 50m of this test point, so this particular house is not yet resolved by the first batch.
- A main-branch LiDAR/KartaView audit initially failed because the KartaView/NSI workflow commands had escaped shell continuations. The commands have been corrected on main in commit `067957f`; a fresh audit run is pending. The LiDAR source extractor remains research-only and does not automatically label unclassified roof-surface candidates as buildings.

### Hamburg address-point clarification

- The Census geocoder point used by the audit is on the street, not at the roof centroid. Rechecking the current Microsoft footprint source finds two nearby polygons at approximately 8.70m and 9.66m from that point, with areas of about 75.2m² and 59.4m². Both are present in the citywide Microsoft tile package, so the address example is not yet proven to be a source-footprint omission.
- Redfin's public-record summary for the address reports a 681 sq ft, one-story, 1910 single-family home on a 30 ft × 120 ft lot. This is used only as a QA hint; no Redfin/MLS geometry, photos, or attributes are copied into production data. The 59.4m² Microsoft footprint is close in area to the reported living area, but this is not sufficient to assign it to the address.
- Current working diagnosis: first verify whether the nearby Microsoft building meshes are visible and correctly associated with the address; do not create another estimate until the two neighboring footprints are disambiguated. The 974 ORNL gap candidates and new 2012 NGA fallback layer target broader citywide gaps, not this address specifically.



## Road surface geometry Stage 1 — benchmark progress (2026-12-30)

- PR #253 merged the offline Shapely/GEOS benchmark harness and CI job. PR #255 added the provenance-preserving source-derived OSM preview junction sample. Merge commits: `b536757bb4679c3ba9ac26dca51b5cbb6122be21` and `d20a251841088bcf20ba11fb4c0321f96ae39096`.
- CI passed the focused geometry tests plus the existing browser runtime build and unit tests. The benchmark uses the already-pinned offline dependency Shapely 2.2.0 / GEOS 3.14.1; no runtime dependency or production road asset changed.
- Seven synthetic fixtures and six OSM preview junction groups (28 OSM road features) now exercise corridor buffering, same-grade union, constrained triangulation, hole preservation, closely spaced parallel roads, deterministic output, source connector consistency, and an unconstrained triangulation control.
- Constrained Delaunay triangulation had zero invalid triangles, zero exterior coverage, and zero area error across all benchmark fixtures. The unconstrained control left significant coverage deficits in the acute synthetic junction and three OSM preview junction groups (approximately 100–345 m²).
- All six OSM preview connector groups passed the 5 cm shared-position check. Their source snapshot is 2026-12-05 and their extent is the Gateway Arch-centered preview, not the citywide PBF snapshot. This is geometry stress evidence only; it does not validate grade classification or citywide coverage.
- The benchmark report is retained as a GitHub Actions artifact for the passing CI run. Synthetic/preview timing and process memory are recorded but must not be extrapolated to city-scale performance.
- **Stage 1 is complete.** The citywide PBF sample covered ground, bridge, tunnel, and layer cases and closed the algorithm-selection gate for the offline union + constrained-triangulation candidate. Whole-component production scaling and memory remain Stage 3/5 gates.


## Production road-surface engineering programme — Stages 1 and 2 complete / Stage 3 next

- PR #256 merged to `main` after the corrected citywide workflow passed all tests, full OSM city/context export, topology/relation/checksum validation, grade-aware sampling, and artifact upload. Merge commit: `3aeec1955dc29067d26f6126d4c70a8f818b684f`.
- Pinned source snapshot: Geofabrik Missouri `missouri-261229.osm.pbf`, ODbL-1.0; PBF SHA-256 `d69095b924c82e522aeeb1fae1f7cef50839e4bf199c63f982e6c17c4bb21339`.
- Citywide export: 289,976 semantic feature records; 69,305 aligned highway line features used by the sampler; 265,596 shared node references; 2,152 nodes spanning multiple grade signatures.
- Benchmark: 64 sampled junction groups from 306 candidates. All 64 corridor unions were valid and deterministic, each with one connected polygon component. Constrained Delaunay had zero invalid triangles, zero exterior area, and exactly zero measured area error in every sample. The unconstrained control under-covered 34/64 groups, with a maximum deficit of 1,312.17065279 m².
- Stage 1 decision: select Shapely 2.2.0 / GEOS 3.14.1 unary union plus constrained Delaunay as the offline candidate. This closes algorithm selection for sampled cases only; whole-component citywide memory/performance, grade-tag correctness, width calibration, terrain conformance, and tile seams remain open.
- Benchmark/source artifact: GitHub Actions artifact `stl-citywide-osm-geometry-snapshot`, ID `18199126312`, 20,073,447 bytes, 14-day retention. No raw citywide data was committed or promoted to runtime.
- PR #257 merged Stage 2 to `main` (merge commit `a0f7b69397e0cb2f480b3d6804f2eaa5856391e6`). The versioned schema 1.0.0 corridor/junction/quarantine compiler preserves source way/node identity, centerlines, width evidence, grade signatures, junction arms, all OSM-export-allowlisted semantics, and provenance. Invalid feature records are quarantined; ambiguous and cross-grade groups are explicitly do-not-union.
- Stage 2 citywide CI run `52652941181` passed. It compiled 69,305 source-linked corridors with zero quarantined features, 104,323 shared nodes, 106,476 grade groups, and zero shared-node position spread. There were 2,152 cross-grade shared nodes. Grade groups: 103,914 ground, 1,632 bridge, 455 tunnel, 452 layer-specific, and 23 ambiguous. Connection statuses: 102,268 same-grade candidates, 4,185 grade-conflict do-not-union groups, and 23 ambiguous do-not-union groups.
- Width evidence: 381 explicit width tags, 5,795 lane-count estimates, and 63,129 low-confidence highway-class defaults. These estimates are not surveyed carriageway widths.
- Citywide corridor/junction sidecars are 10,709,382 and 16,381,702 compressed bytes respectively. The complete source + IR artifact is `stl-citywide-osm-geometry-snapshot`, ID `18198929592`, 47,171,440 bytes, 14-day retention.
- **No production road assets, renderer, or deployed site have changed.** Stage 3 begins the unified corridor polygon, same-grade union, hole preservation, and constrained triangulation compiler; terrain conformance and tile integration remain later stages.
- References: `research/ROAD_SURFACE_PRODUCTION_PROGRAM.md`, `research/ROAD_SURFACE_STAGE_1_BENCHMARK.md`, and `research/ROAD_SURFACE_STAGE_2_CORRIDOR_IR.md`.


## Production road-surface engineering programme — Stage 3 expanded stress progress

- PR #258 merged the initial offline unified-surface compiler to `main` (merge commit `80076d14f958d8714537d60d6f800fc2153cc41c`). Runtime roads, production road assets, and deployment remain unchanged.
- The expanded 64-tile Stage 3 compiler/test/documentation update is on branch `engineering/road-surface-scale-benchmark`; CI run `52660228648` passed all steps, including source verification, full OSM geometry/topology validation, Stage 1 benchmark, Stage 2 IR build/validation, Stage 3 compilation/validation, and artifact upload.
- The citywide source contains 69,305 corridors, of which 69,242 are eligible for current physical surfaces; 63 proposed/planned/under-construction corridors remain represented in the IR but are excluded from current surfaces. The index covers 1,109 occupied 500 m tiles.
- Expanded sample: 64 deterministic tiles, 941 valid surface parts, 199,598 constrained-Delaunay triangles, and 10,096 preserved holes.
- The expanded sample exposed 10 same-grade disconnected-component overlap conflicts across 19 surfaces. The compiler now quarantines only the exact ambiguous overlap regions, subtracts those regions, re-triangulates safe remainders, and recomputes source-corridor mappings. All 10 regions were quarantined locally; zero complete surfaces were quarantined.
- Performance: 47.860 s total measured build; 1,257.21 MiB peak RSS. This is a 64-tile surface sample after indexing the full corridor graph, not a full-city all-tile surface compilation.
- Artifact: `stl-citywide-osm-geometry-snapshot`, ID `18202148802`, 59,329,590 bytes; retained until 2027-03-30.
- **Stage 3 remains in progress.** Remaining gates are largest connected-component stress, dense urban and grade-separated cases, broader real-geometry tile seam validation, and full source-way accounting. Stage 4 exact terrain-triangle conformance and Stage 5 full citywide 500 m compilation remain separate gates.
- References: `research/ROAD_SURFACE_STAGE_3_UNIFIED_SURFACES.md` and `research/ROAD_SURFACE_STAGE_3_CITYWIDE_SAMPLE.md`.


## Road surface programme — Stage 3 stress and Stage 4 terrain conformance (2026-12-30)

- PR #259 merged to `main` as `42e002b2b2293c2d7f5c97de842dcf5e9fec5b46`. The final CI run `52662924200` passed all source, corridor IR, unified-surface build, and asset validation steps, including the strengthened conflict/quarantine metadata consistency checks. The expanded 64-tile sample and local overlap quarantine remain offline research; production road assets and rendering are unchanged.
- PR #260 merged the Stage 4 exact terrain-triangle conformance contract as `8176425f83e97992407eb2a233d4ee3871136dcd`. It defines the terrain-facet clipping invariant, single ground-road clearance, NoData treatment, deterministic tile ownership, independent residual validation, grade separation, and release gates.
- PR #261 merged the dependency-free reference clipping algorithm and five synthetic tests as `691e0655f5df1c1f836c29e2dafa4fc28331d2a7`. Focused CI run `52676361952` passed. The reference algorithm clips each horizontal road triangle against the exact TL-BL-TR / TR-BL-BR terrain facets and evaluates output vertices on the corresponding facet plane plus one clearance.
- **Stage 4 remains in progress.** The current proof is synthetic only. Remaining work includes broader multi-cell/grid-edge fixtures, independent coverage and vertical-residual validation, NoData-area accounting, real OSM/terrain sample compilation, adjacent-tile seam checks, performance benchmarking, and integration into the offline Stage 3 compiler. No runtime renderer, production road package, or deployed site has changed.
- References: `research/ROAD_SURFACE_STAGE_4_TERRAIN_CONFORMANCE.md`, PRs #259–#261.


## Road-surface Stage 4 self-audit update (2026-12-30)

- PR #263 merged the numeric and renderer-alignment audit corrections (merge commit `cbaaace59e9ae5f9d2524ab8cdd134439ef1adad`). Focused GitHub Actions run `52680356950` completed successfully.
- Self-audit compared `scripts/research/terrain_facet_conformance.py` against `src/world/terrainPreview.ts`. It found and fixed (1) avoidable precision loss from absolute-coordinate shoelace area calculations, now translated to a local origin, and (2) a NoData topology mismatch: runtime omits both terrain triangles when any of the four cell corners is non-finite, so the reference clipper now omits the whole cell rather than a single facet.
- Added regressions for EPSG:6344-scale coordinates, multi-cell coverage area, exact grid-edge boundaries, and a partially NoData cell whose other facet would otherwise appear valid.
- The focused CI workflow's push-branch allowlist also omitted the audit branch; this was corrected. The focused test run passed.
- **Stage 4 remains research-only and incomplete.** Outstanding gates: independent residual/coverage validation, near-degenerate clipping predicates, Float32 NaN-to-NoData adaptation, real road/terrain sample compilation, tile seams, performance, and integration into the offline Stage 3 compiler. Production road assets, runtime renderer, and deployment remain unchanged.
- References: `research/ROAD_SURFACE_STAGE_4_TERRAIN_CONFORMANCE.md`, PR #263.

## Road-surface Stage 4 independent validator (2026-12-30)

- PR #265 merged as `27bad41d5ec56510f936bf0afdbff5067d2ac190`.
- Added an independent emitted-triangle validator that reconstructs terrain cell/facet ownership, checks barycentric containment, rejects NoData/cross-cell/cross-diagonal/degenerate/non-finite geometry, and independently measures vertical residuals.
- Added Float32 NaN NoData normalization and verified the actual preview's local-frame Float32 quantization remains below 0.001 m.
- Final GitHub Actions run `52681710379` passed all 15 focused terrain-conformance tests. The initial attempts exposed a validator boundary-predicate defect and an incorrect negative test fixture; both were corrected and re-tested before merge.
- **Stage 4 remains research-only.** Still required: source-polygon coverage and omitted-area accounting, near-degenerate clipping stress, real road/terrain tile samples, adjacent tile seam checks, compiler integration, performance benchmarking, and browser verification. No production road renderer, road assets, or deployment changed.
- References: `research/ROAD_SURFACE_STAGE_4_TERRAIN_CONFORMANCE.md`, PR #265.

## Road-surface Stage 4 real-data sample (2026-12-30)

- PR #266 merged as `924c93006a66fb0557f5abfb20eecefeb86d9b67`.
- Added an offline integration sample that reads the checked-in OSM-attributed road preview and verified Float32 terrain preview binary, checks both terrain hashes and NoData count, constructs controlled 3 m-wide test corridors, and validates emitted triangles independently.
- GitHub Actions run `52681942891` passed all 16 focused tests. Real-data sample: 128 OSM road segments, 256 source triangles, 2,342 conformed triangles, 1,776.9493920269533 m² source area, 1,776.949392026949 m² emitted area, coverage ratio 0.9999999999999976, and 0.0 m maximum/p95/p99 vertical residual in double precision.
- The 3 m width is only a test-fixture assumption, not authoritative road geometry. This is a bounded preview-area sample, not a citywide compile.
- Remaining gates: source corridor polygon coverage, NoData omission area accounting, near-degenerate stress, bridge/tunnel grade handling, adjacent 500 m tile seams, largest-component/full-city performance, offline compiler integration, runtime integration, and browser QA. No production road renderer, road assets, or deployment changed.
- References: `research/ROAD_SURFACE_STAGE_4_TERRAIN_CONFORMANCE.md`, PR #266.

## Stage 4 terrain coverage accounting (2026-12-30)

- PR #267 merged as `dbac59d29e930345ad4e55798e3a28c453ee71ee`.
- Added `conform_triangle_with_coverage` to account for emitted road area, NoData-omitted area, outside-grid area, and unexplained area-balance error. Kept `conform_triangle` as a compatibility wrapper.
- The real St. Louis preview sample now includes road segments touching NoData and partially outside terrain bounds instead of filtering them out.
- Final GitHub Actions run `52682411250`: **19 tests passed**. Real sample: 128 road segments, 256 source triangles, 2,018 emitted triangles, 1,910.6171098863895 m² source area, 1,534.038406928901 m² emitted area (80.2902%), 376.5787029574874 m² NoData-omitted area (19.7098%), approximately 7.95e-12 m² outside-grid area, and approximately 6.69e-12 m² area-balance error. Maximum/p95/p99 vertical residual was 0.0 m in double-precision reference output.
- Earlier near-100% preview coverage was selection-biased: road segments touching NoData cells had been excluded. Corrected sampling shows about 19.71% NoData omission. This is a terrain data coverage issue, not an accepted road geometry gap; do not mask it.
- Stage 4 remains research-only. Outstanding work includes citywide terrain coverage/gap recovery, coordinate-frame transform validation, bridge/tunnel treatment, source-polygon coverage, tile seams, and compiler/runtime integration. No production renderer, road assets, or deployment changed.
- Reference: `research/ROAD_SURFACE_STAGE_4_TERRAIN_CONFORMANCE.md`, PR #267.

## Stage 4 road/terrain frame contract (2026-12-30)

- PR #268 merged as `4a65b3e5c9b716f44c4840bcc08dc02887ea5a32`.
- Added fail-closed EPSG:6344 and east/north axis-order validation plus numeric projected-anchor comparison for Stage 2 IR versus citywide terrain headers (maximum allowed anchor delta 0.01 m).
- Existing preview road and terrain artifacts are checked by exact anchor provenance identity; both preview builders use the same non-ballpark PyProj CRS84-to-EPSG:6344 construction. This preview check is not a numeric comparison because the older road asset lacks numeric anchor fields.
- Final GitHub Actions run `52682555269`: **22 tests passed**.
- Numeric anchor audit now passes: the Stage 2 road IR anchor and the independently reconstructed anchor from the exact pinned transform used by the citywide terrain builder agree within 0.0 m (0.01 m tolerance), with matching operation, grid-manifest hash, PyProj, and PROJ versions. The full USGS DEM header comparison remains pending because the public ImageServer returned repeated HTTP 502 errors during source-inventory retrieval. No runtime renderer, road assets, or deployment changed.
- Reference: `research/ROAD_SURFACE_STAGE_4_TERRAIN_CONFORMANCE.md`, PR #268.


## Road/terrain pinned coordinate operation — implementation branch

- Work is in progress on `engineering/road-terrain-pinned-transform`.
- Production Stage 2 road IR builds now use the shared checksum-verified NADCON5 transformation policy and emit operation/accuracy/grid provenance plus numeric projected anchor coordinates. The production CLI fails closed without an explicit grid directory; only direct test-helper calls retain the labeled legacy compatibility path.
- Citywide terrain anchor projection now uses the same shared CRS84 operation as road IR. The numeric anchor audit passed at 0.0 m delta with matching pinned operation and software/grid provenance; generating a full terrain header remains pending USGS service availability.
- No runtime road renderer, production road assets, or deployment changed.


### Numeric shared-anchor verification (implementation detail)

- Production road IR and citywide terrain now both obtain the Gateway Arch preview anchor through `build_transform("OGC:CRS84", grid_dir=...)`, using the same checksum-pinned NADCON5 grid set and PyProj/PROJ versions.
- `scripts/research/validate_road_terrain_anchor_transform.py` independently reconstructs the exact transform used by the terrain builder and compares its numeric projected anchor with the road IR manifest at a 0.01 m tolerance. It also requires matching operation description, pinned grid-manifest SHA-256, PyProj version, and PROJ version.
- This anchor audit deliberately does not download or rebuild the USGS DEM. Two consecutive citywide workflow attempts encountered upstream USGS ImageServer HTTP 502 responses during source-inventory retrieval, including after bounded retries. The DEM acquisition failure is external and does not invalidate the coordinate-operation check.
- The citywide terrain builder records the same operation and grid/version provenance in its output header when a terrain build succeeds. The actual full DEM header comparison remains a later integration check; no citywide DEM output or production road renderer was changed by this work.


## Road/terrain coordinate transform — merged PR #269 (2026-12-30)
- PR #269 merged to main as `15e1c5a848de099c808e96b56e0075464a3910ec`.
- Production Stage 2 road IR compilation now requires checksum-pinned NADCON5 grids and uses the shared AOI-aware transform used by the citywide terrain builder. The manifest records operation, accuracy, grid hash, software versions, and numeric anchor.
- Citywide OSM export passed; world data pipeline tests passed. Numeric road-anchor reconstruction matched the terrain-builder operation at 0.000 m (0.010 m tolerance), with matching grid manifest and PyProj/PROJ versions.
- The full USGS terrain raster/header comparison remains pending because USGS 3DEP source-inventory requests repeatedly returned HTTP 502. No runtime road renderer, production road assets, or deployment changed.

## Terrain NoData spatial audit — PR #270 in progress
- A checksum-verified audit found one 8-connected NoData component, touching only the eastern grid edge: 38,386 pixels (13.7817%); no interior components.
- Road-centerline sampling found 8,238 NoData hits across 123 features, including OSM-attributed Front Street, North Front Street, West Trendley Avenue, and Doctor Martin Luther King Bridge. Sampling interval is at most 1.98 m; this is not road-footprint area.
- The pattern indicates an edge coverage region, but land/water/source coverage and bridge semantics still require authoritative correlation. Do not interpolate the whole strip or treat bridge roads as ground.
- No elevation data, runtime renderer, production road assets, or deployment changed.


## Full-city unified road surface compilation — 2026-12-30

- The full 1,109-tile Stage 3 compiler run passed in CI run [52802524754](https://github.com/aigamedev1984/STL/actions/runs/52802524754).
- All 1,109 indexed 500 m tiles were processed. The source contains 69,305 corridors: 69,242 eligible for current surfaces and 63 non-operational corridors explicitly excluded.
- Output: 6,551 valid surface parts, 824,373 constrained-Delaunay triangles, 38,766 preserved holes.
- 43 same-grade disconnected-component overlap regions across 83 surfaces were locally quarantined; zero entire surfaces were quarantined.
- Full source accounting passed: 69,242/69,242 eligible corridor IDs accounted for, zero unaccounted.
- Compiler time 143.29 s; peak RSS 2,055.77 MiB. The compressed surface asset is 41.47 MB.
- The output remains a research artifact. No runtime road renderer, terrain-conformed road asset, or deployment changed. Stage 4 terrain conformance and Stage 5 runtime tile packaging remain.


## Full-city terrain-conformed road surfaces — 2026-12-30

- CI run [52804337787](https://github.com/aigamedev1984/STL/actions/runs/52804337787) successfully compiled all Stage 3 road surfaces against the validated citywide terrain grid.
- Exact projected road/terrain anchor delta: 0.000 m; pinned NADCON5 grid manifest matched.
- 5,283 ground surface parts generated 4,242,181 terrain-conformed triangles from 815,403 source triangles. Maximum vertical residual: 0.000 m.
- Ground source area: 23,452,206.59 m²; emitted area: 23,400,375.24 m². NoData omission: 0 m². Outside-grid omission: 51,831.36 m² (~0.221%). Area-balance error: 0.00000071 m².
- 1,268 bridge/tunnel/other separate-grade surface parts remain XY-only and are not incorrectly draped to ground.
- Output validator passed checksums, per-surface area/triangle accounting, and every emitted triangle's terrain conformance.
- Research artifact only. No production renderer, production road tile assets, or deployment changed. Next: runtime 500 m tile packaging and seam validation, separate-grade elevation policy, then controlled runtime integration and browser QA.


## Playable Saint Louis survival-map priority reset — 2026-12-30

The project priority is the playable city map, not road geometry in isolation. The next map-completion work is: (1) continuous citywide terrain, streets, and building coverage; (2) visible and queryable residential/commercial/civic/industrial building categories; (3) parks, recreation areas, woods, grass, wetlands, and other meaningful green spaces; (4) stable gameplay-facing identities and spatial queries; and (5) representative citywide visual QA. Geometry accuracy remains important, but small, explicitly isolated coverage gaps must not stop unrelated map layers from advancing.

- PR #274 merged to main as `8a3e5718f7fc9e833ec8b1093d7ff13cb89e3045`. It adds a dormant, fail-closed runtime path for validated terrain-conformed 500 m road-surface tiles and auditable omission metadata. The existing citywide OSM road streamer remains the active fallback until the conformed road package is published and reviewed.
- The main-branch GitHub Pages deployment after the merge completed successfully in run [52816959970](https://github.com/aigamedev1984/STL/actions/runs/52816959970). The deployment build stages citywide terrain, Microsoft building tiles, OSM road tiles, and the separate residential estimate layer from validated workflow artifacts; these generated citywide assets are not committed under `public/data/`.
- Citywide building tiles already carry explicit OSM building semantic matches and a separate residential-landuse-context flag. The context flag is not occupancy evidence. A new runtime overlay is being added to render compact markers only for explicitly matched residential and recognized commercial/civic/industrial building tags, with stable source-feature IDs retained on the instanced marker groups.
- Next map layer after category markers: tiled OSM green-space and recreation polygons, preserving park/wood/grass/wetland classes and separate water semantics. Avoid blanket tree placement over all green land; use area class and canopy evidence where available.
- User browser verification of the current citywide deployment and new map overlays remains pending; automated CI success is not a substitute for visual confirmation.


## Static world release transition — candidate v1 and provider-independent address search (2026-12-31)

### Merged implementation
- PR #301 merged the deterministic static-world candidate packager and pinned-artifact workflow.
- PR #302 merged the Overture/OSM-only semantic package path and inclusion of the non-authoritative residential estimate tiles. Assessor parcel-use, parcel geometry, and zoning fields are excluded from this public candidate pending redistribution review.
- PR #303 merged the static hashed-address index, browser-side query hashing, same-origin index loader, and removal of Nominatim/endpoint override.
- The production Pages deployment after PR #303 completed successfully in run 53013556030. Pages artifact 18350041384 includes data/citywide-address-search/manifest.json and the local index asset (3,660,403 bytes).
- Runtime and Python CI passed. The deployment staging step compiled and validated the address index from the already-baked OSM feature export; it made no geographic provider request.

### Static address index
- 14,630 address records: 14,101 unique base keys, 421 duplicate base keys, and 103 unit hashes.
- Geometry roles: 13,356 building areas and 1,274 address points; boundary relation: 14,600 inside and 30 crossing the city boundary.
- The index stores only SHA-256 base/unit keys, OSM source feature IDs, geometry role, boundary relation, and WGS84 coordinates. It contains no raw address strings or contact/owner fields.
- Browser normalization matches the offline OSM address-key normalizer. Unit hashes disambiguate where mapped; nearby area/point duplicates are clustered and building areas preferred; distant ambiguity and missing matches are reported, never guessed.
- The search query is hashed locally with Web Crypto. Only the same-origin static manifest/index is fetched. The feature is no longer dependent on Nominatim, and no remote fallback exists.
- A source-level audit of every citywide data loader imported by src/main.ts found only relative same-origin ./data/... fetch targets. A scan of the deployed JavaScript bundle found no Nominatim, HTTPS provider URL, OSM API URL, or ArcGIS endpoint; the only http:// occurrence is the standard XHTML namespace.
- User browser verification of representative addresses and a browser-level third-party-network audit remain pending. Some valid addresses may not be present in OSM; a no-match result is only a data-coverage limitation, not evidence that the address/building does not exist.

### Static world candidate run 7
- Candidate workflow run 53013555800 succeeded; artifact ID 18350022460.
- Release ID: stl-world-2026-12-31-snapshot-a.
- Candidate manifest SHA-256: 524dd4613b66cf9aeda7bab77f5e820036843d6fce12fdc7e89b5187980ad743.
- Static release archive: 89,766,152 bytes; SHA-256 c640e0cd5a6719bf18e85b1c772eeb9c95ab7be5c2bb7ccaa5cda1e81a198472. The enclosing Actions artifact ZIP has SHA-256 999e81153ec40f1d81c7c38ac5265f2d933d05ff2fd88e5ece96414cd152cbd5.
- 5,557 assets; 101,650,418 total uncompressed asset bytes. The archive is reproducible from the two pinned source artifacts and the committed residential-estimate file.
- Included: terrain, 152,283 Microsoft building footprints, 69,320 OSM road ways, green space, water, bridge inventory, Overture/OSM-only business semantics, residential estimates, and the static address index.
- Business semantics are deliberately partial: 113,594 city building records; 5,571 buildings with categorized place records; 3,700 buildings classifiable from explicit OSM tags. No Assessor-derived use or zoning data is included. This differs from the current production semantic layer and must not silently replace it.
- Residential estimates: 3,508 features, retained as non-authoritative gameplay priors. Source tiers include 974 ORNL manual 2024 records and 2,534 legacy NGA 2012 unverified records; height methods remain explicitly marked as priors.
- Excluded: Assessor enrichment pending redistribution review; the separate terrain-conformed road-surface replacement pending its quality gate. Existing OSM road tiles remain included.
- Candidate status is deployable: false. It is a temporary Actions artifact, not yet a permanent immutable world release.

### Remaining release work
1. Complete a browser test of local address navigation and verify no third-party geocoding request occurs.
2. Audit all runtime code/assets for other cross-origin geographic requests and implicit remote fallbacks.
3. Resolve Assessor-derived semantic redistribution rights, or obtain an explicit decision to ship without that coverage.
4. Publish the static world archive as a permanent, immutable, versioned asset and pin the exact release ID/digest in Pages deployment instead of downloading expiring workflow artifacts.
5. Keep the provisional coordinate origin and the road-surface quality gate explicit; neither is to be disguised as resolved.

