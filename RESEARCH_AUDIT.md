# Stage 1 Research Audit — Source Validation Update

**Research snapshot:** 2026-12-28  
**Status:** Preliminary desk audit; not a substitute for source-file inspection, local data extraction, legal review, or Stage 1 measurements.  
**Scope:** source availability, coordinate reference systems, streaming options, hosting constraints, and engineering risks.

## Executive findings

1. **A promising St. Louis lidar source exists.** The Missouri Spatial Data Information Service (MSDIS) exposes the 2017 MO St. Louis lidar project. Its ImageServer describes a QL2 collection with nominal pulse spacing 0.71 m, a 1 m bare-earth DEM, classified LAS 1.4 point clouds, intensity rasters, and hydro-flattened breaklines. The survey report specifies NAD83(2011), UTM zone 15, NAVD88/GEOID12B, and metres.
2. **USGS WESM now confirms the 2017 project's horizontal CRS as EPSG:6344.** The 2017 ImageServer still advertises WKID 26915, but the intersecting USGS work-unit record reports horiz_crs=6344, vert_crs=5703, and GEOID12B. Treat EPSG:6344 as the provisional source CRS; original LAS/DEM headers and independent control points remain mandatory before baking.
3. **The older 2012 lidar collection is not yet a safe fallback.** OpenTopography lists NAVD88/Geoid03, but the live WESM record for MO_STLOUIS_2012 reports vertical Unknown/GEOID09. The conflict must be resolved from original source files before any use.
4. **Municipal open data can supplement, not replace, core geometry sources.** The City public-data page lists current parcels, blocks, and strategic land use. The County GIS portal offers an all-data catalog and REST services. Building footprints and roads should be reconciled primarily from OSM/Overture and checked against available local authoritative layers.
5. **The streaming decision remains open.** OGC 3D Tiles 1.1 is purpose-built for hierarchical streaming of large geospatial 3D content and uses glTF tile content. A custom format may be smaller/simpler for this particular city, so both remain benchmark candidates.
6. **Hosting constraints affect tile packaging.** Cloudflare Pages Free allows 20,000 files per site and 25 MiB per asset. GitHub Pages publishes sites up to 1 GB with a soft 100 GB/month bandwidth limit. Avoid designs that produce thousands of tiny files or rely on GitHub Pages as an unlimited data CDN.
7. **Overture releases must be pinned.** Overture data is cloud-native Parquet partitioned by theme/type. Its December 16, 2026 release notes include a schema/data-layout change to the bbox struct field order. The pipeline must pin release/schema versions and access fields by name rather than relying on positional ordering.
8. **Three.js GPU cleanup is a correctness requirement.** Geometries, materials, and textures require explicit disposal; renderer statistics can help detect resource growth and track draw calls/triangles.
9. **The live WESM query confirms the 2017 St. Louis source CRS at project-work-unit level.** The provisional Arch/downtown AOI intersects project MO_Saint_Louis_Lidar_2017_B17 (work unit MO_StLouis_2017), with EPSG:6344 horizontal, EPSG:5703 vertical, GEOID12B, QL2, and 1 m DEM GSD. The ImageServer WKID 26915 remains a service-metadata discrepancy to reconcile against file headers.
10. **The older 2012 St. Louis work unit has conflicting vertical metadata.** WESM reports horizontal 26915, vertical Unknown, and GEOID09, whereas the OpenTopography catalog reports Geoid03. Do not use the 2012 collection until original file metadata resolves this conflict.
11. **The project-level WESM polygon is not a tile-level coverage guarantee.** A second resource-inventory step checks the linked metadata prefix and point-cloud directory for individual files and geographic bounds; original LAZ headers and valid-return checks will still be required.

## Source findings and implications

### Hero landmark validation baseline

- The National Park Service states that the Gateway Arch is 630 ft (192 m) tall and 630 ft (192 m) from leg to leg at ground level. These are authoritative high-level dimensions for a scale regression test, not a substitute for a surveyed centerline/curve model.
- The Stage 1 landmark check should validate the procedural Arch's height and leg-to-leg span against those dimensions, and separately validate the ground-level midpoint used as the local origin.

### USGS / MSDIS lidar

**2017 MO St. Louis lidar service**
- Service: [MO_StLouis_2017_B17_DEM_UTM ImageServer](https://lidar.msdis.missouri.edu/arcgis/rest/services/MO_StLouis_2017_B17_DEM_UTM/ImageServer)
- Project metadata directory: [USGS staged metadata](https://prd-tnm.s3.amazonaws.com/index.html?prefix=StagedProducts/Elevation/metadata/MO__Saint_Louis_Lidar_2017_B17/)
- Survey report: [St. Louis MSD lidar survey report (PDF)](https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/metadata/MO__Saint_Louis_Lidar_2017_B17/MO_StLouis_2017/Reports/StLouis-MSD%20LiDAR%20Survey%20Report.pdf)
- The service reports QL2, 0.71 m nominal pulse spacing, 1 m bare-earth DEM, classified LAS 1.4 point clouds, intensity imagery, and hydro-flattened breaklines.
- The survey report describes the project as approximately 626 square miles and specifies NAD83(2011), UTM 15, NAVD88 using GEOID12B, metres. It gives the QL2 target specification as RMSE <= 10 cm; this must not be reported as a measured result for every tile without checking the project's actual quality report and checkpoints.
- The ImageServer descriptive text states delivery in NAD83(2011)/UTM Zone 15N and NAVD88/GEOID12B, but its REST spatial-reference properties expose WKID 26915. The service also reports a 1 m pixel size. The live WESM work-unit query now reports EPSG:6344, EPSG:5703, and GEOID12B for the 2017 project; use 6344 as the provisional source CRS, subject to original file-header and control-point validation.
- USGS documentation states that EPSG codes are encoded in original LAS/LAZ and source DEM headers. Its WESM metadata includes per-work-unit fields for horizontal CRS, vertical CRS, geoid, point-cloud download link, and metadata link.
- Automated query result (2026-12-28): the provisional AOI intersects WESM project MO_Saint_Louis_Lidar_2017_B17, work unit MO_StLouis_2017, project_id 70934, workunit_id 70931. The record reports QL 2, 1 m DEM GSD, horizontal CRS 6344, vertical CRS 5703, geoid GEOID12B, and collection dates 2017-02-17 through 2017-02-27. Its metadata and point-cloud directory links are recorded in the generated report.
- The same AOI query returned the older work unit MO_STLOUIS_2012 under project MO_MISSOURI_and_GRAND_RIVER_BASINS_LIDAR, with horizontal CRS 26915, vertical CRS Unknown, and geoid GEOID09. This conflicts with the OpenTopography Geoid03 catalog record; the 2012 source is not approved as a fallback until its original metadata is reconciled.
- The project-level WESM footprint intersects the provisional AOI but is not an individual LAZ tile inventory. The linked point-cloud directory exposes MO_StLouis_2017.vpc, a STAC 1.0.0 collection whose per-tile features contain geographic polygons, point counts, projected bounds, compound CRS WKT, and relative LAZ asset links. VPC items independently identify EPSG:6344 + EPSG:5703 (NAVD88 height, GEOID12B).
- Automated VPC/AOI intersection identified four actual LAZ tiles. All four asset URLs returned HTTP 200. The Gateway Arch reference coordinate falls inside tile 7448_4278. Combined source size is 113,815,815 bytes (108.54 MiB) and 24,282,616 points; this is offline source data, not a browser payload.

| LAZ tile | Points | File bytes | Availability |
|---|---:|---:|---|
| 7433_4277 | 9,446,247 | 43,187,994 | HTTP 200 |
| 7433_4278 | 8,790,049 | 41,096,947 | HTTP 200 |
| 7448_4277 | 3,945,466 | 19,285,469 | HTTP 200 |
| 7448_4278 (Arch tile) | 2,100,854 | 10,245,405 | HTTP 200 |

- Original LAS header verification now passes for **all four** AOI-intersecting tiles. Each file is LAS 1.4, point format 6, LAZ-compressed, with a valid LASF signature and WKT VLR record 2112. All four HTTP Range requests returned 206 and read 1 MiB each (4 MiB total).
- For every tile, the original LAS header's point count exactly matches the VPC record; the reported file size matches VPC; all six projected coordinate bounds match VPC within 5 cm; and the original WKT contains EPSG:6344 (NAD83(2011)/UTM 15N) plus EPSG:5703 (NAVD88 height - US Geoid Model of 2012 B / GEOID12B). All eight validation checks passed for each tile.
- The four source tiles total 24,282,616 points and 113,815,815 bytes (108.54 MiB). This resolves the 2017 source horizontal/vertical CRS for the entire AOI tile set despite the ImageServer REST WKID 26915 discrepancy.
- No point records were downloaded or decompressed. The exact four-tile header report is preserved at research/results/usgs-2017-aoi-laz-header-inspections.json.
- The same project metadata prefix contains tile-grid shapefiles (including MSD_Tiles and STLCoGrid), a 2017 LiDAR Accuracy Report PDF, QC and calibration workbooks, and NVA/VVA survey-check-point shapefiles with DBF attributes and PRJ definitions. The STLCoGrid XML describes StatePlane Missouri East in US survey feet; inspect each shapefile's own .prj before using it and do not assume it shares the VPC/LAS CRS.
- A standard-library inspector is being added to extract the PDF text where pdftotext is available, parse all QC/calibration workbook rows, inspect NVA/VVA DBF attributes and residual statistics, and read the point shapefile coordinates/PRJ. The first automated pass found 35 NVA, 25 VVA, and 20 calibration points, with matching DBF/SHP record counts. The DBF tables contain surveyed X/Y/Z coordinates only (no LiDAR residual field); the QC workbook contains 61 rows, including an extra Z311 entry not present in the NVA/VVA shapefiles. The PRJ files describe NAD83(2011)/UTM Zone 15N in metres. The first run could not extract PDF text because pdftotext was absent. Poppler installation is added to CI so the official accuracy summary can be read. These reports/checkpoints are the next evidence gate; no accuracy claim is made until actual measured values are reviewed.
- A later main-branch re-query returned HTTP 429 for the VPC catalog even with the observed filename fallback. The successful four-tile inventory from workflow run 52196344751 is therefore preserved as a compact, provenance-recorded metadata snapshot at research/results/usgs-2017-arch-aoi-vpc-inventory.json. This snapshot contains no point-cloud bytes. The header workflow reads this versioned snapshot instead of repeatedly querying the rate-limited VPC service.
- USGS states that 3DEP products are public domain and free of charge without use restrictions. Preserve source citation and provenance regardless.
- A WIFIRE catalog resource named for this project exposes a GeoJSON tile index with one feature (tile 6998_4278) west of downtown. This is not a complete projectwide tile index and cannot establish whether downtown tiles are available or absent. Use WESM/LidarExplorer for the exact AOI.
- The ImageServer's published extent is approximately 686,493–763,423 m east and 4,244,140–4,315,942 m north in its advertised spatial reference. It is a useful index, not proof that every AOI has valid source returns or complete coverage.

**Older 2012 collection**
- [USGS 3DEP publication](https://pubs.usgs.gov/circ/1399/) includes a St. Louis/Gateway Arch lidar point-cloud example and describes a multi-agency collection.
- [OpenTopography catalog](https://portal.opentopography.org/dataCatalog?group=usgs) lists MO StLouis 2012 at about 2.10 points/m² over 1,572 km², surveyed Jan 29–Feb 1, 2012, with NAVD88/Geoid03 and EPSG:3857 horizontal coordinates in that catalog record.
- [Missouri lidar quality presentation](https://mgisac.org/wp-content/uploads/2011/01/MGISAC_MO-LIDAR.pdf) reports St. Louis County 2012 checkpoint results; this is useful historical context but does not replace checking the exact city AOI and source metadata.
- Because this source uses a different vertical geoid model and may use different horizontal coordinates, it must be processed as a separate source, not merged by assuming identical heights.

**Stage 1 data decision:** use the 2017 QL2 project as the preferred candidate. WESM supports EPSG:6344/EPSG:5703/GEOID12B, but do not bake until individual LAZ tiles, original file headers, vertical metadata, and checkpoint results are inspected. Keep the 2012 collection on hold until its GEOID09/Geoid03 discrepancy is resolved.

### Vector and municipal sources

- OpenStreetMap is ODbL-licensed. Attribution is required, and adapted database redistribution can trigger share-alike obligations. Perform a source-specific license review before publishing derived data; keep provenance and a clear separation of source-derived and original/independent assets.
- Overture publishes cloud-native Parquet by theme/type and exposes versioned releases. Its Buildings theme combines OSM, Esri Community Maps, and ML-derived sources; it is ODbL. Building/building-part height values are in metres where present, and feature-level source records should be retained. Pin a specific release/schema (2026-12-16 candidate) and parse named fields, not ordinal positions.
- City of St. Louis public downloads list current parcels, blocks, strategic land use, and building-permit records. These are useful for context, but permit records are not building footprints or reliable building-height geometry.
- The City Assessor ASR_PUBLIC_PARCELS Buildings layer (ID 7) is a polygon layer with BLDGHEIGHT, EAVEHEIGHT, ROOFFORM, BASEELEV, ROOFDIR, building IDs, and construction/demolition dates. It reports HasZ=false; its public REST schema does not specify height units, measurement method, or accuracy.
- City Mapping Division terms say information may not be sold or redistributed without written permission. Do not use the Assessor layer or derivatives in public game tiles unless written permission or an applicable redistribution license is obtained. City public-dataset terms are separate and disclaim completeness/accuracy; check each dataset's terms.
- St. Louis County's Geospatial Data Center provides an all-data catalog and REST services. Assess datasets individually for coverage, date, schema, coordinate system, accuracy, license, and reuse rights.
- Municipal tree inventory points are not a complete tree-canopy surface. Treat inventories, canopy rasters, and procedural tree placement as separate evidence classes.

### Coordinate reference system

- EPSG:26915 is NAD83 / UTM zone 15N, metre units.
- EPSG:6344 is NAD83(2011) / UTM zone 15N, metre units.
- USGS WESM now reports horiz_crs=6344 for the 2017 St. Louis work unit, supporting EPSG:6344 as the provisional source CRS despite the ImageServer's exposed WKID 26915.
- USGS documentation says the EPSG code is present in original LAS/LAZ and source DEM headers. Verify those headers and independent control points before the final project CRS decision; do not silently relabel the ImageServer.
- NAVD88 is not a complete vertical specification by itself. Record the geoid model (for example GEOID12B, GEOID09, or GEOID03), units, and transformation for every vertical source. The 2012 St. Louis WESM/catalog discrepancy is unresolved.
- Proposed strategy: use a consistent, explicitly defined project CRS after validating source metadata; transform all source features once in the bake pipeline; store CRS identifiers and transform provenance in manifests; keep the local Arch origin as a separate translation from projected coordinates.

### Tiling and 3D delivery

- [OGC 3D Tiles](https://www.ogc.org/standards/3DTiles/) is designed for streaming large 3D geospatial scenes. 3D Tiles 1.1 uses glTF-based tile content.
- Candidate custom alternative: versioned binary/GLB content plus a small JSON spatial hierarchy/manifest designed for this project.
- Stage 1 must compare both with identical geometry, materials, camera paths, network conditions, and browser/device.
- Compare 256 m, 512 m, and hierarchical subdivision. Count files/requests as well as bytes: a smaller tile can still be slower if it creates excessive request overhead.
- Do not use a bespoke format solely to save bytes if it creates an unsupported long-term format or reimplements standard features without a clear benefit.

### Rendering and resource lifecycle

- Three.js WebGLRenderer uses WebGL 2 and exposes renderer statistics such as draw calls and triangles.
- InstancedMesh can reduce draw calls for repeated geometry/material combinations.
- Geometries, materials, and textures are not all automatically freed when removed from the scene. The tile manager must have explicit ownership/ref-counting rules and dispose only resources no longer shared.
- Test memory/resource counts during repeated tile entry/exit, not just initial load.

### Hosting and CI security

- GitHub Pages: published site maximum 1 GB; soft bandwidth limit 100 GB/month.
- Cloudflare Pages Free: 20,000 files/site and 25 MiB maximum per asset. Larger objects require a different storage path such as R2, which must be evaluated against the no-cost requirement rather than assumed free at the needed scale.
- Keep a data manifest and versioned tile releases separate from source history when their size warrants it. Test CORS, content type, caching, range requests, and immutable version URLs.
- GitHub Actions third-party dependencies should be locked or pinned to verified full commit SHAs. Use least privilege and never expose secrets to untrusted pull-request code.

## Stage 1 experiment plan

### Geographic sample
Choose a small contiguous AOI around the Gateway Arch and adjacent downtown blocks only after intersecting:
- 2017 lidar project coverage and valid tile footprints,
- OSM building/road/water features,
- Overture building/transportation features,
- municipal parcels/blocks where relevant.

Save the exact AOI polygon and source query parameters in the experiment manifest so every candidate format uses the same sample.

### Required outputs
1. Source inventory with exact dataset versions, checksums, license, CRS, vertical reference, coverage, and retrieval date.
2. A small normalized world-data sample with per-feature provenance and confidence.
3. At least two equivalent tile builds: OGC 3D Tiles/glTF and custom candidate.
4. Tile-size variants: 256 m, 512 m, and one hierarchical strategy.
5. A browser benchmark page with identical camera paths and quality settings.
6. A report covering compressed transfer, request count, first-visible time, parse/decode time, peak memory, GPU resource counts, draw calls, triangles, frame-time percentiles, and repeated-streaming behavior.
7. Fixed-view screenshots from the same camera transforms for visual comparison.
8. A CRS validation report including the WKID discrepancy, source LAS/DEM metadata, control/check points, and measured residuals.

### Acceptance gates
- Do not claim a datum is correct until original source metadata and independent control points agree within a documented tolerance.
- Do not claim building heights are lidar-derived unless extraction method, point classes, ground model, and confidence are recorded.
- Do not claim QL2 RMSE as measured performance without the project's actual checkpoint report.
- Tile format and dimensions remain undecided until both candidates complete the same benchmark.
- No performance claim based solely on virtualized CI graphics.
- Any license ambiguity blocks publication of affected data until resolved.
- City Assessor data and derivatives must not be published without written permission or a clear redistribution license.
- Overture/OSM-derived outputs must comply with ODbL attribution and share-alike obligations.

## Known uncertainties / open questions
- Exact 2017 LAS point-cloud tile coverage and availability over the chosen downtown AOI.
- Whether the ArcGIS ImageServer WKID is a legacy/misassigned CRS identifier or whether source delivery has been transformed relative to the survey report.
- Exact vertical model metadata on each raster and LAS product; GEOID12B is stated in the survey report, but each source file must be checked.
- Whether City Assessor height fields are in feet or metres, their measurement method, update date, and accuracy; and whether written permission for redistribution can be obtained.
- Current OSM/Overture feature coverage and conflict rates in the AOI.
- Best no-cost durable location for growing baked tiles if Pages limits become restrictive.
- Cloudflare Pages account setup and preview deploy behavior.

## Primary references

- [NPS Gateway Arch dimensions](https://www.nps.gov/jeff/faqs.htm)
- [NPS Gateway Arch fact sheet](https://home.nps.gov/jeff/planyourvisit/gateway-arch-fact-sheet.htm)
- [USGS/MSDIS 2017 lidar ImageServer](https://lidar.msdis.missouri.edu/arcgis/rest/services/MO_StLouis_2017_B17_DEM_UTM/ImageServer)
- [2017 St. Louis lidar survey report](https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/metadata/MO__Saint_Louis_Lidar_2017_B17/MO_StLouis_2017/Reports/StLouis-MSD%20LiDAR%20Survey%20Report.pdf)
- [USGS 3DEP spatial metadata/WESM](https://www.usgs.gov/3d-elevation-program/3dep-spatial-metadata)
- [USGS WESM data dictionary](https://www.usgs.gov/ngp-standards-and-specifications/wesm-data-dictionary)
- [USGS guide to EPSG codes in LAS/LAZ and DEM headers](https://rockyweb.usgs.gov/outgoing/TNM_Help/Documents/EPSG_Code_and_Projection.pdf)
- [USGS 3DEP product terms and access](https://www.usgs.gov/3d-elevation-program/about-3dep-products-services)
- [USGS TNM Access API](https://tnmaccess.nationalmap.gov/api/v1/docs)
- [WIFIRE 2017 St. Louis LAZ catalog resource](https://wifire-data.sdsc.edu/dataset/usgs_lpc_mo_stlouis_2017_las_2018)
- [City Assessor Buildings layer](https://maps8.stlouis-mo.gov/arcgis/rest/services/ASSESSOR/ASR_PUBLIC_PARCELS/MapServer/7)
- [City Mapping Division terms of use](https://www.stlouis-mo.gov/government/departments/planning/mapping-graphics/terms.cfm)
- [City public dataset terms of use](https://dynamic.stlouis-mo.gov/opendata/terms.cfm)
- [Overture Buildings guide](https://docs.overturemaps.org/guides/buildings/)
- [Overture Building schema](https://docs.overturemaps.org/schema/v1.18.0/reference/buildings/building/)
- [Overture BuildingPart schema](https://docs.overturemaps.org/schema/v1.18.0/reference/buildings/building_part/)
- [Overture attribution and licensing](https://docs.overturemaps.org/attribution/)
- [USGS LidarExplorer](https://apps.nationalmap.gov/lidar-explorer/)
- [City of St. Louis public datasets](https://dynamic.stlouis-mo.gov/opendata/downloads.cfm)
- [City mapping and graphics division](https://www.stlouis-mo.gov/government/departments/planning/mapping-graphics/)
- [City open data dataset catalog](https://www.stlouis-mo.gov/data/index.cfm)
- [St. Louis County Geospatial Data Center](https://gis.stlouiscountymo.gov/)
- [OpenStreetMap attribution and ODbL](https://www.openstreetmap.org/copyright/attribution-guide)
- [Overture Maps data repository](https://github.com/OvertureMaps/data)
- [Overture December 16, 2026 release notes](https://docs.overturemaps.org/blog/2026/12/16/release-notes/)
- [OGC 3D Tiles](https://www.ogc.org/standards/3DTiles/)
- [Three.js WebGLRenderer](https://threejs.org/docs/pages/WebGLRenderer)
- [Three.js disposal guide](https://threejs.org/manual/pages/how-to-dispose-of-objects.html)
- [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)
- [Cloudflare Pages limits](https://developers.cloudflare.com/pages/platform/limits/)
- [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use)


### Independent NVA DEM sampling experiment

The 2017 bare-earth DEM ImageServer exposes the ArcGIS ImageServer `getSamples` operation (Image capability), a 1 m cell size, 32-bit floating-point pixels, and native service WKID 26915. Its service description says the delivered source data is NAD83(2011)/UTM Zone 15N, NAVD88 GEOID12B. The original LAS headers and checkpoint PRJ files confirm the intended input horizontal CRS is EPSG:6344.

The current research tool adds an independent sample of the 35 NVA checkpoint XY locations, supplied as EPSG:6344 multipoint geometry. It requests both nearest-neighbor and bilinear samples at 1 m pixel size and computes DEM-minus-surveyed-Z bias, RMSE, MAE, and 95th-percentile absolute residual. The service's handling of EPSG:6344 input versus native WKID 26915 will be validated from its response; no datum transformation is assumed. This is an independent service-based cross-check, not a replacement for the official accuracy report, and it does not sample VVA checkpoints against a bare-earth DEM.


The independent 1 m DEM sample cross-check completed for all 35 NVA checkpoints: 35/35 returned valid samples, with no NoData points. Nearest-neighbor and bilinear requests returned identical elevations. Residual is DEM minus surveyed checkpoint Z:
- Mean bias: -0.018872 m.
- RMSE: 0.043492 m.
- Mean absolute error: 0.033573 m.
- 95th-percentile absolute residual: 0.084463 m.
- Maximum absolute residual: 0.089469 m.

The independent RMSE is 0.0065 m higher than the report's 0.037 m NVA RMSE, but remains well below the 0.10 m NVA RMSE limit. It is a separate service-based sample, not a replacement for the official report. The sample responses return Esri WKID 102384, which Esri identifies as NAD_1983_2011_UTM_Zone_15N (equivalent to EPSG:6344); the ImageServer REST metadata itself continues to advertise WKID 26915. This returned CRS is consistent with the original LAS and checkpoint source CRS.


### Project-specific data-use metadata

USGS 3DEP is generally public-domain, but the project-specific FGDC metadata and any companion best-use XML must still be inspected and preserved. The source inventory tool now extracts `accconst`, `useconst`, `distliab`, disclaimers, citation title/origin/date, abstract, purpose, and metadata standard fields from every discovered XML metadata object. The next explicit source refresh will publish those exact fields into the inventory artifact. No additional project-specific license claim is made until that artifact is reviewed.


### USGS 3DEP terms review

The main-branch source inventory parsed the project's FGDC XML and companion best-use XML. The raw swath LAS, classified LAS, bare-earth DEM, intensity, breakline, and project metadata records all show `accessConstraints: Unknown` and `useConstraints: Unknown`; the project XML does not itself provide a specific license statement.

USGS's current 3DEP program page states that all 3DEP products are available free of charge and without use restrictions, and the USGS Science Data Catalog identifies the 3DEP lidar point-cloud collection as public domain. The USGS-distributed 3DEP point clouds and DEM are therefore cleared under the program-level terms, with citation and provenance retained. The project XML's “Unknown” fields remain recorded as a metadata limitation.

The inventory also found auxiliary files that are not included in the game:
- `STLCoGrid.shp` carries an explicit condition that the data, or portions of it, may not be shared without consent of the St. Louis County Department of Planning. Exclude it from the runtime and derived game assets.
- `MSD.Outside_Boundary.shp` metadata contains “REQUIRED” template placeholders for access/use constraints, not an actual license. Exclude it.
- NVA/VVA/calibration checkpoint shapefiles have no populated access/use terms; retain them for internal QA only and do not redistribute their raw point coordinates.

The full structured decision and provenance are in research/results/usgs-2017-source-terms-summary.json.


### Overture Buildings research baseline (before AOI query)

The current Overture release is `2026-12-16.0`, schema `v2.1.0`. The release notes report an OSM cutoff of 2026-12-04 for Buildings and document a GeoParquet 1.1 bbox struct field-order change to `xmin, ymin, xmax, ymax`; all project queries must access bbox members by name. The building collection is licensed ODbL-1.0.

The Buildings theme contains `building` and `building_part` feature types. Building footprints may be footprint or roofprint geometry; `height` and `roof_height` are metres; `num_floors`, `min_height`, `roof_shape`, `has_parts`, and the `sources` array can inform 3D reconstruction. Building parts are associated with parents via `building_id` and the building_part dataset is sourced from OSM. The Buildings theme conflates OSM first, then compatible community/authoritative/ML sources; source quality is therefore not uniform, and per-feature `sources` must be retained.

The official `overturemaps` Python client v2.2.0 is the preferred AOI reader: its Python API supports an explicit `release` argument and uses the STAC spatial index to read only intersecting files. The CLI defaults to latest, so the research script uses the Python API and pins `2026-12-16.0`. A STAC-index warning is treated as an error to prevent accidental global scans. The first query uses the existing 2.25 km × 2.1 km Arch/downtown AOI; only a compact summary is committed, with extracted feature data retained as a CI artifact.


### Overture Buildings AOI query — measured result

The pinned Overture Maps release `2026-12-16.0` (schema `v2.1.0`, official Python client `2.2.0`) was queried successfully using its STAC spatial index for the approved WGS84 bounding box (west -90.196, south 38.615, east -90.1735, north 38.634). Both collections identify license `ODbL-1.0`. This is a bbox-intersection query, not a clipped exact polygon extraction.

**Buildings:** 437 features; all 437 have geometry and bbox; no duplicate IDs. Explicit height is present on 140/437 (32.037%), with median 11.416 m and p95 87 m. Floor count is present on 278/437 (63.616%), median 3 and p95 19.15 floors. Roof height is present on only 2/437 (0.458%). Twenty-two buildings advertise `has_parts`. All 437 features have at least one source record; source records comprise 433 OpenStreetMap and 86 Microsoft ML Buildings entries (519 source records total). Source update timestamps range from 2013-11-15 to 2026-10-21.

**Building parts:** 66 features; all have geometry and bbox; no duplicate IDs. All 66 parents are present in the same AOI building query. Explicit height is present on 54/66 (81.818%), median 145.5 m and maximum 192 m. Floor count is present on 27/66 (40.909%), median 17. Roof height is present on 22/66 (33.333%). All 66 part source records identify OpenStreetMap.

**Interpretation:** Overture is useful for footprint coverage, semantics, provenance, and some height/floor tags. It is not a complete height source: two-thirds of the building features have no explicit height, and roof-height coverage is negligible on parent buildings. Building-part heights are more complete, but the values must be checked against geometry and known landmark dimensions before use. The building height distribution includes a minimum positive value of 0.0272 m and a maximum of 192 m; these are flagged for per-feature review, not accepted as correct by default. The 192 m value is dimensionally consistent with the Gateway Arch's published height, but spatial geometry confirmation is still required before identifying it as the Arch.

The report is retained as a 30-day GitHub Actions artifact. The research script is being extended to preserve each feature's bbox, source list, and suspicious-value flags so the tall/short outliers can be checked spatially without committing raw geometries.


### Overture per-feature review and Gateway Arch match

A second opt-in query preserves per-feature bboxes, source records, attribute values, and serializable geometry for all 503 AOI features (437 buildings and 66 building parts) in a temporary GitHub Actions artifact, without committing raw geometry. Geometry is encoded as GeoJSON where available or WKB hex otherwise, for later visual overlay against the MSDIS imagery. All 503 have geometry and bbox; there are no duplicate IDs. Every one of the 66 building parts links to a parent building in the same AOI query.

The strongest finding is the Gateway Arch:
- Overture parent feature ID `a185e8da-ec77-4bbb-bb7e-55b882691d51`, sourced from OSM relation `r12813920@11`.
- Parent height: 192 m; bbox: approximately 74.41 m east-west × 187.59 m north-south.
- The bbox location and north-south span, together with the 192 m tagged height, strongly match the Gateway Arch and the NPS-published 630 ft / 192 m height.
- It has 32 linked OSM building parts, all with explicit heights (82.5–192 m).
- The parent feature's `num_floors=63` is semantically invalid for the Arch and is explicitly rejected as a geometry input.

Flagged anomalies:
- One Microsoft ML Buildings feature reports height 0.0272 m. It has no OSM source record or confidence value and is rejected as a usable building height.
- One religious building feature reports total height 8.50 m and roof height 13 m. It is quarantined pending source/geometry reconciliation.
- One parent building is the sole feature above 150 m; it is the Arch. Its 63-floor attribute accounts for the sole parent-building floor count above 50.
- Twenty-four building parts exceed 150 m; these are primarily segments of the Arch's 32-part decomposition and should not be interpreted as 24 separate tall buildings.

**Source decision:** Overture is useful for footprint coverage, semantics, part relationships, source provenance, and selected explicit heights after validation. It is not a complete height truth layer: only 32.0% of parent buildings have explicit heights, and source quality varies. Fill missing heights from independently validated lidar derivation or labeled estimates; never silently substitute.

The compact reviewed summary and provenance are committed at `research/results/overture-2026-12-16-arch-downtown-summary.json`. The full feature-level report remains in the 30-day GitHub Actions artifact.


### LiDAR point-cloud processing experiment — implementation prepared

The four VPC-intersecting 2017 LAZ files total 113,815,815 bytes and 24,282,616 LAS 1.4 point-format-6 records. The next experiment downloads each file to a temporary directory, verifies its byte count and SHA-256, and reads it in one-million-point chunks. It records per-class counts, return/number-of-returns distributions, class-specific Z ranges, intensity statistics, withheld/overlap/synthetic/keypoint flags, one-metre Z histograms for ground (class 2) and building (class 6), point density over each header footprint, and exact VPC/header checks.

The reader choice for this bounded research task is `laspy 2.7.0` with `lazrs 0.8.2` and `pyproj 3.8.0`: laspy supports LAS 1.4 point formats and chunked reads, lazrs supplies the compressed LAZ backend, and pyproj is required to parse/validate the compound horizontal + vertical CRS. These packages are isolated in `requirements-research-lidar.txt`; they are not runtime dependencies. PDAL remains a candidate for later complex filtering/baking pipelines, but would add a larger system-level install for this initial inventory task.

The script deletes each source LAZ file after inspection and uploads only the compact JSON report as a temporary CI artifact. No point-cloud bytes or point records enter the repository.


The first main-branch attempt exposed a dependency-resolution conflict: laspy 2.7.0 requires `lazrs>=0.8.0,<0.9.0`, so lazrs 0.9.0 cannot be paired with it. The research pin is corrected to lazrs 0.8.2. Pull-request CI now installs and imports the isolated research dependencies and runs `pip check`, so a mismatch is caught before merge. No LAZ point data were processed in the failed attempt.

The compatible package versions installed successfully in CI, but the initial `pip check` ran against the runner's system Python and reported an unrelated pre-existing `python-debian` / `charset-normalizer` package inconsistency. The dependency validation now uses a dedicated virtual environment so it checks only the project's pinned research dependencies.

The corrected research dependency set (`laspy 2.7.0`, `lazrs 0.8.2`, `pyproj 3.8.0`) installed successfully in a clean virtual environment; `pip check` found no broken requirements and the package import/version check passed. The PR suite also passed all 43 tests. The four-tile point inventory has not yet been run; this follow-up merge triggers the live source processing.

The first corrected refresh request did not start because the workflow's push path filter did not include the documentation-only trigger commit. The filter now includes `STATUS.md`; the next merge title token will start the opt-in LAZ point inventory.


### Four-tile LAZ point inventory — classification result

The first full point-record inspection completed successfully on 2026-12-28. All 24,282,616 records across the four AOI-intersecting 2017 LAZ tiles were decoded in bounded one-million-point chunks. Downloaded bytes matched the VPC inventory; SHA-256 checksums were recorded; point counts and projected header bounds matched the independently captured VPC metadata; and the original compound CRS remained EPSG:6344 + EPSG:5703/GEOID12B.

The inventory contains 15,356,933 class 1 unclassified points (63.242%), 7,513,101 class 2 ground points (30.940%), 522,116 class 9 water points (2.150%), 866,688 class 17 bridge-deck points (3.569%), 14,323 class 7 low-point/noise points (0.059%), and 9,455 class 10 rail points (0.039%). No class 6 building points occur in any of the four tiles. Under the ASPRS LAS 1.4 classification table, class 17 means bridge deck, not building; class 1 means unclassified. These codes are not interchangeable.

This does not invalidate the point cloud for building analysis, but it changes the extraction strategy. The next experiment must use validated OSM/Overture footprints to constrain class 1 returns, compare their elevations to a class 2 ground surface, and exclude water, rail, bridge-deck, noise, and overlap points. Roof extraction must be tested on selected known buildings and checked against explicit source heights before it is trusted. The 2017 point cloud remains useful for terrain and transportation structures, but the four-tile inventory alone does not establish complete building geometry.

The compact per-tile result, densities, checksums, and validation provenance are committed in `research/results/usgs-2017-lidar-point-inventory-summary.json`. The full point inventory remains a temporary GitHub Actions artifact; raw LAZ data and point records are not retained in the repository.


### Raw OSM versus Overture comparison — tool prepared

A research-only comparison tool now queries raw OSM building and building-part ways/relations for the same provisional WGS84 AOI used by the pinned Overture 2026-12-16.0 Buildings/BuildingPart query. It matches Overture `sources` entries identifying OpenStreetMap records to raw OSM object IDs and compares source versions. The result distinguishes raw OSM coverage, Overture source-ID matches, unmatched source IDs, and version differences. It deliberately does not claim that an object-ID match proves polygon geometry or height accuracy.

The comparison is opt-in through the main-branch workflow token `[refresh-osm-compare]` to avoid unnecessary Overpass requests. Both datasets are ODbL; any derivative output must retain source provenance and undergo share-alike review. The live comparison has not yet run; its counts and coverage remain unverified until the workflow artifact is inspected.


### Raw OSM versus Overture source-ID comparison — measured result

The first live comparison completed on 2026-12-28. It queried raw OSM building/building-part ways and relations through Overpass (data timestamp `2026-12-28T03:22:52Z`) and matched them against the OSM source record IDs on the pinned Overture `2026-12-16.0` Buildings/BuildingPart features in the same WGS84 AOI bbox.

Raw OSM returned 434 building objects and 67 building-part objects. Overture returned 437 parent building features and 66 building-part features. All 433 Overture parent-building OSM source IDs were present in current OSM; all 66 Overture building-part OSM source IDs were present. This is 100% Overture-source-ID match coverage and 99.77% raw OSM parent-building coverage (433/434), plus 98.507% raw OSM building-part coverage (66/67). One raw parent way (`way:1349287640`) and one raw part way (`way:481119267`) were not represented in Overture's OSM source records. No Overture source IDs were absent from current OSM.

Three parent source versions differ from current OSM: Gateway Arch relation 12813920 is Overture version 11 versus current OSM version 12; way 108706999 is version 31 versus 33; and way 625474290 is version 3 versus 4. All 66 building-part versions match. These differences are consistent with comparing a pinned historical release to current OSM state; they are not by themselves evidence of a geometry error.

**Interpretation:** source-ID coverage is strong, but this test does not compare geometry, topology, or positional accuracy. The next gate is polygon-level comparison using projected geometries and metrics such as validity, intersection-over-union, relative area difference, and centroid offset. The two raw OSM objects absent from Overture source records should be reviewed separately. The compact result and workflow/artifact provenance are committed at `research/results/osm-overture-2026-12-16-source-id-comparison-summary.json`; the full raw OSM/Overture comparison report remains a 30-day workflow artifact.


### OSM/Overture polygon geometry comparison — tool prepared

A research-only geometry QA tool is now implemented for the 433 matched parent-building OSM source objects and 66 matched building-part source objects. It requests raw OSM way/relation geometry, reconstructs multipolygon outer/inner rings, decodes pinned Overture WKB, repairs polygonal geometry for measurement while recording original validity, transforms both to EPSG:6344, and calculates IoU, relative area difference, centroid offset, and Hausdorff distance. Per-feature results and summary distributions are retained as a CI artifact; no raw geometry is committed.

The spatial research dependencies are pinned separately from the browser runtime (`overturemaps==2.2.0`, `shapely==2.2.0`, `pyproj==3.8.0`). PR CI validates them in an isolated virtual environment and runs dedicated geometry tests. The live comparison has not yet run; no geometry agreement or positional accuracy is claimed until the opt-in `[refresh-osm-geometry]` workflow completes and its artifact is reviewed.


### OSM/Overture polygon geometry comparison — measured result

The live geometry comparison completed on 2026-12-28. It used Overpass OSM snapshot `2026-12-28T03:30:06Z`, pinned Overture release `2026-12-16.0`, and EPSG:6344 for projected metrics. It compared 433 parent-building source pairs and 66 building-part source pairs. All 499 pairs had IoU >=0.98. Parent-building IoU ranged 0.997443–1.0 (median 1.0); maximum absolute area difference was 0.047%, centroid offset 0.13 m, and Hausdorff distance 1.38 m. All 66 building parts matched exactly at reported precision. No matched OSM or Overture geometries were missing or invalid before repair.

The largest parent discrepancy is relation 2511955 (IoU 0.997443, area difference 0.047%, centroid offset 0.13 m, Hausdorff 1.38 m). Three parent source versions differ: Gateway Arch relation 12813920 (Overture v11/current OSM v12), way 108706999 (v31/v33), and way 625474290 (v3/v4). Their geometries still have IoU >=0.999724. Two raw OSM objects are absent from Overture source records: parent way 1349287640 and building-part way 481119267.

**Critical limitation:** because each Overture feature identifies the same OSM source object being compared, this is a source-geometry preservation test—not an independent positional accuracy test. The result supports using Overture as a convenient normalized, provenance-linked footprint representation, but LiDAR/ground checks remain necessary before claiming positional accuracy or deriving building heights. The full per-feature report remains a workflow artifact; the compact result is committed at `research/results/osm-overture-2026-12-16-geometry-comparison-summary.json`.


### Footprint-constrained LiDAR roof candidate experiment — tool prepared

The first extraction prototype is implemented but not yet run on the source tiles. It substitutes Overture building parts for parents where parts exist, verifies the four LAZ tile SHA-256 values against the committed inventory, builds a 2 m mean-ground grid from valid class 2 points, and estimates local ground at candidate points using inverse-distance weighting of the nearest four grid cells within 15 m. Candidate returns are class 1 first returns contained by the source-linked footprints; overlap, withheld, and synthetic points are excluded.

The output is per-footprint aggregate statistics only: candidate count/density, ground-reference coverage, positive above-ground p50/p90/p95, distance to ground support, and differences from explicit Overture heights. The Gateway Arch's 32 building parts are reported separately. Raw LAZ and raw point records are temporary and are not uploaded.

This is a feasibility experiment, not a classification or production-height algorithm. Class 1 includes vegetation and other unclassified returns; a point inside a footprint is not necessarily a roof point. The ground model is derived from the same lidar acquisition, and Overture heights are mixed-source references. No independent positional or vertical accuracy claim is made. The pinned research stack includes SciPy only for the nearest-ground search and remains isolated from the browser runtime.


### Footprint-constrained LiDAR roof candidate experiment — measured result

The first live run completed on 2026-12-28 against the four checksum-verified USGS 2017 LAZ tiles and Overture release `2026-12-16.0`. It selected 385 parent footprints and 66 building-part footprints (451 total); 31 parent footprints were skipped because less than 98% of their footprint area intersected the available LiDAR analysis bounds. The 2 m class-2 ground grid had 506,451 populated cells out of 1,005,156 (50.385%) and used 2,286,269 ground points. Candidate returns were LAS class 1 first returns inside the selected footprints, excluding overlap, withheld, and synthetic points. Of 1,265,272 point-to-footprint matches, 42,289 were duplicate matches caused by overlapping selected footprints. 919,385 matches had a ground reference within 15 m; 345,887 (27.337%) did not.

Of 451 analyzed footprints, 168 met the prototype's minimum support rule for comparison with explicit Overture heights. The candidate p95-minus-Overture-height distribution had a median of +2.024 m, p90 +12.15 m, p95 +15.577 m, and extremes from -122.274 m to +101.81 m. 106/168 were within 5 m and 137/168 within 10 m. These aggregate comparisons are only an initial feasibility signal: class 1 is unclassified, footprint containment is not roof classification, the ground surface is interpolated from the same acquisition, and Overture heights are mixed-source references.

The Gateway Arch has 32 Overture building parts; 31 had at least 20 ground-referenced candidate returns. Of those 31, 20 p95 values were within 5 m and 27 within 15 m of the corresponding Overture part height (median difference -1.6 m). However, four parts returned p95 values below 1 m and one part had no candidate returns. Some upper parts yielded values near 191 m, broadly consistent with the Arch's published 192 m height, but the incomplete part-level coverage means this is not a complete or independently validated Arch reconstruction.

**Decision:** keep this as research-only candidate evidence. Do not publish these values as production building heights. Before another height decision, fix duplicate point assignment across overlapping footprints, investigate the anomalous Arch parts and extreme per-feature residuals, and validate ordinary buildings against independent height references. The compact result is committed at `research/results/usgs-2017-footprint-roof-candidate-summary.json`; the full per-feature audit remains a 30-day workflow artifact from run `52218621333` (artifact SHA-256 `625fd181312b07689637a8e99a01b38af783e4659565ac0dcead879e4bea091b`).


## Independent geodetic control inventory — next QA lead

The 2017 project accuracy report does not publish a numeric horizontal-accuracy statistic. NOAA National Geodetic Survey's Data Explorer API provides a radial search for publishable survey-control marks, including position and vertical datum/source/order attributes. An opt-in, standard-library-only inventory tool has been added at `scripts/research/query_ngs_control.py`; it searches within 2,500 m of the Gateway Arch Overture bounding-box midpoint and preserves each returned mark's published datum and quality metadata. This center is a search convenience only and is not the approved local world origin. The query inventory will not be treated as accuracy evidence: original NGS datasheets, datum/epoch transformations, mark recovery, and independent identification in the lidar/imagery are required before any control mark can validate the 2017 surface. API documentation: https://geodesy.noaa.gov/web_services/data-explorer.shtml.


## NOAA NGS Arch-area control inventory results

The NGS Data Explorer radial query returned 26 publishable control marks within 2,500 m of the Arch-area search center; all 26 had valid coordinates. Position sources: 2 ADJUSTED, 4 HD_HELD1, 8 HD_HELD2, and 12 SCALED. The two adjusted positions are JC1598 (ST LOUIS COURTHOUSE), 394.5 m from the search center, and JC1590 (ST LOUIS BOHEMIAN CHURCH), 2,228.3 m away. Both are NAD 83(1997), position order 3, and have no orthometric height in the radial response. The closest mark, JC0188 (A 311), is only 52.8 m from the search center but has an HD_HELD1 position; JC0191 at 163.7 m is SCALED. NGS describes ADJUSTED positions as least-squares adjusted; HD_HELD1 as differential handheld GPS (estimated ±3 m); HD_HELD2 as autonomous handheld GPS (estimated ±10 m); and SCALED as map-derived. Thus proximity alone is not useful: only the two adjusted positions merit full datasheet review as possible horizontal controls. The 24 NAVD 88 heights are reported as ADJUSTED, but their horizontal positions can still be low quality. See `research/results/ngs-control-arch-area-summary.json`.

The adjusted candidates are in NAD 83(1997), not the project's NAD83(2011)/EPSG:6344. Their original datasheets must be reviewed for position accuracy, epoch/realization, monument type, condition, stability, recovery notes, and any published survey ties. A valid coordinate transformation must be documented before any comparison. The inventory is not a horizontal-accuracy result and does not prove that either monument was identifiable in the 2017 lidar acquisition. NGS metadata references: https://geodesy.noaa.gov/INFO/pids2shapefile_metadata.html and https://geodesy.noaa.gov/marks/descriptors.shtml.


## NOAA NGS PID detail review

The NGS PID API returned full detail records for all 26 radial-search marks. The two only ADJUSTED horizontal-position candidates are not ground monuments: JC1598 (ST LOUIS COURTHOUSE) is a spire; JC1590 (ST LOUIS BOHEMIAN CHURCH) is a church spire. Both are listed GOOD, last recovered 2016-07-30 and 2012-07-25 respectively, with NAD 83(1997), position order 3. Neither PID response provides an orthometric height or network horizontal accuracy fields. Their spire tips may be identifiable in lidar, but their datasheets must establish exact monument point definition, survey accuracy, and datum realization before use.

The closest non-adjusted ground candidate is JC0188 (A 311), a bench mark disk in the footings of a small/medium structure, condition GOOD, last recovered 2026-07-29. It has HD_HELD1 position quality (not adjusted) but NAVD 88 vertical order 1, class 1. This could be considered for vertical validation only after position uncertainty and exact mark location are checked. The nearby JC0191 is SCALED and its condition is MARK NOT FOUND; it is excluded. No NGS mark is yet accepted as a horizontal accuracy checkpoint. See `research/results/ngs-control-pid-details-summary.json`.


## Original NGS datasheet findings and control-point suitability

Three original datasheets were retrieved from NGS and inspected. JC0188 (A 311) is a bench mark disk set in the top of the east end of the concrete headwall of the pedestrian subway connecting the Gateway Arch legs, about 75 ft north of the north corner of the south leg and roughly 0.5 m above ground. Its published height is 136.310 m NAVD 88, first-order Class I, determined by differential leveling and adjusted by NGS in June 1991. Its horizontal position is HD_HELD1 with estimated ±3 m accuracy; stability class C says the mark may hold but is of a type commonly subject to surface motion. It was recovered in good condition on 2026-07-29. This is a strong candidate for a local vertical check if the headwall surface/mark is identifiable in the 2017 point cloud, but it is not a precise horizontal control point.

JC1598 (ST LOUIS COURTHOUSE) is a spire mark; the station description identifies the ball at the top of the dome. Its NAD 83(1997) horizontal coordinates are ADJUSTED, HORZ ORDER THIRD, established by classical geodetic methods and adjusted by NGS in February 2000. It has no published orthometric height in the datasheet; last recovered in good condition on 2016-07-30. JC1590 (ST LOUIS BOHEMIAN CHURCH) is the gold cross and ball atop an approximately 100 ft church spire. It likewise has NAD 83(1997) ADJUSTED, HORZ ORDER THIRD coordinates adjusted in February 2000, no orthometric height, and last recovered in good condition on 2012-07-25. The datasheets do not state a third-order class or numeric local/network accuracy, so do not infer a precise error bound from the order label alone. These are potential high-level horizontal landmarks only if the corresponding spire features can be positively identified in the 2017 point cloud.

All three marks must be transformed into the project's NAD83(2011)/EPSG:6344 frame using an authoritative NGS transformation. A new opt-in step queries the NOAA NGS NCAT LLH service for each candidate and records the response/error; no ballpark PROJ transformation is permitted. The next QA step is to identify the headwall and spire features in the 2017 LAZ data, compare JC0188's NAVD 88 height to the correct headwall surface, and assess whether either spire can provide an independent horizontal residual. No mark is yet accepted as a measured horizontal accuracy checkpoint. See `research/results/ngs-control-datasheet-summary.json`.


## NGS NCAT transformation results and Missouri HARN mapping

The first NCAT query successfully transformed JC0188 from NAD83(1986) to NAD83(2011). NCAT returned latitude 38.6241451794, longitude -90.1851120165, UTM zone 15 northing 4,278,828.094 m and easting 745,052.345 m. Its local transformation error estimates were 0.0228 m latitude and 0.0191 m longitude. These estimates describe the datum transformation only; the original mark coordinate remains HD_HELD1 with estimated ±3 m horizontal accuracy, so that source uncertainty dominates.

The initial NCAT query submitted JC1598 and JC1590 as `NAD83(1997)` and returned N/A for transformed latitude/longitude. Their source realization is Missouri's HARN: NGS Technical Report NOS NGS 63 lists Missouri's HARN as `NAD 83(1997:MO)`. NCAT instructs users to select `NAD83(HARN)` when a state-specific HARN realization is used. PR #55 applies that documented mapping to the NCAT request while preserving the original datasheet datum in the report. The initial N/A results and their UTM coordinates are not accepted as transformed project coordinates. The corrected HARN requests must return valid transformed coordinates and local error estimates before any spire-point comparison.

Sources: NGS Technical Report NOS NGS 63, Table 4-1 (https://www.ngs.noaa.gov/PUBS_LIB/NOAA_TR_NOS_NGS_63.pdf); NGS NCAT mapping instructions (https://geodesy.noaa.gov/NCAT/).


## Overlap-resolved LiDAR roof-candidate experiment

The corrected live run (GitHub Actions 52291011691, source commit `bc45937672d7ac32e70740b6b43d2e86bac4a64a`) completed successfully on all four checksum-verified 2017 LAZ tiles (113,815,815 bytes / 108.543 MiB). It analyzed 451 footprints (385 parent buildings and 66 parts); 31 parent footprints were skipped for insufficient tile coverage. The 2 m class-2 ground grid contained 1,005,156 cells, of which 506,451 (50.385%) were valid, using 2,286,269 ground points.

The extraction saw 4,710,628 class-1 first returns in the analysis bounds. Raw point-to-footprint matches were 1,265,272; deterministic smallest-footprint assignment removed 42,289 duplicates across 26,078 multiply-matched points, leaving 1,222,983 unique candidate points. Of these, 889,439 (72.727%) had an interpolated ground reference within 15 m; 333,544 did not. The 15 m ground model is derived from the same LiDAR acquisition and is not independent control.

Only 167 footprints had at least 20 ground-referenced candidate returns. Comparing candidate p95 heights to mixed-source explicit Overture heights, 108/167 (64.67%) were within 5 m and 137/167 (82.04%) within 10 m; median p95 difference +1.906 m, median absolute difference 3.056 m, with extremes from -121.716 m to +95.428 m. The initial unresolved run had 106/168 within 5 m and median +2.024 m, so overlap resolution removed duplicate assignments and slightly improved the comparison, but did not make candidate heights production-ready.

Gateway Arch: 31/32 building parts had at least 20 ground-referenced returns; 21/31 were within 5 m and 26/31 within 10 m of Overture part heights. Four parts produced near-ground p95 candidate heights despite source heights of 82.5 m or 122.5 m; one part had no candidate support. This demonstrates that LAS class 1 (unclassified) inside a footprint does not reliably identify roof/spire surfaces. Overture heights are not ground truth and the point-cloud candidate method remains experimental. Full per-feature results and source tile checksums are retained in the CI artifact; compact metrics are committed in `research/results/usgs-2017-footprint-roof-candidate-overlap-resolved-summary.json`.


## Targeted NGS control point-cloud inspection setup

A targeted inspector, `scripts/research/inspect_ngs_control_lidar.py`, now uses the successful NCAT EPSG:6344 coordinates and original NGS datasheet metadata to select only the source tiles intersecting a 20 m search radius. It verifies source byte counts, SHA-256, LAS 1.4 point format 6, point counts, and EPSG:6344 + EPSG:5703 before accumulating class/return/z summaries. For JC0188 it compares nearby returns with the 136.310 m NAVD 88 benchmark height at 0.10/0.25/0.50/1.00 m tolerances; for the two spires it reports nearest/highest return offsets and z ranges without claiming a vertical reference.

The current four-tile AOI inventory covers JC0188 (tile 7448_4278) and JC1598 (tile 7433_4278). JC1590 is 53 m west of the western edge of tile 7433_4277 and has no intersecting tile in the current inventory; it is explicitly reported as uncovered rather than extrapolated. A separate adjacent-tile inventory would be required to inspect that landmark. The new workflow is opt-in via `[refresh-ngs-control-lidar]`; raw LAZ data and point records remain temporary.


## MSDIS imagery source and QA findings — 2026-12-28

### Source, license, and acquisition date

The Missouri Statewide Aerial Imagery Collection is distributed by the Missouri Spatial Data Information Service (MSDIS). The AWS Registry of Open Data entry explicitly lists CC BY 4.0 for Missouri aerial imagery distributed by MSDIS and gives the collection citation. The statewide product is six-inch (0.15 m pixel size/GSD) leaf-off imagery. The dynamic ImageServer advertises EPSG:26915 (NAD83 / UTM zone 15N); the cached service's finest advertised LOD is approximately 0.298 m/pixel, so use the dynamic service for a controlled full-resolution AOI export.

Sources:
- AWS Registry of Open Data license and attribution: https://registry.opendata.aws/mo-gis-imagery/ (CC BY 4.0).
- MSDIS dynamic ImageServer metadata: https://stateimagery.msdis.missouri.edu/arcgis/rest/services/Missouri_6inch_Statewide_2023_2024_Dynamic/ImageServer .
- MSDIS cached ImageServer metadata: https://stateimagery.msdis.missouri.edu/arcgis/rest/services/Missouri_6inch_Statewide_2023_2024_Cached/ImageServer .
- Missouri DNR imagery program summary: https://dnr.mo.gov/land-geology/what-were-doing/imagery-light-detection-ranging-lidar .

The county-level acquisition date is now confirmed for the Arch/downtown AOI as **2024-02-23**. The temporary metadata archive was checksum-verified (130,758,820 bytes; SHA-256 5712f9e4afc49cf70f1e6090126c6d81739012b17b9bf3a8111d4c7e68f2be0c). Its WGS84 seamline shapefile contains 4,192 polygons and its DBF contains 4,192 matching records. Two seamline polygons intersect the AOI:
- Record 2135: SDATE/EDATE 02/23/2024 13:27.
- Record 2136: SDATE/EDATE 02/23/2024 13:28; the approximate Arch locator lies inside this polygon.

The source DBF does not specify the timestamp timezone, so do not label these times UTC or local. The AOI-specific seamline evidence overrides the broad service-level description that says northern Missouri was acquired in 2023; for this downtown AOI the actual acquisition date is 2024-02-23.

### Horizontal accuracy evidence and caveats

The 2024 Missouri NSSDA accuracy workbook (workbook date 2025-04-04) contains 60 checkpoint residuals. Independent recomputation gives:
- RMSE components 0.1393 m and 0.2786 m (worksheet headers V(E) and V(N)).
- Radial RMSE 0.3114 m.
- NSSDA 95% horizontal accuracy 0.5390 m (using the 1.7308 factor).

The workbook criteria are 0.300 m for each RMSE component, 0.424 m for radial RMSE, and 0.734 m for 95% horizontal accuracy; the recomputed statewide values meet these criteria. However, the workbook's coordinate columns appear reversed: values under the E heading are northing-scale (~4.0–4.4 million m), while values under N are easting-scale (~365,000–840,000 m). Radial metrics are invariant to that swap; axis-specific RMSE labels require source clarification.

The only checkpoint note labelled 'St Louis' is CKP51. Its radial residual is 0.066 m, but it is not explicitly identified as St. Louis City and is approximately 25.87 km from the Arch under the plausible UTM axis swap. It is not a downtown-local control point. Therefore 0.539 m is statewide accuracy context, not an Arch-specific accuracy guarantee.

### Use, coordinate operation, and limitations

The imagery is a suitable candidate for independent visual comparison of selected OSM/Overture footprints against visible low-relief/ground-level building edges, and for detecting gross offsets, omissions, duplicate polygons, or major shape mismatches. It is not a survey control dataset. The 0.15 m pixel size is GSD, not positional accuracy. Orthophoto roof edges may be displaced by building height and camera geometry, so ground-level features are preferred. Do not infer 3D heights from 2D imagery.

The imagery service uses EPSG:26915, while the project coordinate contract is EPSG:6344. They are not interchangeable. A local pyproj 3.7.2 TransformerGroup probe reports best_available=False because us_noaa_nadcon5_nad83_1986_nad83_harn_conus.tif is not installed; the remaining available operation is reported as 1 m accuracy, and a ballpark fallback is also offered. Neither is accepted. Use the official NOAA NGS NCAT service, which uses NADCON 5.0 and supplies local transformation error estimates, or install/verify the required grid before exporting imagery. NCAT documentation: https://geodesy.noaa.gov/web_services/ncat/ . NADCON 5.0 documentation: https://geodesy.noaa.gov/NADCON5/index.shtml .

A separate City of St. Louis STL_ORTHO2024 MapServer was discovered, but its item metadata leaves accessInformation and licenseInfo blank. It remains excluded pending clarification of terms.

### Reproducible inspection

The standard-library inspector scripts/research/inspect_msdis_ortho_metadata.py runs on explicit main-branch commits with title token [refresh-msdis-imagery]. It downloads only the 130.8 MB metadata archive to a temporary directory, verifies byte count and SHA-256, inventories the 16 archive members, parses statewide FGDC XML, the accuracy-assessment workbook, tile-index/seamline DBF and projection files, recomputes NSSDA horizontal accuracy, and spatially intersects WGS84 seamline polygons with the Arch/downtown AOI. It deletes the raw archive and does not download the 2.66 GB city imagery archive or any imagery pixels. Synthetic ZIP/XML/XLSX/DBF/shapefile regression tests run in routine CI.

Machine-readable results: research/results/missouri-2023-2024-imagery-qa-source.json. The live source workflow was run on 2026-12-28 (run 52306813923, artifact 18054292579, artifact SHA-256 3e795670d77be2f160f00bcf75a7812217a0b5a4656688aa134c01e286b7f2eb).

**Next experiment:** perform the EPSG:6344-to-EPSG:26915 transformation through official NGS NCAT or a verified NADCON5 grid, record its local error, then export a small controlled AOI from the MSDIS dynamic ImageServer. Compare a stratified sample of ground-level footprint edges and report descriptive offsets only; do not claim downtown-local RMSE without surveyed control.


### Controlled Arch-area ImageServer export procedure

Two temporary 512 m × 512 m samples are centered on NGS marks JC0188 (Arch headwall) and JC1598 (Old Courthouse dome) solely as repeatable export locators; neither is the game world origin, and JC1598 is not a local imagery accuracy control. The parameterized script scripts/research/export_msdis_qa_sample.py converts each sample's four EPSG:6344 corners to EPSG:6318 geographic coordinates using a verified inverse UTM operation, then requests NAD83(2011)-to-NAD83(1986)/UTM15 transformations from NOAA NGS NCAT. It records all four corner and center NCAT responses and local error estimates before forming the EPSG:26915 image bbox.

The script queries the dynamic ImageServer metadata, queries the ImageServer identify endpoint at the sample center and four corners to verify high-resolution primary tile coverage, respects the service's maximum image dimensions, requests an RGB JPEG at approximately 0.15 m GSD, writes a world file and EPSG:26915 projection sidecar from the returned extent, verifies JPEG magic and a 100 MB size cap, and records the image checksum and georeferencing. The source imagery is RGBN; JPEG is intentionally RGB-only so NIR is not mislabeled as alpha. The research-only dependency pyproj==3.8.0 is pinned separately in requirements-research-projection.txt. The opt-in workflow runs this only for explicit main-branch [refresh-msdis-imagery] commits. Image and report are CI artifacts, not committed game assets.


### First live sample outcome

Main-branch workflow run 52309899120 successfully transformed the 512 m square around JC0188 through five NCAT points and exported a 3,414 × 3,414 RGB JPEG. The maximum NCAT local horizontal error estimate was 0.03031 m. The returned EPSG:26915 extent and 0.149973 m pixel size were used to write the .jgw world file and .prj sidecar; pyproj independently read the sidecar as EPSG:26915.

ImageServer identify checks at SW, SE, NE, NW, and center all found Category 1 primary imagery with 0.15 m LowPS/HighPS. SW/SE resolve to primary tile 7440_42773 (OBJECTID 52748); NE/NW/center resolve to 7440_42788 (OBJECTID 52749). The service uses default mosaic method Northwest and operator First; the export preserves that behavior across the tile boundary. The source seamline identifies the imagery as RGBN, so the visual JPEG deliberately contains RGB only. A prior TIFF export tagged the fourth NIR band as alpha and was superseded.

The final JPEG is 3,064,511 bytes, SHA-256 e8e24d7d7b5f33167f90d7f923656e0a0c458a7dcc7545ba97da8f46c52a11d9. It was visually inspected and clearly shows the Gateway Arch and riverfront without an obvious missing-data border or tile seam at thumbnail scale. This is a visual QA reference, not a local survey control or a positional accuracy test. The complete result, NCAT estimates, primary tile IDs, and artifact provenance are in research/results/missouri-2023-2024-imagery-qa-source.json. No image or sidecar is committed.


### Old Courthouse downtown sample outcome

The same opt-in workflow exported a second 512 m square centered on NGS mark JC1598 (the Old Courthouse dome; third-order horizontal locator only). The resulting RGB JPEG is 3,414 × 3,414 pixels at 0.149973 m/pixel. Its EPSG:26915 .jgw/.prj sidecars were independently validated. The maximum NCAT local horizontal error estimate across the four corners and center was 0.03064 m.

All five ImageServer identify points found Category 1 primary imagery at 0.15 m LowPS/HighPS. SW/SE resolve to tile 7440_42773 (OBJECTID 52748); NE/NW/center resolve to tile 7440_42788 (OBJECTID 52749). The image visually shows dense downtown rooftops, streets, and parking structures; no obvious missing-data border or tile seam was observed at thumbnail scale. It is suitable for qualitative footprint overlay review, but not a local survey control or a positional accuracy test. The JC1598 horizontal position is third-order and used only as a locator.

The JPEG is 3,393,193 bytes, SHA-256 6fa5246a2e5fb608439cf2f8d00bffbd773e0ae0f42511cc0809f15ec05c2f19. Workflow run 52311668765, artifact 18057925325, artifact SHA-256 fc8c09431c3c5be539c1e8305c927afb30261c037ac25a35d0d7e550d4b8e26f. No imagery or sidecars are committed.


### Qualitative OSM/Overture overlay against the two MSDIS samples

The two 512 m samples are suitable for a first qualitative cross-check of visible building forms. The parameterized inspector scripts/research/inspect_msdis_footprint_alignment.py loads the sample reports and world files, verifies each source image SHA-256, pixel size, EPSG:26915 georeferencing, and image extent, reads per-feature GeoJSON/WKB geometry from the pinned Overture AOI artifact generated in the same workflow, validates its release/schema/AOI, and fetches current OSM building geometry from Overpass. It then draws the OSM outlines in cyan and Overture outlines in magenta over the orthophoto. It records source versions, OSM timestamp, counts, source-ID gaps, coordinate-operation details, and output checksums. The overlays are temporary CI artifacts.

The current WGS84-to-EPSG:26915 operation reports 4 m accuracy. OSM positional accuracy is not established by this workflow; the statewide orthophoto NSSDA result (0.539 m at 95%) has no downtown-local checkpoint. Roof-edge displacement and Overture's shared OSM provenance are additional limitations. Accordingly, visual inspection can identify missing buildings or gross shape/orientation errors, but it cannot support sub-metre offset claims, independent accuracy statistics, or building-height inference. No geometry is promoted to runtime truth by this experiment.


### First live footprint-overlay attempt — 2026-12-28

Main-branch workflow run 52315336318 successfully refreshed the pinned Overture AOI artifact (including serialized per-feature geometry) and re-exported both 512 m MSDIS samples. The overlay step then failed before drawing or uploading any overlay because the installed Shapely 2.2 stack deprecated and changed the legacy shapely.ops.transform path used by the inspector. The traceback showed the legacy adapter passing a callback where Shapely's new vectorized coordinate-sequence API expected geometry. No overlay image or overlay summary was produced, and no footprint-alignment findings are claimed from this run.

The correction replaces the legacy operation with Shapely's supported shapely.transform(geometry, transformer.transform, interleaved=False) API and adds a synthetic regression test using an XY coordinate transformer. The live overlay must be rerun after this fix is merged; the successful imagery and Overture source steps from the failed run are not treated as overlay validation.


### Second live footprint-overlay attempt — 2026-12-28

Main-branch workflow run 52316074906 successfully refreshed the pinned Overture geometry artifact, exported both 512 m MSDIS samples, and passed the earlier Shapely coordinate-transformation point. The overlay then stopped with a NameError because the layer builder still called the removed raw-record decoder instead of using the already decoded geometry stored in each validated Overture record. No overlay image or overlay summary was produced, and no footprint-alignment findings are claimed from this run.

PR #80 now reads the predecoded geometry directly from the validated record and adds an isolated regression test for source-layer construction; that PR and its full CI passed. The live overlay must be rerun after this fix is merged.


### Successful live orthophoto footprint overlay — 2026-12-28

The first corrected main-branch refresh completed all source and overlay steps successfully. Workflow run 52316904655 (run #182, commit 36eae467e10ef1ae28c582076f577be64f82b453) refreshed the pinned Overture 2026-12-16.0 AOI artifact, exported both 512 m MSDIS samples, fetched current OSM building/building-part geometry, validated the georeferencing, and generated both overlays. Artifact ID 18057804679, archive SHA-256 578bb2939d379b390e24e4742c381a823d20bb856ac5900dbc2dd49a1c8dd345, retained until 2027-01-27.

- Arch sample: 11 OSM parent building geometries and 11 Overture building geometries intersect the sample.
- Old Courthouse sample: 76 OSM parent building geometries and 75 Overture building geometries intersect the sample.
- Both images are 3,414 × 3,414 RGB JPEGs. The live OSM snapshot timestamp was 2026-12-28T14:35:51Z; the pinned Overture artifact was generated at 2026-12-28T14:37:28.964580Z and reports release 2026-12-16.0/schema v2.1.0.
- Manual visual review of both full-resolution overlays found close general agreement between cyan OSM and magenta Overture outlines. No obvious gross shape/orientation mismatch, missing-data border, or tile seam was observed at overview scale. This is not a feature-by-feature survey review and cannot establish local positional accuracy.

The report repeats two source-record coverage gaps from the earlier AOI-wide reconciliation: OSM parent way 1349287640 is absent from Overture parent-building source records; OSM building-part way 481119267 is absent from Overture building-part source records. The initial overlay report does not include enough per-object detail to determine whether either gap intersects the samples, whether the object was created/edited after the Overture release cutoff, or whether another Overture feature spatially represents it. The follow-up source-provenance audit in scripts/research/inspect_msdis_footprint_alignment.py uses the same already-required OSM query and the same pinned Overture artifact to report current OSM tags/version/timestamp, WGS84 bounds, descriptive projected bounds/area, the four Overture features without OSM sources, and the current OSM tag/version records for all 32 Gateway Arch building parts. It does not make a second Overture query and does not treat the coordinate operation's 4 m provider estimate as positional accuracy.

### Gateway Arch low-return part anomalies — interpretation guardrail

The overlap-resolved class-1 experiment found four of the 32 Arch building parts with p95 candidate heights below 1 m despite Overture source heights of 82.5 m or 122.5 m. The affected parts are:
- 3dfffb16-d7f9-3774-b44d-e0561ba75bfa / OSM way 1419494404: height 82.5 m, min_height 41.25 m, 32 candidate returns, 17 positive above-ground samples, p95 0.077 m.
- a2e53bc7-64b2-3632-8d3b-dc68842d8293 / OSM way 1419494403: height 122.5 m, min_height 102.5 m, 52 candidate returns, 31 positive samples, p95 0.784 m.
- b37e6fa0-bc62-3f3f-8983-01a6a58e4700 / OSM way 1419494409: height 82.5 m, roof:height 82.5 m, 40 candidate returns, 21 positive samples, p95 0.045 m.
- fb9fc1db-df95-3f9d-8a9e-d3a74b282ec9 / OSM way 1419494410: height 122.5 m, min_height 82.5 m, roof:height 40 m, 38 candidate returns, 17 positive samples, p95 0.243 m.

All four polygons lie around the north end of the Arch's plan-view structure. Three explicitly have non-zero min_height; the fourth has roof:height equal to its full height. This is a strong warning that the 2D plan polygons represent vertically elevated structural segments and that the generic footprint-constrained roof heuristic can capture ground/vegetation below them instead of the structure. It is not yet a definitive physical diagnosis: current OSM tags/versions, actual point distributions, the Arch's unusual metal surface, and source geometry still need inspection. Do not repair these values by inventing height offsets or treating the p95 candidate as the structure's elevation. Treat the Gateway Arch as a bespoke landmark with separately validated 3D geometry, not an ordinary building roof extraction case.



### Live OSM/Overture source-gap and Gateway Arch provenance findings — 2026-12-28

The first live source-provenance report was generated by workflow run 52319037105 (run #188, commit c6fabd117e3e585f190d164b181812eca642c678). Artifact 18060475951, SHA-256 497574cad0284ae96328f7b0f0777da7fa0206c6486baaae22b696ae3263fab4. The current OSM snapshot is 2026-12-28T14:49:13Z; the pinned Overture release remains 2026-12-16.0/schema v2.1.0, with its AOI artifact generated at 2026-12-28T14:49:48Z.

**Unmatched OSM parent building:** way 1349287640 is a valid polygon tagged building=residential and building:levels=2. Its last edit was 2025-01-18T20:23:54Z (version 3), well before the Overture 2026-12-16.0 release. Its projected bbox is 744792.105–744862.417 E, 4279112.997–4279167.663 N and its descriptive projected area is 2,011.803 m². Its bbox intersects the Old Courthouse sample, not the Arch sample.

**Unmatched OSM building part:** way 481119267 is named Hilton St. Louis at the Ballpark West Tower, tagged building:part=yes, height=69, building:levels=22. Its last edit was 2024-11-02T02:55:19Z (version 2), also well before the Overture release. Its projected bbox is 744459.234–744496.980 E, 4278904.585–4278944.396 N and its descriptive projected area is 903.264 m². Its bbox intersects the Old Courthouse sample, not the Arch sample.

Both unmatched objects are therefore not explained by OSM edits newer than the pinned Overture release. The Old Courthouse overlay contains 76 OSM parent building geometries and 75 Overture parent building geometries, consistent with the single unmatched parent object. The four Overture features without OSM sources are all outside both 512 m sample bboxes. These are source-record findings and bbox intersections, not yet proof that no differently sourced Overture polygon represents either physical object. PR #87 adds nearest-feature IoU/area/distance/Hausdorff comparisons to resolve that question.

**Gateway Arch parts:** all 32 Overture building_part source records still match the current OSM object version and timestamp exactly (zero version mismatches). The four low-return anomalies are current, not stale:
- way 1419494404 version 2: building:part=yes, height=82.5, min_height=41.25, roof:shape=flat.
- way 1419494403 version 2: building:part=yes, height=122.5, min_height=102.5, roof:shape=flat.
- way 1419494409 version 1: building:part=yes, height=82.5, roof:height=82.5, roof:shape=skillion.
- way 1419494410 version 1: building:part=yes, height=122.5, min_height=82.5, roof:height=40, roof:shape=skillion.

The low-return observations are not due to outdated Overture source versions. The parts' non-zero vertical offsets and overlapping plan projections make a generic ground-footprint roof estimator inappropriate for this landmark. The Gateway Arch remains excluded from generic building-height derivation and must be treated as a bespoke hero landmark with its own validated geometry pipeline.


### Nearest same-collection geometry candidates — 2026-12-28

The first live nearest-candidate refresh (workflow 52320821687 / run #204, commit 4980844aac950be7a014559d8d6fd047bf05a262; artifact 18059398850, SHA-256 993ae92b3e87e414ed04916416fbdd1e44fec27500ab7f7d6f71ac43e18561bc) produced these results:

- **OSM parent way 1349287640:** best Overture parent candidate is feature a7597c4d-d632-4c88-86df-239dd7c99a22, sourced from OSM way 313319770@12, with Overture height 87 m. The geometries have IoU 0.614812 and intersection area 1,236.880 m²; the Overture candidate area is 61.48% of the OSM polygon. Their centroids are 4.674 m apart and Hausdorff distance is 18.889 m. This is substantial partial overlap, not an exact duplicate. The candidate's 87 m height conflicts semantically with the unmatched OSM polygon's building=residential / two-level tags. It may be an overlapping/merged footprint or a distinct neighboring structure; do not reconcile automatically.
- **OSM building-part way 481119267:** the nearest Overture building_part feature is 772f59a4-512f-3d45-958d-4217b30e561e, sourced from OSM way 307094662@3. It has no intersection with the missing part geometry and is 51.225 m away; centroid distance is 86.020 m and Hausdorff distance is 89.317 m. There is no same-collection Overture part candidate representing the Hilton West Tower part.

The 4 m WGS84-to-EPSG:26915 operation estimate makes small separations unsuitable as accuracy claims. IoU and area overlap are more useful for screening, but these are still source-geometry diagnostics, not independent survey validation. The next refinement compares each unmatched OSM object against both Overture collections and includes current OSM tags/versions for candidate source records. This is necessary because an OSM building part may be represented by an Overture parent building feature even when absent from the building_part collection.


### Cross-collection representation audit — 2026-12-28

The cross-collection report was generated by workflow run 52321799941 / run #206 (commit c5fcabf8b9d8461ed90bf247fec41a4d5aa032ef). Artifact 18059059362, SHA-256 035616b3f558ed7243dd0cbb2a73ad096907b367b328c4c37c0e1afd799a9220.

**Parent way 1349287640:** the best Overture parent feature remains a7597c4d-d632-4c88-86df-239dd7c99a22, sourced from current OSM way 313319770@12. Its tags are building=residential, height=87 m, building:levels=28, building:material=glass, layer=1; its current OSM version/timestamp match the Overture source record. The Overture polygon is completely contained within the unmatched OSM two-level residential polygon: 1,236.880 m² intersection, IoU 0.614812, area ratio 0.614812, centroid separation 4.674 m, Hausdorff distance 18.889 m. This is a nested/overlapping footprint, not an exact duplicate. The Overture parent geometry covers only about 61.5% of the larger OSM polygon. No Overture building_part candidate overlaps the larger OSM polygon (nearest part is 29.920 m away). The two OSM objects have materially different height/level semantics; they may describe overlapping vertical components, a tower over a podium, or distinct structures in one complex. Preserve both source records and do not auto-deduplicate or replace the larger two-level footprint with the smaller 87 m tower geometry. Building relation/part semantics require additional investigation before production conflation.

**Hilton West Tower part way 481119267:** the nearest Overture building_part is way 307094662@3, explicitly tagged Hilton St. Louis at the Ballpark East Tower, height 85 m / 25 levels. It is 51.225 m away with no overlap, so it is not the West Tower. The nearest Overture parent is feature 85cd18a8-a551-4230-8edd-fdb02e78d52c, sourced from way 108704211@8, tagged name=Hilton St. Louis at the Ballpark / building=hotel. This parent feature has Overture height 8.2349 m and hasParts=true. It intersects the missing West Tower part by 704.273 m² (IoU 0.101561); that intersection covers about 78.0% of the West Tower part's 903.264 m² plan area, but the parent polygon is 7.46 times larger and its height does not represent the 69 m / 22-level West Tower. A second parent candidate, way 481119266@3, is explicitly an amenity=parking building and is not the tower. Therefore the West Tower is not present as a distinct Overture building_part feature; the broad hotel parent is only a coarse plan-footprint representation and must not supply the tower's height. OSM's named 69 m part is the more specific candidate, subject to normal ODbL attribution and geometry QA.

**Data-model consequence:** retain OSM as the primary source for building/part coverage and Overture as a secondary source for geometry/semantics and cross-checking. Preserve feature-level source IDs and vertical attributes (height, min_height, roof:height, layer, building:part). Do not merge overlapping polygons solely because their centroids or footprints overlap; distinguish parent/podium/tower/part relationships where supported. Overture's source-record coverage is not exhaustive even for pre-release OSM features, and a parent footprint is not a substitute for missing vertical-part geometry.


### Focused OSM parent-relation audit procedure

To resolve the nested residential/tower and Hilton parent/part topology, scripts/research/inspect_msdis_footprint_alignment.py now issues a second, narrowly scoped Overpass query for six known OSM ways: 1349287640, 313319770, 481119267, 108704211, 307094662, and 481119266. The query retrieves only those ways and their explicit parent relations, then records relation IDs, versions, timestamps, tags, member IDs, and member roles. This distinguishes explicit OSM relation membership from mere geometric containment; the two must not be conflated. The relation query fails soft with an explicit error record if Overpass is unavailable, so the orthophoto overlay and source-provenance report remain usable. Synthetic query/relationship/error tests run in the isolated imagery CI environment. The next opt-in live refresh will populate the relation results.


### OSM relation query timeout and optimization

The first live relation-audit attempt (workflow run 52323448100 / run #212, commit 0b4ec36fa8b1174427fe57feb5158294ea8b9d35) completed the orthophoto and provenance steps but the focused Overpass request returned HTTP 504 from all configured endpoints. The audit correctly recorded querySucceeded=false and did not fail the imagery pipeline.

The follow-up changes the focused query to return relation metadata and member references only (no member geometry), with a 30-second Overpass timeout. It reuses the already-fetched current OSM way versions/tags from the main AOI query rather than fetching the six ways again. The report still distinguishes explicit relation membership from geometric containment and retains fail-soft behavior. The next opt-in live refresh will determine whether this smaller request can retrieve the parent relations reliably.


### 2026-12-28 — NGS, union coverage, Arch design, and imagery QA

The same-type union-coverage audit establishes 61.481% Overture parent coverage for OSM way 1349287640 and 99.998% Overture parent-building union coverage for Hilton West Tower part way 481119267 despite 0% Overture BuildingPart coverage. The latter is a vertical segmentation gap, not missing planimetric parent coverage. The hotel parent's 8.235 m height is not a proxy for the West Tower's 69 m height. Compact result: `research/results/osm-overture-unmatched-source-audit-2026-12-28.json`.

The NOAA NGS 5 km search returned 61 valid marks and six adjusted NAD83(2011) marks with 95% horizontal network accuracy estimates of 0.91–1.48 cm. Three Missouri disks (AA8572, AA8573, AA8574) have good recorded condition and 2011 recovery notes; DF7917 is in Illinois and was last recovered in 2002. None is accepted as an orthophoto checkpoint until the mark or recovery ties are positively identified. Compact inventory: `research/results/ngs-control-5km-summary.json`.

The 2024-02-23 MSDIS imagery overlays were exported successfully (workflow run 52323448100, artifact 18062602018). The Arch sample contains 11 OSM and 11 Overture footprints; the Old Courthouse sample contains 76 OSM and 75 Overture footprints. Overview visual review shows no obvious gross footprint mismatch. This remains qualitative: the WGS84-to-EPSG:26915 operation reports 4 m accuracy and no downtown-local surveyed checkpoint exists. The focused Overpass parent-relation query failed with HTTP 504, so no relation membership was established. The exact result and image checksums are recorded in `research/results/msdis-footprint-overlay-qa-2026-12-28.json`.

The Gateway Arch design reference records NPS dimensions and cross-section plus Osserman's published flattened/weighted-catenary centroid equation and linear area taper. It supports a dedicated research-only parametric mesh, not an as-built reconstruction. Keep the Arch out of generic building-height derivation. See `research/results/gateway-arch-design-reference-summary.json`.


### NGS control orthophoto export workflow correction — 2026-12-28

The main-branch NGS 5 km inventory refresh (workflow run 52325361708, commit dd1f6d5972bfd0f9b241cbb169a3b0cbbad93030) completed the extended control inventory, source validation, and 5 km mark selection. Its four 256 m image exports did not run: the isolated projection dependency setup was conditioned on [refresh-msdis-imagery] but the new export step was conditioned on [refresh-ngs-control-imagery]. The job therefore skipped creation of .venv-projection and failed when the NGS image export attempted to invoke it. No control-point imagery was generated by this run.

The workflow correction adds [refresh-ngs-control-imagery] to the projection dependency setup condition. The same change replaces the outdated Kumi Overpass endpoint with the current Private.coffee endpoint. After merge, a new main-branch commit carrying [refresh-ngs-control-imagery] will rerun the four sample exports. The export code uses the pinned pyproj 3.8.0 environment and NOAA NGS NCAT for the EPSG:6344-to-EPSG:26915 transformation; no local 1 m/ballpark fallback is accepted.


### Hilton West Tower union-coverage clarification

The 77.97% figure is the intersection coverage from the named Hilton hotel parent polygon alone. The 99.998% figure is the union of two Overture parent polygons: the Hilton hotel parent (704.273 m², 77.97% of the part) plus an adjacent parking parent (198.971 m², 22.028% of the part). This union almost completely covers the West Tower's 2D plan footprint, but it does not create a dedicated 69 m building_part feature. The parking polygon is not the West Tower, and the hotel parent's 8.2349 m height is not a valid proxy for it. Thus the remaining gap is vertical segmentation/semantics, not a missing 2D plan footprint. Preserve the exact distinction in future coverage metrics.


### NGS control imagery first live export — 2026-12-28

Workflow run 52327521309 (main commit 970e06efec1f481cb644891450996b53bcb07de6) successfully exported three Missouri control samples from the MSDIS dynamic ImageServer at approximately 0.14997 m/pixel:

| Mark | JPEG bytes | SHA-256 | NCAT local horizontal transformation error |
|---|---:|---|---:|
| AA8572 | 1,005,035 | d40ec734e9690c9bcb6a42da296804975db7fea3bccb7934aa9d608c7f89c14d | 0.02967 m |
| AA8573 | 864,987 | f6e29905daf4756a765bfa185b76153eef5d0b04189ea96f29590fe7e46c847c | 0.03427 m |
| AA8574 | 1,043,657 | 0146d34f27d94d8d216b71bec82e2cd0f65427162fd35977bd17d94c31e091ad | 0.02822 m |

These NCAT values are local coordinate-operation error estimates, not the NGS mark's published network accuracy and not orthophoto positional accuracy. The three JPEGs were created in the runner but were not uploaded because the fourth sample caused the batch to fail before the artifact step.

The fourth mark, DF7917, is in Illinois and has no 15 cm primary imagery catalog item at any of its four sample corners or center in the Missouri MSDIS ImageServer. This is expected service coverage limitation, not a coordinate-transform failure. The follow-up changes the exporter to:
- export a sample when its center has confirmed 15 cm primary imagery, even if some corners are uncovered (recording partial coverage);
- emit a structured JSON report with coverageStatus=unavailable and no JPEG when the center has no imagery;
- continue the batch so successful Missouri samples and the Illinois no-coverage report are preserved together.

The Missouri statewide orthophoto NSSDA 95% horizontal accuracy context is 0.539 m. It is not a local sample accuracy guarantee and is not applicable to the Illinois mark. These images are for visual/contextual identification only; they cannot validate centimeter-level NGS coordinates. The three NGS marks are outside the currently approved 2017 LiDAR tile inventory, so no LiDAR cross-check is available at these locations.
