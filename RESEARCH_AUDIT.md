# Stage 0 Research Audit

**Research snapshot:** 2026-12-27  
**Status:** Preliminary desk audit; not a substitute for source-file inspection, local data extraction, legal review, or Stage 1 measurements.  
**Scope:** source availability, coordinate reference systems, streaming options, hosting constraints, and engineering risks.

## Executive findings

1. **A promising St. Louis lidar source exists.** The Missouri Spatial Data Information Service (MSDIS) exposes the 2017 MO St. Louis lidar project. Its ImageServer describes a QL2 collection with nominal pulse spacing 0.71 m, a 1 m bare-earth DEM, classified LAS 1.4 point clouds, intensity rasters, and hydro-flattened breaklines. The survey report specifies NAD83(2011), UTM zone 15, NAVD88/GEOID12B, and metres.
2. **There is a coordinate-reference metadata conflict to resolve.** The survey report says NAD83(2011) / UTM 15N (EPSG:6344), while the ArcGIS ImageServer's exposed spatial-reference identifier is WKID/EPSG:26915 (NAD83 / UTM 15N). These are not identical datum realizations. Before baking, inspect original LAS/DEM metadata and control points, establish the actual source CRS, and document any transformation. Do not silently relabel the service as EPSG:6344 or EPSG:26915.
3. **The city also appears in older regional lidar holdings.** A USGS publication documents a 2012 lidar point cloud view of the Gateway Arch and St. Louis; a Missouri Grand Counties project included St. Louis City and County. OpenTopography lists a MO StLouis 2012 collection with 2.10 points/m² over 1,572 km² and NAVD88/Geoid03. It is an older fallback/independent comparison, not the preferred default until access, licensing, and source metadata are checked.
4. **Municipal open data can supplement, not replace, core geometry sources.** The City public-data page lists current parcels, blocks, and strategic land use. The County GIS portal offers an all-data catalog and REST services. Building footprints and roads should be reconciled primarily from OSM/Overture and checked against available local authoritative layers.
5. **The streaming decision remains open.** OGC 3D Tiles 1.1 is purpose-built for hierarchical streaming of large geospatial 3D content and uses glTF tile content. A custom format may be smaller/simpler for this particular city, so both remain benchmark candidates.
6. **Hosting constraints affect tile packaging.** Cloudflare Pages Free allows 20,000 files per site and 25 MiB per asset. GitHub Pages publishes sites up to 1 GB with a soft 100 GB/month bandwidth limit. Avoid designs that produce thousands of tiny files or rely on GitHub Pages as an unlimited data CDN.
7. **Overture releases must be pinned.** Overture data is cloud-native Parquet partitioned by theme/type. Its December 16, 2026 release notes include a schema/data-layout change to the bbox struct field order. The pipeline must pin release/schema versions and access fields by name rather than relying on positional ordering.
8. **Three.js GPU cleanup is a correctness requirement.** Geometries, materials, and textures require explicit disposal; renderer statistics can help detect resource growth and track draw calls/triangles.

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
- The ImageServer exposes WKID 26915 and a 1 m pixel size. This conflicts with the report's NAD83(2011) description. Resolve against original product metadata and LAS headers before coordinate transforms.
- The ImageServer's published extent is approximately 686,493–763,423 m east and 4,244,140–4,315,942 m north in its advertised spatial reference. It is a useful index, not proof that every AOI has valid source returns or complete coverage.

**Older 2012 collection**
- [USGS 3DEP publication](https://pubs.usgs.gov/circ/1399/) includes a St. Louis/Gateway Arch lidar point-cloud example and describes a multi-agency collection.
- [OpenTopography catalog](https://portal.opentopography.org/dataCatalog?group=usgs) lists MO StLouis 2012 at about 2.10 points/m² over 1,572 km², surveyed Jan 29–Feb 1, 2012, with NAVD88/Geoid03 and EPSG:3857 horizontal coordinates in that catalog record.
- [Missouri lidar quality presentation](https://mgisac.org/wp-content/uploads/2011/01/MGISAC_MO-LIDAR.pdf) reports St. Louis County 2012 checkpoint results; this is useful historical context but does not replace checking the exact city AOI and source metadata.
- Because this source uses a different vertical geoid model and may use different horizontal coordinates, it must be processed as a separate source, not merged by assuming identical heights.

**Stage 1 data decision:** start by requesting the smallest available 2017 QL2 source tiles intersecting the Arch/downtown test polygon. Use the 2012 collection only as an independent comparison or gap fallback after checking access and terms. Query USGS 3DEP WESM/LidarExplorer for the exact polygon; coverage metadata is updated frequently.

### Vector and municipal sources

- OpenStreetMap is ODbL-licensed. Attribution is required, and adapted database redistribution can trigger share-alike obligations. Perform a source-specific license review before publishing derived data; keep provenance and a clear separation of source-derived and original/independent assets.
- Overture publishes cloud-native Parquet by theme/type and exposes versioned releases. Pin a specific release and schema. The 2026-12-16 release notes document a bbox field-order change; parse named fields, not ordinal positions.
- City of St. Louis public downloads currently list parcel, block, and strategic land-use GIS datasets. These can support parcel/block validation and context; do not assume they contain authoritative building footprints/heights until the actual schemas are inspected.
- St. Louis County's Geospatial Data Center provides an all-data catalog and REST services. Assess datasets individually for coverage, date, schema, coordinate system, accuracy, license, and reuse rights.
- Municipal tree inventory points are not a complete tree-canopy surface. Treat inventories, canopy rasters, and procedural tree placement as separate evidence classes.

### Coordinate reference system

- EPSG:26915 is NAD83 / UTM zone 15N, metre units.
- EPSG:6344 is NAD83(2011) / UTM zone 15N, metre units.
- The 2017 lidar report's NAD83(2011) wording suggests EPSG:6344 may be the correct horizontal CRS for its delivered coordinates, but the service's WKID 26915 metadata conflicts. Source headers and control points must settle this before adopting a project CRS.
- NAVD88 is not a complete vertical specification by itself. Record the geoid model (for example GEOID12B or GEOID03), units, and transformation for every vertical source.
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

## Known uncertainties / open questions
- Exact 2017 LAS point-cloud tile coverage and availability over the chosen downtown AOI.
- Whether the ArcGIS ImageServer WKID is a legacy/misassigned CRS identifier or whether source delivery has been transformed relative to the survey report.
- Exact vertical model metadata on each raster and LAS product; GEOID12B is stated in the survey report, but each source file must be checked.
- City open-data building-footprint/height layers and their current schemas.
- Current OSM/Overture feature coverage and conflict rates in the AOI.
- Best no-cost durable location for growing baked tiles if Pages limits become restrictive.
- Cloudflare Pages account setup and preview deploy behavior.

## Primary references

- [NPS Gateway Arch dimensions](https://www.nps.gov/jeff/faqs.htm)
- [NPS Gateway Arch fact sheet](https://home.nps.gov/jeff/planyourvisit/gateway-arch-fact-sheet.htm)
- [USGS/MSDIS 2017 lidar ImageServer](https://lidar.msdis.missouri.edu/arcgis/rest/services/MO_StLouis_2017_B17_DEM_UTM/ImageServer)
- [2017 St. Louis lidar survey report](https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/metadata/MO__Saint_Louis_Lidar_2017_B17/MO_StLouis_2017/Reports/StLouis-MSD%20LiDAR%20Survey%20Report.pdf)
- [USGS 3DEP spatial metadata/WESM](https://www.usgs.gov/3d-elevation-program/3dep-spatial-metadata)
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
