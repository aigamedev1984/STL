# Changelog

Notable project changes are recorded here. Entries distinguish repository setup from playable features.

## 2026-12-28
- Verified the floor-height hard gate on a second pinned Overture refresh (run 52357216040): stable feature hash matched, all seven subtype groups failed, and all 193 floor-only features were rejected with zero candidates emitted.
- Added a gated research assessment of the CityWorks BUILDINGS layer. The service advertises height and roof attributes, but City terms require written permission for redistribution; units, vertical reference, accuracy, and lineage remain unresolved. No feature records are ingested.
- Committed a provenance-backed floor-height calibration summary and made the pinned Overture refresh verify the source hash, leave-one-out metrics, and zero-candidate quality-gate result.
- Floor-count calibration result: the pinned downtown OSM-only sample failed leave-one-out screening (49 pairs; MAE 7.02 m; p90 absolute error 14.62 m; 48.98% within 5 m). The fallback is rejected for this AOI; a hard quality gate now emits zero candidates when the model is poor.
- Added a research-only floor-count calibration audit to test whether OSM-only paired height/floor records can support cautious low-confidence estimates for floor-only features; the Gateway Arch, mixed-source records, and parents replaced by parts are excluded. Results are not production height truth.
- Merged PR #131: added deterministic byte-budgeted resource-cache planning with pinned resources, request priority, LRU retention, and in-flight reservations.
- Merged PR #132: added bounded resource-request scheduling, obsolete-request cancellation planning, capped exponential retry backoff, and exact-identity stale-response rejection.
- Merged PR #133: upgraded tile payloads to v1.2 and emitted independently checksummed per-tile/per-LOD geometry resources; validation reconstructs source-derived partitions at every LOD.
- Merged PR #134: added screen-space LOD selection using projected pixel error and hysteresis; this is a policy, not a renderer integration.
- Merged PR #135: added same-input raw/gzip comparison of legacy all-LOD tile payloads against split base-plus-selected-LOD downloads; this is a packaging comparison, not an end-to-end browser benchmark.
- Fixed the NGS control imagery workflow so [refresh-ngs-control-imagery] installs the isolated projection environment required for four 256 m NCAT-transformed image exports; the first attempt skipped the environment and produced no samples.
- Replaced the retired Kumi Overpass endpoint with the current Private.coffee global endpoint and added endpoint configuration tests.
- Added provenance-stamped union-coverage, 5 km NGS control, Gateway Arch mathematical-reference, and MSDIS overlay QA summaries. Added opt-in exports of 256 m orthophoto samples around four high-accuracy NGS control candidates.
- Optimized the focused OSM parent-relation audit after all Overpass endpoints returned HTTP 504: query only relation metadata/member references (no geometry), shorten the timeout, and reuse current way metadata from the existing AOI query.
- Added a focused Overpass audit of explicit parent relations for the six OSM ways involved in the nested residential/tower and Hilton East/West Tower comparisons. Relation membership, tags, roles, versions, and timestamps are recorded separately from geometric containment; query failure is reported without aborting imagery QA.
- Cross-collection source audit confirms the OSM Hilton West Tower part is absent from Overture BuildingPart (the broad hotel parent is not a valid height substitute) and a separate two-level residential polygon is nested around an 87 m Overture tower geometry. Locked OSM-primary building/part coverage and conservative overlap reconciliation; never deduplicate overlapping polygons or transfer parent heights without resolving vertical relationships.
- Live same-collection geometry checks found a partial parent-footprint overlap (IoU 0.614812) with conflicting OSM/Overture height semantics, and no Overture building-part overlap for the Hilton West Tower part. Added a cross-collection follow-up so parent features can be checked as possible representations of missing building parts.
- Recorded an evidence-based data-handling decision: exclude the Gateway Arch and its 32 vertically segmented Overture parts from generic building-roof height derivation; keep it on a separately validated hero-landmark geometry path. PR #87 adds nearest-geometry context for the two pre-release OSM source gaps.
- Live source audit run 52319037105 found the two unmatched OSM objects predate the pinned Overture release and both intersect the Old Courthouse sample; all 32 Arch part source versions match current OSM. PR #87 adds nearest-geometry context to determine whether alternate Overture polygons represent the unmatched objects.
- Added source-provenance diagnostics to the live orthophoto overlay report: unmatched OSM parent/building-part objects, current tags/versions/timestamps, geometry bounds, Overture features without OSM sources, and current OSM metadata for all 32 Gateway Arch parts. Reuses the existing OSM query and pinned Overture artifact.
- Merged PR #80: the overlay source-layer builder now uses predecoded Overture geometry from the validated GeoJSON/WKB artifact instead of calling the removed raw decoder. The new source-layer regression test and full PR CI passed; the live overlay rerun is pending.
- The corrected live run (52316074906) passed the Shapely 2.2 vectorized transformation but then stopped on a stale Overture geometry decoder reference after the artifact had already been decoded. Replaced that call with the validated in-memory geometry and added a regression test for source-layer construction; rerun after merge.
- Merged PR #78: replaced the deprecated Shapely 2.2 transform adapter with shapely.transform(..., interleaved=False); the new coordinate-projection regression test and full PR CI passed. The corrected live imagery overlay rerun is pending.
- The first live [refresh-msdis-imagery] run (52315336318) successfully refreshed the pinned Overture geometry artifact and exported both georeferenced MSDIS samples, but the overlay stopped before producing images because Shapely 2.2 changed/deprecated the legacy shapely.ops.transform path. Replaced it with the supported vectorized shapely.transform(..., interleaved=False) API and added a regression test; rerun after merge.
- Merged PR #76: the overlay pipeline validates image checksums, pixel size, world-file transform and extent; validates pinned Overture release/schema/AOI; and renders temporary current-OSM/Overture overlays for both downtown samples. PR CI passed the standard tests, isolated dependency checks, and synthetic geospatial overlay tests. The live overlay output is pending the explicit [refresh-msdis-imagery] main-branch run.
- Added a research-only OSM/Overture footprint overlay workflow for the two orthophoto samples. It consumes per-feature GeoJSON/WKB from the pinned Overture AOI artifact produced in the same run and current OSM geometry from Overpass; source provenance is retained and interpretation is limited to qualitative omission/gross-shape QA because the WGS84-to-image coordinate operation reports 4 m accuracy and no downtown-local imagery checkpoint exists.
- Extended the opt-in Overture AOI artifact (main-branch token [refresh-overture]) to include per-feature geometries serialized as GeoJSON or WKB hex, enabling temporary overlay QA against the 2024 MSDIS downtown imagery without committing source geometry.
- Completed the Old Courthouse downtown sample export: 512 m square, 3414 × 3414 RGB JPEG at 0.14997 m/pixel, EPSG:26915 sidecars verified, and 15 cm primary source coverage confirmed at all five identify points across tiles 7440_42773 and 7440_42788. The sample was visually inspected and shows dense downtown rooftops and streets; it remains a temporary CI artifact and was not committed.
- Completed the first live MSDIS Arch imagery QA export: 512 m square, 3414 × 3414 RGB JPEG at 0.14997 m/pixel, EPSG:26915 world/projection sidecars verified, and 15 cm primary source coverage confirmed at all four corners and center across tiles 7440_42773 and 7440_42788. Maximum NCAT local horizontal error estimate was 0.03031 m. The image was visually inspected; it remains a temporary CI artifact and was not committed.
- Added a parameterized MSDIS downtown imagery export for two 512 m samples: Gateway Arch headwall mark JC0188 and Old Courthouse dome mark JC1598 (locator only). Four project-CRS corners and center are transformed through NOAA NGS NCAT (NAD83 2011 to NAD83 1986/UTM15), then exported as RGB JPEGs with explicit world-file and EPSG:26915 projection sidecars. The export records high-resolution primary imagery catalog coverage at the sample center and four corners. JPEG intentionally omits the NIR source band rather than mislabeling it as alpha. The pinned pyproj dependency is isolated to research; imagery and reports remain temporary CI artifacts and are never committed.
- Added a standard-library, temporary-only inspector for the MSDIS 2023/2024 county orthophoto metadata archive, with synthetic ZIP/XML/XLSX/DBF/shapefile tests and an opt-in `[refresh-msdis-imagery]` main-branch workflow step. It verifies archive byte count and SHA-256, parses the statewide accuracy workbook and seamline polygons, and never downloads county imagery pixels.
- Confirmed the Gateway Arch/downtown AOI was captured by MSDIS imagery on 2024-02-23 from WGS84 seamline polygons (two AOI intersections at 13:27 and 13:28; the Arch locator is inside the 13:28 polygon). The 2024 Missouri statewide accuracy workbook contains 60 checkpoints and recomputes to 0.3114 m radial RMSE / 0.5390 m NSSDA 95% horizontal accuracy. Its only 'St Louis' checkpoint is ~25.87 km from the Arch and not explicitly St. Louis City; the workbook E/N coordinate columns also appear reversed. Thus 0.539 m is statewide context, not downtown-local accuracy. The imagery is 0.15 m GSD and CC BY 4.0; it remains a visual QA candidate. EPSG:6344-to-EPSG:26915 still requires official NGS NCAT or a verified NADCON5 grid; the local 1 m/ballpark fallback is rejected. The separate City STL_ORTHO2024 service remains excluded due blank license metadata.
- Completed the targeted NGS control-point LiDAR inspection (workflow run 52300801306) on two checksum-verified 2017 LAZ tiles. Nearby ground returns around Arch headwall benchmark JC0188 are 0.452 m below its published disk elevation, consistent with the datasheet's approximate 0.5 m disk-above-ground description but not a direct monument return; a high return near Old Courthouse dome mark JC1598 is physically plausible but has no independent height reference. Bohemian Church mark JC1590 remains outside the approved tile inventory. Added a compact provenance-recorded result and kept horizontal accuracy claims unverified.
- Added a provisional Arch/downtown AOI and a standard-library USGS 3DEP work-unit preflight tool with unit tests and pinned GitHub Actions workflow; live query and 7 unit tests passed. The VPC inventory identified four AOI-intersecting LAZ tiles (24.28M points, 108.54 MiB total; all four HTTP 200), including the Arch tile 7448_4278. All four AOI-intersecting original LAS 1.4 headers passed byte-range validation: compressed point format 6, WKT EPSG:6344 + EPSG:5703/GEOID12B, point counts, file sizes and projected bounds match VPC. The four-tile VPC inventory and complete header report are preserved as provenance-recorded snapshots. Added a standard-library inspector for the 2017 Accuracy Report, QC/calibration workbooks, and NVA/VVA checkpoint DBF/SHP/PRJ files. The official report confirms project-wide DEM NVA RMSEz 0.037 m, VVA RMSEz 0.044 m, VVA 95th percentile 0.080 m, and NVA 95% confidence 0.072 m; all stated vertical limits are met. Horizontal accuracy remains qualitative only. Added a structured accuracy-table parser and a provenance-recorded summary of the official metrics.
- Merged Stage 1 source-validation research PR #2 (squash commit 92e2f159320986b98a1870fce4227c27a615825a).
- Completed assistant review and merged Stage 0 PR #1 using squash merge.
- Corrected the operating model: the assistant owns all coding, repository operations, pull request review/merging, and deployment; the promoter's role is limited to browser/real-world verification.
- Automated WESM query now reports EPSG:6344 horizontal, EPSG:5703 vertical, GEOID12B, QL2, and 1 m DEM GSD for the 2017 St. Louis work unit intersecting the provisional AOI; original file headers and independent controls remain pending.
- The 2012 legacy WESM record reports vertical Unknown/GEOID09, conflicting with the OpenTopography Geoid03 catalog; the 2012 fallback is on hold.
- Extended Stage 1 source research: identified USGS WESM/LAS-header metadata as the authoritative path to resolve the lidar CRS conflict; identified a public City Assessor building layer and its redistribution restriction; documented Overture building-height provenance and ODbL obligations.
- Updated Stage 1 gates to prevent publishing City Assessor-derived data without permission and to require project-specific lidar work-unit coverage/CRS validation.
- No application code, city geometry, raw datasets, or 3D assets added.

## 2026-12-27
- Initialized the previously empty GitHub repository with a minimal README bootstrap commit on the main branch.
- Created the stage-0/engineering-foundation branch.
- Added Stage 0 governance, status, architecture, decision, roadmap, performance, and data/asset documentation for review.
- Added a preliminary research audit identifying a 2017 St. Louis QL2 lidar source, a horizontal CRS metadata conflict requiring source-file verification, municipal GIS source dates, and benchmark/hosting constraints.
- No application code, external dependencies, city datasets, or runtime features added.


- Optimized research CI: routine checks remain fast; full LAZ header and accuracy inspections run only on explicit source-refresh commits, avoiding repeated downloads and public-service rate limits.


- Added an independent 1 m DEM sample cross-check for the 35 NVA checkpoints. All 35 samples succeeded; nearest-neighbor and bilinear returned identical values, with RMSE 0.04349 m and p95 absolute residual 0.08446 m.


- Extended the USGS metadata inventory to extract project-specific access/use constraints, distribution liability, citation and metadata-standard fields from FGDC XML.


- Verified USGS 3DEP program-level public-domain/no-use-restrictions terms and recorded the project's FGDC “Unknown” access/use fields. Excluded the restricted St. Louis County grid and boundary metadata with unresolved placeholder terms.


- Added a pinned Overture Buildings/BuildingPart AOI inventory using the official Python client and STAC index; the research-only dependency is isolated from the game runtime.

- Queried the pinned Overture 2026-12-16.0 Buildings and BuildingPart collections for the Arch/downtown AOI; recorded feature counts, height/floor coverage, source mix, and the need for per-feature outlier QA.

- Audited all 503 Overture AOI features by bbox and source; matched the 192 m OSM feature and 32 linked parts to the Gateway Arch, rejected an implausible Microsoft ML height, and quarantined a roof-height conflict.

- Added an isolated, chunked LAS 1.4/LAZ point inventory for the four approved 2017 USGS tiles, with checksums, classification/return summaries, and no retention of raw point-cloud files.

- Corrected the lazrs research dependency to 0.8.2 (laspy 2.7.0 requires lazrs below 0.9.0) and added PR-time dependency installation/import checks after the first live run caught the resolver conflict before point processing.

- Isolated the research dependency validation in a dedicated virtual environment after the runner's global Python environment reported an unrelated system package inconsistency.

- Confirmed clean installation of the pinned LAZ research stack (laspy 2.7.0, lazrs 0.8.2, pyproj 3.8.0), successful `pip check`, package imports, and 43 passing tests; queued the full four-tile point inventory rerun.

- Added `STATUS.md` to the source-refresh workflow push path filter so a documented refresh request can trigger the opt-in LAZ point inventory.

- Completed the first four-tile USGS LAZ point inventory (24.28M points; 108.54 MiB). All downloads, checksums, decoded point counts, CRS and VPC/header bounds validated. The AOI contains no class 6 building points; class 17 is bridge deck and 63.24% of returns are unclassified. Added a provenance-recorded compact summary and corrected the inspector to report actual package versions and LAS class names. The next building-height experiment will constrain unclassified returns by validated OSM/Overture footprints.

- Added a pinned-release, opt-in raw OSM versus Overture Buildings/BuildingPart source-ID comparison for the same Arch/downtown AOI, with Overpass fallback endpoints, version-match reporting, and standard-library unit tests. Live source counts remain unverified until its refresh workflow runs.

- Completed the first live OSM/Overture source-ID reconciliation for the pinned 2026-12-16.0 release. All 433 Overture parent-building OSM source IDs and all 66 building-part IDs matched current OSM; raw OSM coverage was 99.77% for parent buildings and 98.507% for parts. One raw OSM object in each category is absent from Overture source records; three parent source versions differ. Committed the compact result and advanced the next gate to polygon geometry comparison.

- Added a research-only OSM/Overture polygon geometry QA tool with OSM multipolygon reconstruction, pinned Overture WKB decoding, EPSG:6344 projection, IoU/area/centroid/Hausdorff metrics, isolated pinned spatial dependencies, and geometry unit tests. Live results are pending.

- Completed the first live OSM/Overture polygon comparison: all 433 matched parent-building and 66 building-part pairs had IoU >=0.98; no matched geometries were missing or invalid. Recorded the largest parent discrepancy (1.38 m Hausdorff) and two raw OSM objects absent from Overture. Explicitly classified the result as source-geometry preservation, not independent positional accuracy, and advanced the next gate to LiDAR/ground validation.

- Added an opt-in footprint-constrained LiDAR roof candidate experiment. It uses class 1 first returns within Overture parent/part footprints, a 2 m class-2 ground grid, nearest-ground interpolation, source-height comparison, checksum validation, and temporary-only LAZ handling. Pinned SciPy and spatial dependencies remain research-only; live extraction results are pending.


- Completed the first footprint-constrained 2017 LiDAR roof-candidate experiment. Recorded per-footprint candidate/ground-support metrics and Gateway Arch part comparisons; results show a useful feasibility signal but expose overlapping-footprint duplicates, incomplete ground support, and significant outliers. Added a compact provenance-linked summary and kept all derived heights explicitly research-only.


- Fixed duplicate LiDAR point assignment across overlapping building footprints. Each return is now assigned once to the smallest containing footprint with deterministic tie-breaking; the large-chunk path uses vectorized NumPy sorting. Added regression tests and passed PR CI. A fresh live roof-candidate run is queued to measure the corrected distributions.


- Fixed missing per-run overlap accumulator and footprint-area initialization in the LiDAR roof-candidate extraction path. Added an end-to-end synthetic LAS regression test that executes the complete footprint-return extraction function. The isolated CI environment passed all 11 roof-extraction tests, including the new integration test. A fresh live run from the corrected main revision is queued.


- Added a NOAA NGS Data Explorer radial-search inventory for published survey-control marks near the Gateway Arch. The opt-in report preserves position/vertical datum, source, and order metadata and is explicitly limited to candidate-control discovery pending datasheet and physical-mark validation.


- Recorded the first NOAA NGS Arch-area control inventory: 26 marks within 2.5 km, but only two with ADJUSTED horizontal positions (both NAD 83(1997), position order 3). The nearest marks are mostly handheld-GPS or map-scaled positions and are not accepted as precise horizontal controls. Original datasheet review and datum transformation remain required.


- Inspected all 26 NOAA NGS PID detail records. The only two adjusted horizontal-position candidates are courthouse/church spires (NAD 83(1997), order 3); the closest ground benchmark has HD_HELD1 position quality but NAVD 88 vertical order 1, class 1. A nearby SCALED mark is reported MARK NOT FOUND. No mark is accepted for horizontal accuracy QA yet; original datasheets are queued for inspection.


- Retrieved and reviewed three original NGS datasheets. Identified JC0188 as a first-order Class I NAVD 88 benchmark physically located on the Gateway Arch pedestrian-subway headwall (136.310 m), with ±3 m horizontal position and stability class C. Confirmed JC1598 and JC1590 are third-order adjusted spire-top horizontal landmarks without published orthometric heights. Added official NCAT transformations as the next datum-validation step; no point is yet accepted as a horizontal accuracy checkpoint.


- Tested NGS NCAT transformations. The Arch headwall benchmark (NAD83(1986)) transformed to NAD83(2011) with ~2 cm local transformation error, but its source coordinate remains ±3 m. The two spire landmarks' direct NAD83(1997) requests returned N/A. NGS Technical Report NOS NGS 63 identifies Missouri's NAD83(1997:MO) as its HARN realization; the NCAT request now uses the documented NAD83(HARN) label for the corrected run.


- Completed the corrected overlap-resolved LiDAR roof-candidate experiment across all four 2017 tiles. Unique candidates: 1,222,983; ground-referenced: 889,439 (72.727%); 108/167 eligible footprints within 5 m of mixed-source Overture heights. Four Arch parts still produced near-ground candidates; all results remain research-only. Committed compact results and checksums.
- Completed NGS NCAT transformations for JC0188, JC1598, and JC1590 into NAD83(2011)/UTM15N using the Missouri HARN mapping. Transformation errors are recorded separately from source coordinate accuracy.


- Added a targeted NGS control point-cloud inspector that uses NCAT-transformed coordinates, verifies LAZ checksums/headers/CRS, and reports nearby return/z summaries plus the JC0188 NAVD 88 benchmark comparison. The current four-tile inventory covers JC0188 and JC1598; JC1590 is outside the current tile bounds and is explicitly reported as uncovered.


- Committed the successful NGS NCAT transformation summary required by the targeted LiDAR control inspector. The first opt-in point-cloud run stopped before tile download because this input file was missing; the workflow now validates the JSON before running and will be rerun after merge.
