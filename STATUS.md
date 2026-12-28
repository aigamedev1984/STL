# Project Status

**Last updated:** 2026-12-28  
**Current stage:** Stage 1 — Downtown Feasibility Laboratory  
**Overall state:** Stage 0 is complete. Stage 1 has verified the 2017 USGS lidar source CRS, vertical accuracy, independent NVA sampling, 3DEP program terms, pinned Overture AOI, four-tile LAZ inventory, OSM source reconciliation, and OSM/Overture geometry preservation. The corrected footprint-constrained roof-candidate experiment is complete but remains research-only because class-1 returns are unclassified and height outliers persist. The targeted NGS control-point LiDAR inspection also completed successfully: it found nearby returns around the Arch headwall and Old Courthouse dome, but neither mark qualifies as a direct independent accuracy checkpoint. Independent horizontal/geometric validation, robust building-height validation, tile-format/performance experiments, and deployment validation remain.  
**Implementation state:** No game runtime, city geometry, or production baking pipeline has been implemented. Only research tooling and project documentation exist.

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
- [ ] Perform independent horizontal/geometric checks. The 2017 accuracy report provides only qualitative visual checks on selected points, not a numeric horizontal accuracy statistic.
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
- [ ] Benchmark 256 m, 512 m, and hierarchical tile strategies; do not commit to a production tile size before measurements.
- [ ] Establish measured browser load, memory, rendering, and streaming results before committing to production architecture.
- [ ] Validate Cloudflare Pages preview deployment and limits.
- [ ] Establish a representative real-GPU benchmark environment; CI results alone are not GPU performance evidence.
- [ ] City Assessor geometry/height data remain excluded from public runtime outputs unless written permission or a clearly applicable redistribution license is obtained.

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
- The 2012 fallback has unresolved vertical datum metadata and is not approved.
- City Assessor redistribution requires written permission.
- Overture AOI coverage is verified, but only 32.0% of parent building features have explicit heights; the remaining buildings require lidar-derived or clearly labeled estimates. The identified Microsoft sub-metre height is rejected and the roof-height conflict quarantined.
- The 2017 downtown LAZ tiles contain no class 6 building points. Class 1 returns are unclassified and cannot be assumed to be buildings; footprint-constrained extraction and QA are required before deriving heights.
- OSM/Overture source-ID and polygon geometry comparisons are complete, but they are not independent positional validation because Overture cites the same OSM objects. LiDAR/ground validation is still required.
- Tile format and dimensions remain experimental.
- Cloudflare Pages preview and real-GPU performance are not yet validated.

## Next action
The live cross-collection source audit completed on 2026-12-28 (workflow run 52321799941 / run #206, commit c5fcabf8b9d8461ed90bf247fec41a4d5aa032ef; artifact 18059059362, SHA-256 035616b3f558ed7243dd0cbb2a73ad096907b367b328c4c37c0e1afd799a9220). OSM snapshot timestamp: 2026-12-28T15:04:31Z. Pinned Overture release 2026-12-16.0, schema v2.1.0, generated 2026-12-28T15:05:18Z.

The combined same-type and cross-collection audit establishes:
- **OSM parent way 1349287640**: valid two-level residential polygon, 2,011.803 m², last edited 2025-01-18. Best same-type Overture parent candidate a7597c4d-d632-4c88-86df-239dd7c99a22 (source way 313319770@12; height 87 m) has IoU 0.614812 and 1,236.880 m² intersection. Its geometry is 61.481% of the OSM polygon; the union of all same-type Overture parent geometries covers only 61.481%, leaving 38.519% of the OSM polygon outside that collection. The Overture candidate is not an exact duplicate and its 87 m / 28-level tags conflict with the unmatched OSM two-level tag. Nearest Overture building-part candidates do not intersect. Treat as an unresolved source/classification/geometry discrepancy; do not auto-merge.
- **OSM Hilton West Tower part way 481119267**: valid 903.264 m² building part, height 69 m / 22 levels, last edited 2024-11-02. No Overture building_part candidate intersects it; the nearest part is 51.225 m away. However, the union of Overture parent-building geometries covers 99.998% of its footprint: the Hilton parent feature covers 77.97%, and an adjacent parking parent covers 22.028%. This is a vertical segmentation/semantics gap: the horizontal area is represented by parent polygons, but the dedicated 69 m tower part is absent. The hotel parent has only an 8.235 m Overture height, which must not be substituted for the West Tower height.
- Both unmatched OSM objects predate the pinned Overture release. They are not explained by post-release edits.
- Four Overture parent features have no OSM source records; all are outside both 512 m imagery samples.
- All 32 Gateway Arch building-part source versions match current OSM. Four low-return parts have non-zero min_height and/or roof:height tags. Keep the Arch out of generic roof-height derivation.

The extended NGS inventory completed on 2026-12-28 (workflow run 52320375797 / run #200; artifact 18059628747, SHA-256 9a880b34a8d5e88ac43e0cc01c1a7c4057011be982372fcca2f88ef6263acd2f). It found 61 valid marks within 5 km, including 11 adjusted positions and six with NAD83(2011) 95% horizontal network accuracy estimates of 0.91–1.48 cm. Three Missouri survey disks (AA8572, AA8573, AA8574) have good recorded condition and 2011 recovery notes; the nearest is 2.846 km from the Arch search center. A fourth candidate (DF7917) is across the river in Illinois and was last recovered in 2002. None lies within the current four-tile LiDAR inventory; none is accepted as an accuracy checkpoint until its physical location is positively identified in imagery. The existing nearby JC1598 courthouse spire remains third-order, and JC0188 remains ±3 m horizontal; neither is a sub-metre control.

The Gateway Arch now has an authoritative parametric design baseline recorded in `research/results/gateway-arch-design-reference-summary.json`: the NPS 630 ft height/width and triangular cross-section dimensions, plus the published flattened/weighted-catenary centroid equation and linear cross-sectional-area taper described by Osserman (2010). Use this as a separate hero-landmark path; it is a mathematical design reference, not an as-built survey.

Next:
1. Export 256 m MSDIS orthophoto samples around AA8572, AA8573, AA8574, and DF7917, then inspect whether each monument/recovery location can be identified precisely enough to serve as a horizontal checkpoint. These points are outside the current LiDAR tile inventory.
2. Build and validate a research-only parametric Gateway Arch mesh from the NPS/Osserman equation. Verify overall envelope, cross-section taper, symmetry, and topology before any runtime integration.
3. Inspect the Hilton West Tower and way 1349287640 against the orthophoto and targeted 2017 LiDAR returns. Validate the 69 m tower height independently; do not promote the unmatched parent geometry or any height automatically.
4. Continue independent horizontal/geometric QA and building-height validation for ordinary buildings; then benchmark OGC 3D Tiles/glTF against a custom documented tile format, compare 256 m/512 m/hierarchical tiles, measure browser load/memory/render/streaming, and validate Cloudflare Pages preview deployment.

Do not begin production city-data baking or runtime implementation until the remaining source, accuracy, format, performance, and deployment gates are documented.
