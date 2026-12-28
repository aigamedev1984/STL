# Geographic Data and Asset Register

**Status:** source priorities approved; no raw source datasets, third-party visual assets, or production city tiles are committed. The Overture preview layer is generated during the Pages build from the pinned release; raw downloads and intermediate source files remain temporary CI artifacts.

## Source priorities to evaluate
| Source | Intended use | Required checks |
|---|---|---|
| OpenStreetMap | Roads, building footprints, water, land use, and other suitable vectors | Coverage, tag completeness, extraction date, ODbL attribution/share-alike implications |
| Overture Maps | Secondary building/transport/place geometry and reconciliation | Release version, schema, coverage, license/terms, stable identifiers |
| USGS 3DEP / MSDIS | Preferred candidate for terrain, elevation, lidar point clouds, and derived surfaces | 2017 St. Louis QL2: 0.71 m nominal pulse spacing, 1 m bare-earth DEM, classified LAS 1.4. USGS identifies 3DEP products as public domain/free without use restrictions. WESM reports EPSG:6344 horizontal, EPSG:5703 vertical, GEOID12B, QL2, and 1 m DEM GSD for work unit MO_StLouis_2017. Its VPC is a STAC tile catalog with per-tile polygons, point counts, compound CRS WKT, and LAZ links. Four AOI tiles identified (24.28M points, 108.54 MiB raw, all HTTP 200); Arch is in tile 7448_4278. All four original LAS 1.4 headers verified: EPSG:6344 + EPSG:5703/GEOID12B, point counts/file sizes/bounds match VPC; 24.28M points, 108.54 MiB total. Accuracy Report PDF, QC/calibration XLSX, and NVA/VVA checkpoint SHP/DBF/PRJ files are available in the same USGS metadata prefix. Official 2017 project-wide DEM results: overall RMSEz 0.040 m; NVA RMSEz 0.037 m / 95% confidence 0.072 m; VVA RMSEz 0.044 m / 95th percentile 0.080 m. All stated vertical limits are met; horizontal accuracy is only visually checked, not numerically reported. Independent 35-point NVA DEM sampling: RMSE 0.04349 m, mean bias -0.01887 m, p95 absolute residual 0.08446 m; no missing samples. Structured metrics and source hashes: research/results/usgs-2017-accuracy-report-summary.json. USGS 3DEP products are cleared under the program's free/public-domain/no-use-restrictions policy; auxiliary county grid and placeholder-licensed boundary data are excluded. See research/results/usgs-2017-source-terms-summary.json. Do not use raw point clouds as browser payload. 2012 legacy work unit reports vertical Unknown/GEOID09, conflicting with OpenTopography Geoid03; do not use until reconciled |
| City of St. Louis open datasets | Parcel/block context, land use, zoning, permit context, and possible QA | Current parcels and blocks listed as updated 2026-08-27. Public-dataset terms disclaim completeness/accuracy; check each distribution's terms |
| City Assessor public map service | Potential building footprint/height QA only, pending terms | Buildings layer 7 has polygon footprints and BLDGHEIGHT/EAVEHEIGHT/ROOFFORM/BASEELEV/ROOFDIR fields, but HasZ=false and public schema does not state units, method, or accuracy. Mapping Division terms prohibit redistribution without written permission; not approved for public runtime/derived tiles absent permission |
| St. Louis County open data | Supplemental county coverage and later expansion | County Geospatial Data Center provides an all-data catalog and REST services; inspect each dataset's schema, accuracy, license, and geographic scope |

Municipal tree inventories must not be described as a complete canopy surface. Keep observed tree points/inventories distinct from canopy products and estimated procedural vegetation.

## Data provenance required for every source
Record source title/owner, canonical URL, dataset/release identifier, retrieval date, source date, checksum, source CRS and vertical reference, processing steps, license/terms URL, attribution text, and intended use. Keep this metadata with baked outputs. For conflated sources, preserve feature-level source records and exact release/schema.

## Height provenance
Every building height should be traceable to one of:
1. lidar-derived measurement,
2. authoritative explicit height,
3. authoritative local height only where measurement method, units, license, and accuracy are verified,
4. floor-count-derived estimate,
5. building-type/neighborhood estimate.

Store method, source, confidence, units, and whether the value is measured or estimated. Do not silently substitute an estimate for a missing measurement. Overture heights are expressed in metres where present, but source quality varies by feature.

## Visual/3D assets
- Prefer original procedural or hand-authored assets where licensing is uncertain.
- For downloaded assets, record creator, source URL, license, modifications, and attribution requirements.
- Keep asset files separate from source datasets and generated bake outputs.
- Validate scale, orientation, materials, texture dimensions, polygon/triangle count, and file size before use.
- Do not use trademarked logos or branded signage without explicit rights.

## Licensing safeguards
- Review each dataset's actual license/terms before download, modification, redistribution, or public deployment.
- OSM-derived and Overture Buildings data require ODbL review, attribution, and consideration of derivative database/share-alike obligations. Do not assume that mixing OSM with other sources removes those obligations.
- City Assessor Mapping Division terms state that information may not be sold or redistributed without written permission. Do not ship that layer or derived tiles unless written permission or an applicable redistribution license is obtained.
- Keep data with incompatible licenses separated where required.
- Maintain in-game credits and a public data/asset credits page before public release.

## Current asset inventory
- USGS 2017 QL2 lidar source tiles identified for the Stage 1 AOI; research-only until the isolated processing and QA experiment is complete. Raw LAZ files are downloaded only to temporary CI storage and are never committed or uploaded.
- MSDIS Missouri Statewide Aerial Imagery (CC BY 4.0; attribute Missouri Spatial Data Information Service): Arch/downtown AOI acquired 2024-02-23, six-inch/0.15 m GSD. Statewide 2024 NSSDA report: 60 checkpoints, 0.539 m 95% horizontal accuracy; no downtown-local checkpoint. A 512 m Arch sample was exported as RGB JPEG with EPSG:26915 world/projection sidecars and visually inspected; high-resolution source tiles 7440_42773 and 7440_42788 were confirmed. A second 512 m Old Courthouse sample around JC1598 has been exported and visually inspected for dense downtown building QA; its primary imagery coverage and georeferencing were verified. The images and sidecars are temporary CI artifacts only, not runtime assets or source-history files. The live research-only OSM/Overture overlay completed for both samples (11/11 Arch footprints, 76/75 Courthouse footprints) and found no obvious gross mismatch at overview scale; it is not a positional-accuracy product. The cross-collection source audit found a nested OSM two-level residential polygon containing an Overture 87 m tower geometry (not an exact duplicate), and an OSM Hilton West Tower part absent from Overture BuildingPart; the Overture hotel parent footprint is not a valid substitute for the tower's 69 m height. OSM is primary for building/part coverage; Overture is secondary. See research/results/missouri-2023-2024-imagery-qa-source.json.
- Overture Buildings/BuildingPart AOI inventory queried at release 2026-12-16.0 (ODbL-1.0); Gateway Arch feature/part relationship reviewed, invalid height outliers rejected or quarantined; no raw geometry or runtime tile outputs committed. All 32 Arch part source versions match current OSM, but four produce near-ground LiDAR candidates despite tall vertical-segment tags. Exclude the Arch and its 32 parts from generic building-roof height derivation; create a separately validated hero-landmark geometry path.
- No City Assessor-derived data approved for public deployment; written permission is required before redistribution.
- No third-party 3D models or textures.
- No generated city tiles.
- USGS LAS header/accuracy/terms checks and Overture AOI collection/schema/license/coverage checks are recorded in RESEARCH_AUDIT.md; per-feature outlier QA is recorded; raw OSM source-ID coverage is 99.77% for parent buildings and 98.507% for parts. Polygon geometry comparison against source-linked OSM objects found IoU >=0.98 for all 499 matched parent/part pairs; this is not independent positional QA. Independent LiDAR/ground validation remains.


## Active downtown browser preview
- **Source:** Overture Maps Foundation Buildings, release 2026-12-16.0, schema v2.1.0; source license ODbL-1.0.
- **Coverage:** 437 parent-building features intersecting the pinned Arch/downtown WGS84 bounding box. This is bbox selection, not exact polygon clipping.
- **Preview output:** generated during GitHub Pages CI, transformed to EPSG:6344 local metres, and published with Overture Maps Foundation / OpenStreetMap attribution. The raw report and source GeoJSON remain temporary CI intermediates.
- **Heights:** 138 explicit 1–150 m source tags are extruded as unvalidated display values; 297 unknown-height buildings remain footprint-only; 2 anomalous values are quarantined.
- **Temporary frame:** Library of Congress HAER MO-40 site-level locator. This is not the approved Gateway Arch leg-midpoint origin and does not establish as-built model alignment.
- **Limitations:** mixed OSM/Microsoft ML provenance; no independent horizontal validation; no LiDAR-derived accepted heights; no production tile streaming or validated building heights in this preview.


## Active downtown road preview
- **Source:** Overture Maps Foundation Transportation / Segment, pinned release 2026-12-16.0; collection metadata is checked during every build and must declare ODbL-1.0.
- **Selection:** AOI-intersecting segment records filtered to subtype=road; bbox selection, not exact polygon clipping.
- **Geometry:** source LineString/MultiLineString centerlines transformed to EPSG:6344 local metres. No line simplification or topology edits are performed.
- **Properties retained:** stable segment ID, name, class, subclass, width rules, road flags, source records, and connector references.
- **Display:** class-based ribbon widths are cartographic styling only, not measured pavement widths. Road centerlines are not road-edge or curb geometry.
- **Limitations:** connector references are not yet assembled into a validated routable graph; mixed source provenance remains; provisional HAER site-level frame is not the production Arch midpoint.


## Active downtown terrain preview
- **Source:** USGS 3DEP MO_Saint_Louis_Lidar_2017_B17 bare-earth DEM, hosted by MSDIS ImageServer.
- **Source specification:** 1 m cell size, 32-bit elevation, horizontal EPSG:6344, vertical EPSG:5703 / NAVD88 GEOID12B. Source project reports 0.71 m nominal pulse spacing and QL2 collection.
- **Preview sampling:** ImageServer export is requested in EPSG:6344 as a 512×544 Float32 TIFF over the provisional downtown AOI. This is roughly 4 m grid spacing; it is a visual preview reduction, not a replacement for the source DEM.
- **Vertical frame:** source DEM is normalized by bilinear sampling at the provisional HAER site locator. This only aligns the prototype's vertical zero; it does not resolve the production Gateway Arch ground-level midpoint.
- **Runtime:** the compressed Float32 grid is SHA-256 verified in the browser, decoded, triangulated into one terrain mesh, and used to drape road ribbons and building bases.
- **Limitations:** 2017 epoch; rectangular provisional AOI; no local vertical accuracy guarantee; project-wide QC figures are not per-pixel guarantees; no production tile streaming.
