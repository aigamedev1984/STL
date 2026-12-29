# Stage 1 research tools

## USGS lidar work-unit preflight

The script at scripts/research/query_usgs_lidar.py queries the official USGS 3DEP Lidar Point Cloud index (MapServer layer 8) for the provisional Gateway Arch/downtown AOI.

It returns the intersecting work-unit footprints and available metadata fields, including:
- project and work-unit identifiers,
- collection dates and quality level,
- horizontal CRS,
- vertical CRS and geoid,
- point-cloud, source DEM, and metadata links.

The script uses only the Python standard library. Run it from the repository root:

    python3 -m unittest discover -s tests -p "test_*.py" -v
    python3 scripts/research/query_usgs_lidar.py

The machine-readable report is written to artifacts/usgs-lidar-preflight.json. The query has been run successfully: the 2017 St. Louis work unit intersecting the provisional AOI reports EPSG:6344 horizontal, EPSG:5703 vertical, GEOID12B, QL2, and 1 m DEM GSD. The live report is retained as a 30-day GitHub Actions artifact.

## Linked resource inventory

The script at scripts/research/inspect_usgs_lidar_resources.py reads the preflight report, lists objects in the USGS metadata prefix, inspects XML geographic bounding boxes, and checks the linked point-cloud directory listing. Run it after the preflight query:

    python3 scripts/research/inspect_usgs_lidar_resources.py

It writes artifacts/usgs-lidar-resource-inventory.json when explicitly refreshed. The committed snapshot records four AOI-intersecting tiles, including the Arch tile 7448_4278; all four LAZ links returned HTTP 200. The normal CI workflow does not re-query the VPC catalog on every push.

## Original LAZ header inspection

The script at scripts/research/inspect_laz_header.py reads the LAS public header and any required EVLR metadata for every AOI-intersecting LAZ tile in the committed VPC snapshot, using HTTP byte ranges only. It identifies the Arch tile separately and checks LAS signature/version, compression, point count, WKT EPSG codes, file size, and coordinate bounds against the VPC metadata. It does not download or decompress point records. All four AOI tile headers have now passed the checks: point count, file size, projected bounds, compression, and WKT EPSG codes agree with the VPC catalog. The exact report is preserved in research/results/usgs-2017-aoi-laz-header-inspections.json. Run it against the versioned snapshot:

    python3 scripts/research/inspect_laz_header.py --input research/results/usgs-2017-arch-aoi-vpc-inventory.json

It writes artifacts/usgs-lidar-header-inspection.json. The main-branch GitHub Actions workflow runs this check against the versioned snapshot and uploads the report with the WESM query output. The current verified report is also preserved as a small metadata-only research snapshot.

## Important interpretation limits

- The AOI in research/aois/arch-downtown-preflight.geojson is provisional and exists only to query source coverage. It is not the final bake boundary.
- An index-footprint intersection proves only that a catalog work unit intersects the AOI. It does not prove complete coverage, valid point returns, vertical accuracy, or that the tile is suitable for building-height extraction.
- A metadata XML bbox is not automatically a LAZ tile footprint; the VPC STAC features are the per-tile geometry/asset source. Inspect the original LAS/LAZ header and checkpoint accuracy before baking.
- Before baking, inspect the linked XML metadata and original LAS/DEM headers, verify CRS/geoid, and inspect the project's checkpoint/accuracy report.
- The script does not download raw point clouds, transform coordinates, or generate game assets.


## Accuracy report and independent checkpoint inspection

The script at scripts/research/inspect_usgs_accuracy.py downloads only the small 2017 Accuracy Report and Acquisition Processing Report PDFs, QC/calibration XLSX workbooks, NVA/VVA/calibration DBF and SHP files, and their PRJ definitions. It extracts PDF text when `pdftotext` is available, parses workbook rows and DBF attributes, computes candidate residual statistics, and reads checkpoint point coordinates. It does not download any LAZ/LAS point-cloud files.

Run it against the committed VPC source snapshot:

    python3 scripts/research/inspect_usgs_accuracy.py --snapshot research/results/usgs-2017-arch-aoi-vpc-inventory.json

It writes `artifacts/usgs-lidar-accuracy-inspection.json`. The main-branch workflow runs this inspection and uploads the report; accuracy values must be reviewed before the source data-bake gate can pass.


### Official 2017 vertical-accuracy results

The extracted USGS Accuracy Report states these project-wide derived DEM results:

| Result | Count | RMSEz | 95% confidence | 95th percentile |
|---|---:|---:|---:|---:|
| Overall | 60 | 0.040 m | 0.078 m | 0.079 m |
| NVA | 35 | 0.037 m | 0.072 m | 0.079 m |
| VVA | 25 | 0.044 m | 0.086 m | 0.080 m |

The report's limits are NVA RMSEz <=0.10 m, NVA 95% confidence <=0.196 m, and VVA 95th percentile <=0.294 m. The reported results meet those limits. The separate unclassified swath NVA table reports 35 checkpoints, RMSEz 0.033 m and 95% confidence 0.064 m. The calibration-control table reports 20 points, RMSEz 0.020 m and 95% confidence 0.035 m.

These statistics cover the 2017 St. Louis City/County project (about 626 square miles); they are not a per-tile or per-building guarantee. The report includes visual horizontal checks on selected features but no numeric horizontal accuracy statistic. The extra Z311 workbook row and the narrative/table calibration count discrepancy are documented in RESEARCH_AUDIT.md.


## Source refresh controls

Routine pull-request and main-branch CI runs unit tests and the small WESM coverage query. To avoid repeatedly downloading public source reports or rate-limited LAZ headers, the full inspections are opt-in on main:
- Include `[refresh-lidar-headers]` in the merge commit title to rerun all four original LAZ header checks.
- Include `[refresh-lidar-accuracy]` to redownload and reparse the accuracy/checkpoint reports.
- Include both tokens when both inspections need refreshing.

These checks are triggered and maintained by the project developer; the promoter does not need to operate GitHub or run commands.


### Independent NVA DEM sample cross-check

The accuracy inspector also samples the 35 NVA checkpoint locations from the public 1 m bare-earth DEM ImageServer using EPSG:6344 input coordinates. It requests both nearest-neighbor and bilinear interpolation at 1 m pixel size, then reports bias, RMSE, MAE and 95th-percentile absolute residual against surveyed checkpoint Z. The service's native spatial reference is WKID 26915, while the original LAS/checkpoint source is EPSG:6344; the request supplies EPSG:6344 explicitly and the returned sample metadata is checked before accepting the comparison. No datum transformation is assumed without evidence. VVA points are not sampled against the bare-earth DEM.


The first independent sample returned all 35 NVA values (no NoData) and identical results for both interpolation requests. The resulting residual statistics were mean bias -0.018872 m, RMSE 0.043492 m, MAE 0.033573 m, 95th-percentile absolute residual 0.084463 m, and maximum absolute residual 0.089469 m. Returned sample coordinates use Esri WKID 102384 (NAD83(2011)/UTM Zone 15N), consistent with EPSG:6344. The official report's NVA RMSE is 0.037 m; the independent sample is close and remains below the 0.10 m limit.


### Project-specific source terms

The source inventory tool extracts FGDC access constraints, use constraints, distribution liability, disclaimers, citation details and metadata-standard fields from the project's XML metadata. It runs on the explicit `[refresh-lidar-headers]` source refresh, alongside the LAS header inventory. General USGS 3DEP public-domain guidance does not replace inspection of the actual project metadata.


### Source terms outcome

USGS 3DEP's program page says all 3DEP products are free of charge and without use restrictions; the USGS Science Data Catalog identifies its lidar point-cloud collection as public domain. The 2017 St. Louis project FGDC XML itself records access/use as `Unknown`, so both facts are preserved. The separate St. Louis County grid has a no-sharing restriction and the project boundary shapefile metadata has only placeholder terms; both are excluded. NVA/VVA/calibration checkpoints remain internal QA only. See `research/results/usgs-2017-source-terms-summary.json`.


## Overture Buildings AOI inspection

The current pinned release is `2026-12-16.0` / schema `v2.1.0`; the Buildings collection is ODbL-1.0. The research script uses `overturemaps==2.2.0` and the Python API's explicit release argument. It queries only the approved Arch/downtown bbox using the STAC index; a STAC-index fallback warning is fatal so the tool cannot silently scan the global dataset.

The query covers both `building` and `building_part`, and summarizes height/floor/roof-property completeness, source dataset distribution, source update-time range, part relationships, and geometry/bbox presence. Height and roof height are in metres. The release's bbox field-order change is handled by the client/schema; any direct SQL must access named bbox members, not positional order. Overture's CLI follows latest release by default, so the pinned Python API is used for reproducibility. The extracted AOI summary and per-feature geometry are retained only as workflow artifacts. Geometry is serialized as GeoJSON or WKB hex so a later overlay tool can decode it; no raw geometry dump is committed to source history. The live refresh is opt-in via a main-branch commit title containing [refresh-overture], or is run as a dependency of [refresh-msdis-imagery] for the approved orthophoto overlay.


### First Overture AOI result
The 2026-12-16.0 query returned 437 building features and 66 building parts. All have geometry and bbox. Parent-building explicit height coverage is 32.037% and floor coverage 63.616%; building-part height coverage is 81.818%. Parent source records include OpenStreetMap and Microsoft ML Buildings; all part source records are OpenStreetMap. See RESEARCH_AUDIT.md for complete metrics and the pending outlier review. The full query result, including serializable feature geometries for temporary image-overlay QA, is a GitHub Actions artifact, not a committed geometry dump.


### Per-feature review
All 503 AOI features have geometry and bbox, with no duplicate IDs; all 66 building parts have a parent in the same AOI. The 192 m OSM parent feature and 32 linked parts spatially match the Gateway Arch (approx. 74.4 m × 187.6 m bbox). Its 63-floor tag is not used. A Microsoft ML 0.027 m height is rejected and a 13 m roof height on an 8.5 m parent is quarantined. See `research/results/overture-2026-12-16-arch-downtown-summary.json`.


## USGS LAZ point-cloud inventory

`scripts/research/inspect_usgs_lidar_points.py` is an opt-in Stage 1 experiment. It downloads the four AOI-intersecting 2017 LAZ files from the pinned VPC inventory, verifies exact byte counts and SHA-256, validates LAS 1.4 point format 6 / CRS / point counts / bounds, and processes one million points per chunk. It reports class counts, return distributions, class Z ranges, ground/building Z histograms, point flags, intensity, and density. Raw LAZ files are deleted after each tile and never uploaded; only the compact JSON report is retained as a 30-day CI artifact.

The isolated research dependencies are `laspy[lazrs]==2.7.0`, `lazrs==0.8.2`, and `pyproj==3.8.0` (required by laspy to parse the compound horizontal/vertical CRS). Laspy supports LAS 1.4 and chunked reading; lazrs supplies LAZ compression/decompression. PDAL remains an option for more complex later processing, but is not needed for this initial point inventory. The experiment runs only on main when the commit title contains `[refresh-lidar-points]`.

The lazrs pin is 0.8.2 because laspy 2.7.0 constrains lazrs to `>=0.8.0,<0.9.0`. Pull-request CI installs these dependencies, runs `pip check`, and verifies imports before the source-processing workflow is enabled.

The dependency validation step runs in a fresh virtual environment so system-level Python package issues on the hosted runner cannot contaminate the project dependency check.


### Four-tile LAZ point inventory — measured result

The opt-in main-branch run decoded all four approved 2017 tiles in one-million-point chunks: 24,282,616 points from 113,815,815 bytes (108.543 MiB). Each download matched the VPC byte count; SHA-256 was recorded; decoded point counts matched the VPC; and all six LAS header bounds matched the VPC within 5 cm. The original LAS 1.4 point-format-6 CRS remained EPSG:6344 horizontal and EPSG:5703 vertical (NAVD88/GEOID12B). Raw LAZ files were held in a temporary directory and deleted after processing; no point records were committed.

Combined ASPRS class counts:
- Class 1 (unclassified): 15,356,933 (63.242%).
- Class 2 (ground): 7,513,101 (30.940%).
- Class 7 (low-point noise): 14,323 (0.059%).
- Class 9 (water): 522,116 (2.150%).
- Class 10 (rail): 9,455 (0.039%).
- Class 17 (bridge deck): 866,688 (3.569%).

No class 6 (building) points occur in any of the four tiles. Class 17 is bridge deck under the ASPRS LAS 1.4 classification table; it must not be mistaken for buildings. Class 1 is unclassified and may contain a mixture of above-ground objects and vegetation; it cannot be treated as building geometry without footprint-constrained filtering and QA. Ground class 2 is present in all four tiles. The tile-level counts, densities, checksums, and validation flags are preserved in `research/results/usgs-2017-lidar-point-inventory-summary.json`.

**Processing decision:** do not rely on LAS class 6 for building extraction in this AOI. Next test OSM/Overture footprint-constrained class 1 returns above the class 2 ground surface, excluding water, rail, bridge decks, low-point noise, and overlap duplicates. Compare derived roof elevations and shapes against explicitly tagged Overture/OSM heights and selected landmark checks. Do not call these derived heights authoritative until that validation passes.

The research inspector reports the actual installed package versions at runtime; the prior artifact's reader-version label was a hard-coded typo and did not reflect the pinned requirements. The pinned stack is laspy 2.7.0, lazrs 0.8.2, and pyproj 3.8.0. No browser-runtime dependencies were added.


### Raw OpenStreetMap versus Overture source reconciliation

The script at `scripts/research/compare_osm_overture_buildings.py` compares raw OSM building/building-part ways and relations with the OSM source record IDs attached to the pinned Overture Buildings and BuildingPart features. It uses the same provisional WGS84 AOI bbox and the pinned Overture release `2026-12-16.0`; raw OSM objects are queried through the Overpass API. The comparison records raw object counts, Overture-to-OSM ID coverage, and OSM source-version matches/mismatches.

Run only when explicitly refreshing this source comparison:

    python3 -m pip install --disable-pip-version-check -r requirements-research-overture.txt
    python3 scripts/research/compare_osm_overture_buildings.py --release 2026-12-16.0

The script writes `artifacts/osm-overture-building-comparison.json`. It is triggered by the main-branch commit-title token `[refresh-osm-compare]`; normal PR checks run its standard-library unit tests without querying Overpass.

**Interpretation limits:** the first comparison is object-ID coverage, not a polygon geometry/accuracy comparison. Overpass reflects current OSM state, while Overture is pinned to a historical release; version mismatches are expected and must be reported rather than treated automatically as errors. OSM nodes are excluded because this comparison is intended to assess footprint ways/relations. Both sources are ODbL; preserve attribution and assess share-alike obligations before publishing derivatives.


#### Measured OSM/Overture source-ID result

The first successful comparison used Overpass snapshot time `2026-12-28T03:22:52Z` and Overture release `2026-12-16.0` for the same bbox. Raw OSM returned 434 building ways/relations and 67 building-part ways/relations. Overture returned 437 parent buildings and 66 building parts.

All 433 Overture parent-building OSM source IDs were found in current OSM (100% of Overture OSM source IDs); this covers 433/434 raw OSM building objects (99.77%). All 66 Overture building-part source IDs were found in current OSM; this covers 66/67 raw OSM building-part objects (98.507%). One raw parent way (`way:1349287640`) and one raw part way (`way:481119267`) are not represented in Overture's OSM source records. No Overture OSM source IDs were missing from current OSM.

Three parent OSM source versions differ from the pinned Overture release: Gateway Arch relation 12813920 (Overture v11, current OSM v12), way 108706999 (v31 vs v33), and way 625474290 (v3 vs v4). All 66 building-part source versions match. The exact IDs and provenance are in `research/results/osm-overture-2026-12-16-source-id-comparison-summary.json`.

**Decision:** source-ID coverage is high enough to proceed to polygon geometry comparison, but it does not prove geometry agreement. Next measure polygon validity, intersection-over-union, area difference, and centroid offset for matched parent/part geometries, and inspect the two raw OSM objects absent from Overture source records. Preserve the ODbL provenance and pinned Overture release.


### OSM/Overture polygon geometry comparison

The research-only script `scripts/research/compare_overture_osm_geometry.py` compares Overture feature WKB against the current OSM geometry identified by each feature's OpenStreetMap source record. It uses Overpass `out meta geom`, reconstructs OSM way polygons and multipolygon relation outer/inner rings, repairs invalid polygonal geometry for measurement while preserving pre-repair validity flags, and projects both sources to EPSG:6344.

For each matched source pair it records intersection-over-union (IoU), signed and absolute area difference, centroid offset, Hausdorff distance, geometry type/validity, source version, and any geometry extraction failures. Summary distributions and per-feature diagnostics are written to `artifacts/osm-overture-geometry-comparison.json`. The comparison is opt-in through the main-branch token `[refresh-osm-geometry]`; PR CI installs the pinned research spatial dependencies in an isolated virtual environment and runs the geometry unit tests.

Pinned research spatial requirements now include `overturemaps==2.2.0`, `shapely==2.2.0`, and `pyproj==3.8.0`. None are browser-runtime dependencies.

**Interpretation:** IoU/area/centroid/Hausdorff metrics measure agreement between the two source representations, not absolute geodetic accuracy. OSM is current while Overture is pinned to release `2026-12-16.0`; version differences must be retained in the report. Geometry repair is disclosed and original validity is counted. No survey control is used.


#### Measured polygon geometry comparison result

The live comparison completed on 2026-12-28 using Overpass snapshot `2026-12-28T03:30:06Z`, Overture release `2026-12-16.0`, and EPSG:6344 for area/distance metrics. It compared 433 parent-building and 66 building-part source pairs. All 499 pairs had IoU >=0.98. Parent-building IoU ranged from 0.997443 to 1.0 (median 1.0); the maximum absolute area difference was 0.047%, maximum centroid offset 0.13 m, and maximum Hausdorff distance 1.38 m. All 66 building parts matched exactly at reported precision. No matched OSM or Overture geometries were missing or invalid before repair.

The largest parent difference is relation 2511955 (IoU 0.997443, area difference 0.047%, centroid offset 0.13 m, Hausdorff 1.38 m). The three parent source-version mismatches remain: Gateway Arch relation 12813920 (Overture v11/current OSM v12), way 108706999 (v31/v33), and way 625474290 (v3/v4). All three still have IoU >=0.999724. The raw OSM parent way 1349287640 and part way 481119267 are not represented in Overture source records and were not geometry-compared.

**Critical interpretation:** Overture's source records identify the same OSM objects being compared. These high scores demonstrate geometry preservation between the OSM source objects and Overture's stored representation; they are not an independent survey or horizontal-accuracy test. The next independent validation must use LiDAR/ground evidence. The compact summary and artifact provenance are committed in `research/results/osm-overture-2026-12-16-geometry-comparison-summary.json`.


### Footprint-constrained LiDAR roof candidate experiment

The script `scripts/research/derive_lidar_roof_candidates.py` is a research-only first attempt to use the 2017 point cloud despite the absence of LAS class 6 building points. It selects source-linked Overture footprints, replacing a parent building with its building parts when parts exist. It downloads the four validated LAZ tiles to a temporary directory and verifies their SHA-256 hashes against the committed inventory summary.

Ground is estimated from LAS class 2 points by averaging valid returns in a 2 m horizontal grid, then using inverse-distance weighting of the nearest four ground cells (15 m maximum) at each candidate point. Candidate roof returns are LAS class 1 **first returns** inside selected footprints; overlap, withheld, and synthetic points are excluded. The report records per-footprint candidate counts, ground-reference coverage, above-ground p50/p90/p95, explicit Overture height comparisons, and a separate Gateway Arch building-part sample. Raw LAZ and point records are deleted after processing; only compact/per-feature aggregate QA is uploaded.

The stack is isolated in `requirements-research-roof-extraction.txt` and pins the existing LAS/Overture spatial stacks plus NumPy 2.5.5 and SciPy 1.18.1. SciPy provides the bounded nearest-ground search; it is research-only and never enters the browser runtime. PR CI installs the stack in a clean virtual environment, runs `pip check`, and executes the extraction tests. The live experiment is opt-in through `[refresh-lidar-roofs]`.

**Interpretation limits:** class 1 is unclassified and can include vegetation; footprint containment alone does not prove a point is on a roof. The ground model is interpolated from the same acquisition, and Overture heights are mixed-source comparison references, not truth. Results are candidate measurements only, not production building heights or independent survey accuracy.


#### Measured first-run result and decision

The first live run completed on 2026-12-28 (GitHub Actions run `52218621333`). It analyzed 451 footprints (385 parents and 66 parts), skipped 31 parent footprints for insufficient LiDAR coverage, and produced 168 footprints eligible for comparison with explicit Overture heights. The candidate p95-minus-source-height median was +2.024 m; 106/168 were within 5 m and 137/168 within 10 m, but extremes ranged from -122.274 m to +101.81 m. The 2 m ground grid had 50.385% valid cells; 27.337% of candidate matches lacked ground support within 15 m. There were 42,289 duplicate point-to-footprint matches, indicating overlapping selected footprints.

For the Gateway Arch, 31/32 parts had at least 20 ground-referenced returns; 20/31 p95 values were within 5 m of Overture part heights. Four parts had p95 below 1 m and one had no candidate returns. Some upper parts measured near 191 m, consistent with the published 192 m overall dimension, but this does not establish a complete Arch reconstruction.

**Decision:** do not use these candidates as production heights. LAS class 1 remains unclassified, footprint membership is not proof of a roof return, Overture heights are mixed-source references, and the ground surface is interpolated from the same acquisition. Fix overlapping-footprint assignment, investigate the Arch and other extreme residuals, and obtain independent height checks before adopting the method. Compact aggregate results are in `research/results/usgs-2017-footprint-roof-candidate-summary.json`; the full per-feature audit is retained in the workflow artifact for 30 days.


#### Overlapping footprint assignment correction

The first live run recorded 42,289 duplicate point-to-footprint matches because some candidate returns fell inside multiple selected polygons. PR #44 corrects this by assigning each return once to the smallest containing footprint; equal-area ties use the stable analysis-footprint order. The production extraction path uses NumPy vectorized lexicographic sorting rather than Python object sorting, keeping the 1,000,000-point chunk workflow practical. Raw match counts, duplicate matches, and the number of multiply-matched points remain separate diagnostics. A new checksum-verified live run is required before comparing corrected candidate-height distributions; the first-run summary remains the historical baseline.


#### Extraction integration regression guard

The overlap-resolution helper is covered by list and NumPy-vectorized tests. A full synthetic-LAS integration test now also exercises `extract_footprint_returns` with a small ground grid and one building footprint, confirming that the overlap state and footprint-area lookup are initialized, candidate points are counted uniquely, and ground references are produced. This test runs in the isolated pinned spatial-dependency CI environment; the standard-library-only suite skips it when those dependencies are not installed. PR #46 passed all 11 roof-extraction tests. The corrected live run must still complete before its measurements are accepted.


## NOAA NGS control-mark inventory

`scripts/research/query_ngs_control.py` queries the NOAA National Geodetic Survey Data Explorer radial-search API for published survey-control marks within a configurable radius of the Gateway Arch area. The default center is the midpoint of the Overture Arch bounding box and is used only as a search center, not as the world origin. The tool preserves mark PID, position, datum, source, order, orthometric height, and vertical datum metadata. It writes a compact JSON report; the main-branch workflow runs it only when the commit message includes `[refresh-ngs-control]`.

Run locally with:

    python3 scripts/research/query_ngs_control.py --radius-meters 2500 --output artifacts/ngs-control-arch-area.json

The result is a candidate-control inventory only. Review original NGS datasheets and datum/epoch compatibility before using a mark. A radial result does not prove that the mark was recovered, visible, or used in the 2017 lidar survey, and it does not by itself establish horizontal accuracy. API documentation: https://geodesy.noaa.gov/web_services/data-explorer.shtml.


### NGS control inventory snapshot

The 2,500 m radial query returned 26 marks. Only two have ADJUSTED horizontal positions: JC1598 (ST LOUIS COURTHOUSE, 394.5 m from the search center) and JC1590 (ST LOUIS BOHEMIAN CHURCH, 2,228.3 m), both NAD 83(1997), position order 3. The nearest mark JC0188 (A 311) is HD_HELD1; JC0191 is SCALED. NGS describes ADJUSTED as least-squares adjusted, HD_HELD1 as differential handheld GPS (estimated ±3 m), HD_HELD2 as autonomous handheld GPS (estimated ±10 m), and SCALED as map-derived. The other 24 records are not accepted as precise horizontal controls. The two adjusted marks require original datasheet review and a documented NAD 83(1997)-to-NAD83(2011) transformation. See `research/results/ngs-control-arch-area-summary.json`.

The query tool now also retrieves full PID API records for the returned PIDs so datasheet-quality attributes can be triaged. This opt-in refresh is still candidate discovery; it does not itself validate the lidar or establish horizontal accuracy.


### NGS PID details and datasheet follow-up

The detailed PID API response confirms that the only two adjusted horizontal-position candidates are structure spires, not ground benchmarks: JC1598 (ST LOUIS COURTHOUSE) and JC1590 (ST LOUIS BOHEMIAN CHURCH). Both are marked GOOD, last recovered in 2016 and 2012, and use NAD 83(1997), position order 3. The PID response has no network horizontal accuracy or orthometric-height values for either. The closest HD_HELD1 ground mark, JC0188 (A 311), is a bench disk in structure footings, last recovered in 2026; it has NAVD 88 vertical order 1, class 1. The nearby SCALED JC0191 is marked MARK NOT FOUND. See `research/results/ngs-control-pid-details-summary.json`.

The NGS inventory refresh now fetches original datasheet pages for the two adjusted spires and the nearest HD_HELD1 benchmark. The raw pages are retained only in the workflow artifact for inspection; no mark is accepted for accuracy QA until the datasheet, datum transformation, and physical identification are reviewed.


### Original NGS datasheet findings

The three fetched datasheets clarify the local control candidates. JC0188 (A 311) is a bench mark disk set in the Gateway Arch pedestrian-subway headwall, about 75 ft north of the south Arch leg. It is 0.5 m above ground, with published NAVD 88 elevation 136.310 m, first-order Class I, adjusted by NGS in June 1991. Its horizontal coordinates are HD_HELD1 (estimated ±3 m) and its stability class is C, so it is a candidate for vertical validation but not precise horizontal control. JC1598 is the ball atop the St Louis Courthouse dome; JC1590 is the gold cross and ball atop the Bohemian Church spire. Both are NAD 83(1997), ADJUSTED, third-order horizontal coordinates from a February 2000 adjustment, with no orthometric heights or numerical network/local accuracy values in the datasheets. See `research/results/ngs-control-datasheet-summary.json`.

The NGS NCAT LLH API is now queried for these candidates to transform their coordinates to NAD83(2011), UTM zone 15, with any NGS error estimates retained. If the service rejects the specific NAD83(1997) realization or does not provide a defensible transformation, no approximate substitute is used. The next step is a footprint-free point-cloud inspection around the headwall and spires to identify the exact lidar features and compare the vertical benchmark. API documentation: https://www.ngs.noaa.gov/web_services/ncat/lat-long-height-service.shtml.


### NCAT transformation note

The first NCAT request transformed JC0188 from NAD83(1986) to NAD83(2011), with local transformation errors 0.0228 m latitude and 0.0191 m longitude. The mark itself remains only ±3 m horizontal accuracy. Direct `NAD83(1997)` input for JC1598/JC1590 returned N/A. NGS Technical Report NOS NGS 63 identifies Missouri's HARN realization as NAD83(1997:MO), and NCAT says to use NAD83(HARN) for state-specific HARN realizations. The query now maps Missouri NAD83(1997:MO) to NCAT's HARN label for a corrected run; the first N/A outputs are not used. Sources: https://www.ngs.noaa.gov/PUBS_LIB/NOAA_TR_NOS_NGS_63.pdf and https://geodesy.noaa.gov/NCAT/.


## Overlap-resolved LiDAR roof-candidate result

The corrected live run 52291011691 completed on four checksum-verified 2017 LAZ tiles (108.543 MiB). It analyzed 451 footprints, resolved 42,289 duplicate point-to-footprint matches, and retained 1,222,983 unique class-1 first-return candidates. 889,439 (72.727%) received an interpolated ground reference within 15 m. Of 167 footprints with at least 20 referenced candidates, 108 (64.67%) had p95 candidate height within 5 m of an explicit Overture height and 137 (82.04%) within 10 m; median difference +1.906 m, with very large outliers. For the Gateway Arch, 31/32 parts had support; 21/31 were within 5 m, four parts had near-ground candidates despite tall source heights, and one had no support. This is not a roof classifier or authoritative height source. LAS class 1 is unclassified, Overture heights are mixed-source, and the ground surface is derived from the same acquisition. See `research/results/usgs-2017-footprint-roof-candidate-overlap-resolved-summary.json`.

## NGS NCAT transformations

The corrected NCAT run transformed JC0188 from NAD83(1986) and JC1598/JC1590 from Missouri NAD83(1997:MO) HARN to NAD83(2011)/UTM15N (EPSG:6344). Transformation local errors are JC0188 2.28 cm latitude / 1.91 cm longitude, JC1598 0.09 cm / 0.33 cm, and JC1590 0.11 cm / 0.36 cm. These are datum-transformation errors only. JC0188's source position remains ±3 m; the spire marks are third-order with no numeric class/accuracy in the datasheets. See `research/results/ngs-control-ncat-summary.json`.


## Targeted NGS control LiDAR inspection

Run `python3 scripts/research/inspect_ngs_control_lidar.py --output artifacts/ngs-control-lidar-inspection.json` in an environment with the pinned `requirements-research-lidar.txt` dependencies. It selects only validated 2017 LAZ tiles intersecting a 20 m radius around transformed NGS marks, verifies checksums/headers/CRS, and reports return classes, z ranges, nearest/highest points, and (for JC0188) residual counts against the NAVD 88 height 136.310 m. The tool does not write raw point records.

The existing four-tile Arch/downtown inventory covers JC0188 and JC1598. JC1590 lies about 53 m west of the nearest tile boundary and is reported as uncovered; do not infer anything from missing points. Acquiring the adjacent USGS tile is a separate task if the church spire is later needed.


## Targeted NGS control LiDAR inspection result

The opt-in main-branch inspection completed successfully on 2026-12-28 (workflow run `52300801306`, commit `33bff96f767b230d7c88d82a6c2f09e3d44afb99`). It downloaded two approved 2017 LAZ tiles after verifying their byte counts and SHA-256 hashes, then validated LAS 1.4 point format 6, point counts, projected bounds, and EPSG:6344/EPSG:5703 CRS before reading in one-million-point chunks. The source files were temporary and were not committed. The 30-day workflow artifact SHA-256 is `3a009265e25f1beb7e19b96a09a2fc76d9749b4928b4c9f3d9561eeddd510cf9`; the compact committed result is `research/results/ngs-control-lidar-inspection-summary.json`.

**JC0188 / A 311, Gateway Arch pedestrian-subway headwall:** the NGS datasheet gives a NAVD 88 disk elevation of 136.310 m and says the disk is approximately 0.5 m above ground. Within 3 m of its transformed horizontal coordinate, the point cloud contains two class-2 ground returns at 135.832 m and 135.885 m (median 135.858 m), 0.452 m below the disk elevation. That is consistent with the documented monument-to-ground offset (about 0.048 m from the nominal 0.5 m), but it does not identify a return on the disk itself. The horizontal coordinate is only HD_HELD1 (estimated ±3 m); NCAT's centimetre-scale transformation error does not improve that source uncertainty. No class-2 returns occur within 1 m or 2 m of the transformed coordinate. Treat this as a plausible local-ground consistency check, not a direct vertical accuracy test.

**JC1598 / ST LOUIS COURTHOUSE:** the transformed position lies on the Old Courthouse dome/spire feature in the point cloud. A class-1 first return is 0.246 m from the transformed coordinate at 201.382 m elevation. The point-cloud pattern is consistent with the physical description (the ball atop the dome), but the exact monument return is not proven and the NGS datasheet provides no orthometric height. It is not a vertical checkpoint.

**JC1590 / ST LOUIS BOHEMIAN CHURCH:** no selected tile intersects the 20 m search radius. The mark remains unevaluated; no absence-of-returns conclusion is permitted. An adjacent USGS tile would be required.

**Decision:** the targeted identification experiment is complete, but no candidate is accepted as an independent horizontal accuracy control or direct vertical benchmark residual. Preserve the existing horizontal/geometric accuracy gate and keep all LiDAR-derived building heights research-only. The machine-readable summary records the selected tile checksums, point-class counts, radius statistics, interpretations, and limitations.


## Independent imagery source and QA findings

The MSDIS Missouri Statewide Aerial Imagery Collection provides six-inch (0.15 m pixel size/GSD) leaf-off imagery. The collection is listed as CC BY 4.0 by the AWS Registry of Open Data; preserve attribution to MSDIS if imagery or imagery-derived QA outputs are redistributed. Source: https://registry.opendata.aws/mo-gis-imagery/ . Dynamic ImageServer: https://stateimagery.msdis.missouri.edu/arcgis/rest/services/Missouri_6inch_Statewide_2023_2024_Dynamic/ImageServer . The cached service is optimized for browsing and its highest advertised level is approximately 0.298 m/pixel; use the dynamic service for a controlled full-resolution AOI export.

**Arch/downtown acquisition date is confirmed as 2024-02-23.** The metadata archive's WGS84 seamline shapefile contains 4,192 polygons and its DBF has 4,192 matching records. Spatial intersection against the project AOI found two polygons, with source timestamps 02/23/2024 13:27 and 13:28. The approximate Arch locator falls inside polygon record 2136 at 13:28. The timestamp timezone is not specified; do not label it UTC or local time. This AOI-specific seamline evidence overrides the broad service-level description that says northern Missouri was acquired in 2023.

The 2024 Missouri NSSDA accuracy workbook (workbook date 2025-04-04) contains 60 checkpoint residuals. Independent recomputation gives RMSE components 0.1393 m and 0.2786 m, radial RMSE 0.3114 m, and NSSDA 95% horizontal accuracy 0.5390 m. The workbook's coordinate columns appear reversed: values under the E heading are northing-scale and values under N are easting-scale. Radial metrics are invariant to that swap; axis-specific RMSE labels require source clarification. The only checkpoint note labelled 'St Louis' is CKP51, with radial residual 0.066 m, but it is not explicitly identified as St. Louis City and is approximately 25.87 km from the Arch under the plausible UTM axis swap. It is not a downtown-local control point. Therefore 0.539 m is statewide accuracy context, not a local Arch accuracy guarantee.

**Permitted QA use:** use the imagery as an independent visual cross-check for gross footprint offsets, omissions, duplicate polygons, and major shape mismatches. Compare visible ground-level/low-relief building edges where possible; roof edges can be displaced by building height and camera geometry. Do not infer 3D heights from 2D imagery. The 0.15 m value is GSD, not accuracy.

The imagery ImageServer uses EPSG:26915, while the project uses EPSG:6344. These CRSs are not interchangeable. A local pyproj 3.7.2 probe reports TransformerGroup.best_available == false because us_noaa_nadcon5_nad83_1986_nad83_harn_conus.tif is missing; the remaining available operation is 1 m accuracy and a ballpark fallback is also offered. Neither is accepted. Use NOAA NGS NCAT (NADCON 5.0 with local error estimates) or install and verify the authoritative grid before exporting/comparing imagery. NCAT documentation: https://geodesy.noaa.gov/web_services/ncat/ .

A separate City of St. Louis STL_ORTHO2024 MapServer has blank accessInformation and licenseInfo metadata and remains excluded until terms are clarified. Machine-readable findings: research/results/missouri-2023-2024-imagery-qa-source.json.

**Next experiment:** perform the EPSG:6344-to-EPSG:26915 transformation through official NGS NCAT or a verified NADCON5 grid, record its local error, then export a small controlled AOI from the MSDIS dynamic ImageServer. Compare a stratified sample of ground-level footprint edges and report descriptive offsets only; do not claim downtown-local RMSE without surveyed control.


## MSDIS county-level orthophoto metadata inspection

The 2023/2024 statewide metadata archive is listed at https://msdis-archive.missouri.edu/archive/Missouri_Imagery/Statewide2024/2024_MO_Orthoimagery_Metadata.zip (130,758,820 bytes). It contains 16 members, including statewide FGDC XML metadata, the 2024 Missouri NSSDA accuracy workbook, the WGS84 seamline shapefile/DBF, and the EPSG:6344 tile-index shapefile/DBF. The same directory lists a 2.66 GB StLouisCity imagery ZIP, which must not be downloaded for a metadata-only question.

Use scripts/research/inspect_msdis_ortho_metadata.py to download the metadata ZIP to a temporary directory, verify the expected byte count, calculate SHA-256, inventory archive members, parse FGDC XML and the accuracy-assessment XLSX, inspect tile-index/seamline DBF and projection files, recompute statewide NSSDA horizontal accuracy, and spatially match seamline polygons against the Arch/downtown AOI. The WGS84 seamline shapefile is streamed from the ZIP; no imagery pixels or county imagery archive are downloaded. The raw ZIP is deleted after inspection.

The live refresh runs only on main when the merge commit title contains [refresh-msdis-imagery]. Routine CI runs synthetic ZIP/XML/XLSX/DBF/shapefile regression tests. The 2024-02-23 Arch/downtown seamline date and statewide accuracy summary are recorded in research/results/missouri-2023-2024-imagery-qa-source.json. The raw metadata archive is not committed; the workflow artifact is temporary and checksum-recorded.


## Controlled MSDIS Arch image export

After the AOI-specific acquisition date and statewide accuracy evidence were established, the export tool was parameterized for two reproducible 512 m × 512 m samples: one centered on NGS mark JC0188 (the Arch pedestrian-subway headwall) and one on NGS mark JC1598 (the Old Courthouse dome). Both marks are locators only, not the game's approved world origin; JC1598 is third-order horizontal and is not a local imagery accuracy control.

The script scripts/research/export_msdis_qa_sample.py accepts a sample center and size, transforms the four EPSG:6344 sample corners to NAD83(2011) geographic coordinates using a verified inverse UTM operation, then calls NOAA NGS NCAT with NAD83(2011) input and NAD83(1986)/UTM zone 15 output. It records the returned local transformation error estimates and builds an EPSG:26915 bounding box. It queries the ImageServer identify endpoint at the sample center and four corners to verify 15 cm primary source-tile coverage and record the service's default mosaic method. It then requests an RGB JPEG from the MSDIS dynamic ImageServer and writes an explicit .jgw world file plus EPSG:26915 .prj sidecar from the returned extent/dimensions. The source is four-band RGBN; JPEG is intentionally RGB-only so the NIR band is not misinterpreted as alpha. The report preserves pixel size, spatial reference, source-tile IDs, image byte count, and SHA-256.

The opt-in main-branch [refresh-msdis-imagery] workflow installs the isolated pyproj==3.8.0 research dependency, verifies the EPSG:6344-to-EPSG:6318 inverse UTM operation, performs the NCAT transformations, and exports both samples. The JPEG, world file, projection file, and report are CI artifacts only; none is committed to source history. The workflow caps the downloaded image at 100 MB. The sample is a visual QA reference, not a local survey control or source of 3D heights.


### First live sample result (2026-12-28)

The opt-in main-branch run succeeded. The 512 m square produced a 3,414 × 3,414 RGB JPEG with actual pixel size 0.149973 m and EPSG:26915 georeferencing. The world file and projection sidecar were independently checked; pyproj reads the sidecar as EPSG:26915. The five identify checks (SW, SE, NE, NW, center) found 15 cm Category 1 primary imagery coverage. The southwest/southeast points use tile 7440_42773 (OBJECTID 52748); northeast/northwest/center use tile 7440_42788 (OBJECTID 52749). The service default mosaic method is Northwest with First operator, so the export intentionally uses that default across the tile boundary.

The source is RGBN; the visual JPEG contains RGB only. The first TIFF export was rejected for visual use because the TIFF writer tagged the NIR fourth band as alpha. The corrected JPEG is 3,064,511 bytes (SHA-256 e8e24d7d7b5f33167f90d7f923656e0a0c458a7dcc7545ba97da8f46c52a11d9). The maximum NCAT local horizontal error estimate across the four corners and center was 0.03031 m; this is transformation error only, not imagery positional accuracy. The image was visually inspected and clearly shows the Arch and riverfront without an obvious missing-data border or tile seam at thumbnail scale. Artifact provenance is recorded in research/results/missouri-2023-2024-imagery-qa-source.json; the image and sidecars remain temporary CI artifacts, not repository assets.


### Old Courthouse downtown sample result (2026-12-28)

The same live workflow now exports a second 512 m × 512 m sample centered on NGS mark JC1598 (the Old Courthouse dome; third-order horizontal locator only). It produced a 3,414 × 3,414 RGB JPEG with actual pixel size 0.149973 m and EPSG:26915 world/projection sidecars, independently verified by pyproj. The five identify checks found 15 cm Category 1 primary imagery coverage: SW/SE use tile 7440_42773 (OBJECTID 52748), and NE/NW/center use 7440_42788 (OBJECTID 52749). Maximum NCAT local horizontal error estimate was 0.03064 m. The 3,393,193-byte JPEG has SHA-256 6fa5246a2e5fb608439cf2f8d00bffbd773e0ae0f42511cc0809f15ec05c2f19. Visual inspection confirms dense downtown rooftops, streets, and parking structures, with no obvious missing-data border or tile seam at thumbnail scale. This is a visual QA reference only; JC1598 is not a local imagery accuracy control. Provenance is recorded in research/results/missouri-2023-2024-imagery-qa-source.json; the image and sidecars remain temporary CI artifacts.


## Qualitative orthophoto/footprint overlay QA

The script scripts/research/inspect_msdis_footprint_alignment.py uses the two temporary MSDIS samples (Arch and Old Courthouse) to compare the visible orthophoto with current OSM building footprints and the pinned Overture Buildings release 2026-12-16.0. It reads the per-feature GeoJSON/WKB geometry serialized in artifacts/overture-buildings-aoi.json by the same workflow, verifies the Overture release/schema/AOI, and fetches current OSM building geometry from Overpass. It verifies each JPEG checksum, pixel size, world-file values, and computed image extent against the export report, then projects OSM/Overture geometries to EPSG:26915 and clips them to each sample extent. The output draws current OSM outlines in cyan and Overture outlines in magenta over the RGB imagery. It records OSM timestamp, Overture release/schema, coordinate operation, feature counts, unrepresented OSM source IDs, and overlay checksums.

The WGS84-to-EPSG:26915 coordinate operation reports 4 m accuracy. This is a provider operation estimate, not the positional accuracy of OSM features. The statewide imagery report has no downtown-local checkpoint, and roof edges may be displaced from ground footprints. OSM and Overture share source objects for most features. Therefore the overlay is a qualitative aid for omissions and gross shape mismatches only; it is not a numeric horizontal accuracy assessment and cannot validate building heights.

The research-only dependency file requirements-research-imagery.txt reuses the pinned Overture/shapely/pyproj stack and adds Pillow 13.0.0 (MIT-CMU). The opt-in [refresh-msdis-imagery] workflow creates both sample images and both overlays as temporary CI artifacts. No imagery, overlays, raw geometry, or intermediate source data is committed.


## Live footprint overlay result and source-provenance follow-up

The corrected live run on 2026-12-28 (workflow 52316904655, artifact 18057804679) successfully produced both 3,414 × 3,414 RGB overlays. The Arch sample contains 11 OSM and 11 Overture building geometries; the Old Courthouse sample contains 76 OSM and 75 Overture geometries. Visual review found close general outline agreement and no obvious gross shape/orientation mismatch at overview scale. This is qualitative review only; the 4 m WGS84-to-EPSG:26915 operation estimate, lack of downtown-local image checkpoints, unknown OSM positional accuracy, and roof-edge displacement prohibit positional accuracy claims.

The overlay script now also audits Overture parent and building-part source records against the same current OSM query. It reports the unmatched OSM parent/part objects, their tags/version/timestamp and descriptive geometry bounds, Overture features without OSM sources, and the current OSM tags/versions for all Gateway Arch parts. This reuses the already refreshed pinned Overture artifact and does not issue another Overture query. The intent is to determine whether source gaps reflect post-release OSM edits, classification differences, or actual missing Overture coverage before any geometry is promoted.


### Live source-gap audit result

The 2026-12-28 live report (workflow 52319037105, artifact 18060475951) found two raw OSM objects absent from the pinned Overture source records. Parent way 1349287640 is a valid two-level residential polygon last edited 2025-01-18; building-part way 481119267 is the Hilton St. Louis at the Ballpark West Tower, tagged height 69 m/22 levels and last edited 2024-11-02. Both predate Overture release 2026-12-16.0 and both projected bounding boxes intersect the Old Courthouse sample, not the Arch sample. The four Overture features without OSM sources are outside both samples. This is a source-record coverage gap, not yet proof that no differently sourced Overture geometry represents the same physical objects.

All 32 Gateway Arch building-part source versions match current OSM versions and timestamps. Four low-return part anomalies have current OSM tags with non-zero min_height and/or roof:height values. This reinforces the decision to keep the Arch out of generic footprint-based roof-height derivation. The next geometry audit reports nearest Overture candidates for each unmatched OSM object using overlap, separation, centroid and Hausdorff metrics; these metrics are descriptive source-geometry diagnostics, not positional accuracy.


### Nearest-geometry findings and cross-collection check

The live same-collection comparison (run 52320821687, artifact 18059398850) found that OSM parent way 1349287640 partially overlaps an Overture parent feature (IoU 0.614812; 1,236.880 m² overlap; Overture height 87 m), but the source tags conflict with the OSM two-level residential classification. The unmatched Hilton West Tower building part way 481119267 has no intersecting Overture building_part candidate; its nearest part is 51.225 m away. A cross-collection comparison is required before deciding whether the Hilton part is represented by an Overture parent building. Candidate-source OSM tags and versions are now included in that follow-up. Treat these metrics as geometry-source diagnostics only, not positional accuracy.


### Cross-collection source representation result

The cross-collection refresh (run 52321799941, artifact 18059059362) confirms the unmatched two-level residential OSM parent way 1349287640 contains a smaller 87 m/28-level Overture residential tower polygon (IoU 0.614812; Overture geometry is about 61.5% of the OSM polygon). These are not exact duplicates and may be vertically overlapping building components; do not merge them automatically.

The Hilton West Tower OSM building part way 481119267 (69 m/22 levels) is absent from Overture BuildingPart. The nearest Overture part is the distinct East Tower, 51.225 m away. The Overture parent hotel geometry overlaps 704.273 m² (about 78% of the West Tower's 903.264 m² plan area) but is 7.46 times larger and has an 8.2349 m parent height; it cannot represent the tower's height. Keep OSM as primary building/part coverage and Overture as secondary, with feature-level provenance and explicit parent/part semantics. Never deduplicate solely by overlapping plan polygons or transfer parent heights to child towers.


### Focused OSM relation topology query

The overlay research now also queries explicit parent relations for the six OSM ways involved in the nested residential/tower and Hilton East/West Tower comparisons. It records relation tags, versions/timestamps, and member roles. Geometric containment is not treated as an OSM parent/child relation. If Overpass is unavailable, the report records the error without suppressing the otherwise valid footprint overlay. The next live refresh populates these relation findings.


The first live parent-relation request returned HTTP 504 from all Overpass endpoints. The follow-up reduces the query to relation metadata/member references only (no geometry) and reuses way tags/versions from the existing AOI response. Failure remains explicitly reported without blocking the orthophoto QA.


### NGS controls, union coverage, imagery overlays, and Gateway Arch reference (2026-12-28)

- `results/osm-overture-unmatched-source-audit-2026-12-28.json`: union coverage for the two unmatched OSM objects. The Hilton West Tower part has no matching Overture BuildingPart, but its plan area is almost fully covered by parent-building polygons; parent height must not be transferred.
- `results/ngs-control-5km-summary.json`: 61 valid NGS marks and selected modern NAD83(2011) high-accuracy candidates. Network accuracy is not the same as orthophoto point-identification accuracy.
- `results/msdis-footprint-overlay-qa-2026-12-28.json`: 2024 MSDIS Arch/courthouse overlay counts and hashes. The overlays are qualitative; a 4 m coordinate-operation estimate and lack of local control prevent positional accuracy claims. The focused Overpass relation query failed with HTTP 504.
- `results/gateway-arch-design-reference-summary.json`: NPS/Osserman mathematical design baseline for a dedicated research-only Arch model.


The first four-control imagery refresh did not produce images because the workflow skipped creation of its isolated projection environment for the new [refresh-ngs-control-imagery] token. The workflow now installs the same pinned projection dependency for both MSDIS and NGS-control imagery refreshes. The rerun will export 256 m samples around the four selected NGS marks.


For the Hilton West Tower, the named hotel parent polygon alone covers 77.97% of the part's plan; the 99.998% union adds a separate parking parent polygon. The union therefore establishes planimetric coverage, not a correct tower part or height. The hotel parent's 8.2349 m height cannot replace the West Tower's 69 m building_part semantics.


The 2026-12-28 NGS imagery refresh exported the three Missouri candidates AA8572, AA8573, and AA8574 successfully at approximately 0.15 m/pixel. The Illinois candidate DF7917 was not exported: the Missouri ImageServer returned no high-resolution primary imagery catalog item at any of its four corners or center. This is a geographic source-coverage limitation, not an exporter defect. DF7917 remains an NGS research candidate only; do not treat it as an imagery checkpoint or repeatedly retry it against the Missouri-only service. The three Missouri images are temporary CI artifacts and still require visual inspection before any monument is accepted.


## Research-only Gateway Arch parametric mesh

The module `scripts/research/generate_gateway_arch_mesh.py` generates a deterministic, engine-neutral triangular mesh from the pinned NPS/Osserman mathematical design reference. It uses only the Python standard library and emits JSON in metres with X east, Y up, and Z north. The curve is swept with an equilateral triangular cross-section; cross-sectional area follows the published linear apex-to-base taper, and one section vertex points toward the arch opening.

Generate the default 142-segment research mesh from the repository root:

    python3 scripts/research/generate_gateway_arch_mesh.py --output artifacts/gateway-arch-parametric-mesh.json

Run its regression suite:

    python3 -m unittest tests.research.test_gateway_arch_mesh -v

The output is deliberately not a runtime asset. It is a continuous exterior design approximation, not an as-built survey reconstruction: the actual Arch is a segmented double-wall structure, and the published 630 ft nominal overall dimensions are not forced onto this centroid-curve sweep. Ground anchoring, exact cross-section orientation, skin thickness, and construction details still need authoritative engineering/survey validation. Do not use this model to claim positional accuracy or to replace independently validated landmark geometry.

## Spatial tile package benchmark harness

`scripts/research/benchmark_tile_packages.py` validates and measures pre-baked candidate packages without choosing a runtime format. Each candidate directory contains a `benchmark-manifest.json` with the same immutable `source_snapshot_sha256`, complete `expected_feature_ids`, tile IDs/bounds/relative payload paths/feature ownership, and identical named camera-window AABB scenarios.

Run one candidate:

    python3 scripts/research/benchmark_tile_packages.py --manifest path/to/benchmark-manifest.json --output artifacts/tile-package-report.json

Compare two reports:

    python3 scripts/research/benchmark_tile_packages.py --compare artifacts/ogc-report.json artifacts/custom-report.json

The harness records tile count, raw and deterministic gzip payload sizes, largest tile, and estimated request counts/bytes for each scenario. It rejects missing/extra/duplicate feature ownership, unsafe/missing payload paths, invalid bounds, mismatched source snapshots, and mismatched scenario sets.

**Scope limits:** this is package inventory and an axis-aligned request estimate only. It does not create GLB files, validate glTF or 3D Tiles conformance, measure browser frusta, network latency, parsing, GPU memory, frame times, or runtime streaming. These remain separate acceptance gates; no format or tile dimension is selected by this harness.


## Pinned Overture geometry snapshot (research only)

The Overture inspector retains full parent-building geometries in its feature audit. Convert that pinned report into deterministic GeoJSON and a provenance sidecar:

    python3 scripts/research/export_overture_geojson.py --input artifacts/overture-buildings-aoi.json --output artifacts/overture-arch-downtown-buildings.geojson --manifest artifacts/overture-arch-downtown-buildings.manifest.json

The exporter sorts by stable Overture ID, preserves source records and available attributes, accepts only valid Polygon/MultiPolygon geometries, and refuses to omit or repair invalid geometry. The sidecar records release/schema, ODbL attribution, CRS84 axis order, AOI, feature-ID fingerprint, and exact GeoJSON SHA-256. AOI selection is bbox intersection, not clipping. This is benchmark input only, not accuracy-approved runtime geometry; Overture's mixed provenance and OSM overlap are not independent validation.


## Player-visible geographic fidelity policy

See [VISUAL_ACCURACY_BUDGET.md](VISUAL_ACCURACY_BUDGET.md) for the revised priority: faithful street routes/intersections/connectivity and general building footprints/distribution throughout the city; tolerance for small dimensional differences such as about one foot of street length or one metre of high-rise height; broad terrain/grade fidelity; and LOD that simplifies rendering detail without changing geographic identity.


## Residential building-footprint source expansion

The current source investigation is documented in [RESIDENTIAL_FOOTPRINT_SOURCE_EXPANSION.md](RESIDENTIAL_FOOTPRINT_SOURCE_EXPANSION.md). It compares real-world game-world sourcing methods and evaluates FEMA/ORNL USA Structures, Overture lineage, Missouri 2023/2024 six-inch aerial imagery, USGS 3DEP LiDAR, NAIP, City Assessor/CityWorks restrictions, and real-estate vendor licensing. It records the address-area audit and the completed citywide ORNL Manual residential candidate package.

The research-only candidate workflow is .github/workflows/fema-usa-structures-citywide-audit.yml. It reuses the latest successful Microsoft/OSM source artifact, extracts the FEMA/ORNL Missouri snapshot, and creates a separate provenance-preserving candidate package. It does not modify runtime geometry or deployed data. The 5,043 candidate polygons require municipal-boundary and imagery QA before any production use.

## Building recovery and estimation

See [BUILDING_RECOVERY_PIPELINE.md](BUILDING_RECOVERY_PIPELINE.md) for the current multi-source strategy: Missouri six-inch aerial imagery, USGS 2017 LiDAR, FEMA/ORNL Manual residential candidates, USACE NSI 2026, Open City Model, street-level imagery providers, model experiments, licensing boundaries, and the staged acceptance process. It explicitly separates source observations from model-derived candidates and prevents unverified geometry from entering runtime.

The FEMA/ORNL workflow now performs exact polygon conflation against Microsoft and OSM after the initial centroid-based filter. It can optionally persist a separate 974-feature research-only citywide gap-candidate layer to research/results/; this is never a runtime layer.
