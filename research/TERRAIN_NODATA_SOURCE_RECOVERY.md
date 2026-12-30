# Terrain NoData Source Recovery

**Status:** source discovery in progress; no terrain repair or production change is authorized by this document.

## Verified preview defect

The checked-in downtown terrain preview has a single 8-connected NoData component along the eastern raster edge: 38,386 of 278,528 pixels (13.7817%), with no interior components. It spans approximately +718.08 m to +1,026.40 m east of the Gateway Arch anchor and about 2,169 m north-south.

Road preview centerline sampling at no more than 1.98 m spacing found 8,238 in-grid samples on NoData and 123 affected road features. The affected features include ordinary street classes and bridge-related features such as Doctor Martin Luther King Bridge. These are centerline samples, not a buffered road-footprint area calculation.

The mask pattern is an edge coverage region, not a set of scattered interpolation holes. It must not be filled wholesale. Water, dry land, and elevated bridge/tunnel surfaces need distinct treatment.

## Source candidates and constraints

### Preferred: USGS 3DEP products

- USGS 3DEP 1-meter DEMs are project-based and only partially available; 1/3 arc-second DEMs provide nationwide coverage at roughly 10 m. Product availability and source metadata are published through TNMAccess and the 3DEP Work Unit Extent Spatial Metadata (WESM).
- USGS states that 3DEP downloads are free of charge and without use restrictions. Use only source-backed products and retain their original product metadata.
- The 1-meter DEM index is tiled at 10 km by 10 km. A returned tile footprint is not proof that every pixel in the eastern mask has valid bare-earth data; actual downloaded tile values and NoData must be inspected.
- TNMAccess discovery is implemented in `scripts/research/audit_tnm_dem_source_coverage.py`. It queries only metadata for the NoData-region bounding box and does not download or modify DEM data. The workflow uses the same checksum-pinned NADCON5 transform as the road/terrain coordinate contract.

### Illinois State Geological Survey St. Clair DTM 2020 — not approved for reuse

- ISGS publishes an `IL_St_Clair_DTM_2020` ImageServer at 1.5 US survey-foot pixel size, in NAD83(2011) Illinois West State Plane feet and NAVD88 height feet.
- The county 2020 LiDAR/DTM is a plausible geographic coverage candidate for the eastern bank, but ISGS general terms state that most ISGS information is copyrighted, rights may belong to other entities, and reproduction beyond fair use may require permission or a license. No redistribution or persistent extraction is authorized on the evidence currently available.
- Do not use this service to build or distribute project terrain unless item-specific rights are established. This restriction does not prevent using the USGS public-domain products.

### Lower-resolution fallback

- USGS 1/3 arc-second DEMs are nationwide and public domain, but their approximately 10 m spacing is not equivalent to local LiDAR. Do not silently substitute them for detailed street-grade terrain. If needed for a future contextual fallback, keep it separately sourced, lower confidence, and excluded from precision road conformance unless independently validated.

## Required acceptance gates before recovery

1. Confirm the TNMAccess 1-meter product footprints intersect the mask and obtain the product's original metadata.
2. Inspect actual pixel coverage in the NoData-region AOI; identify whether holes correspond to water, no returns, or missing source coverage.
3. Verify horizontal CRS, vertical datum, geoid model, units, resolution, acquisition dates, quality level, and vertical accuracy. Never infer these from a service display name.
4. Transform into EPSG:6344 using the pinned coordinate operation and explicitly convert vertical units/datums only through a documented, validated operation.
5. Preserve water treatment and hydrologic breaklines. Do not infer water elevations from adjacent land.
6. Keep bridge decks, tunnels, and other grade-separated road surfaces independent from ground terrain.
7. Add source provenance, per-pixel coverage/NoData accounting, seam checks, and deterministic output hashes.
8. Only after all gates pass may recovered terrain be compiled into preview or citywide terrain assets.

## Public source references

- USGS 3DEP Spatial Metadata / WESM: https://www.usgs.gov/3d-elevation-program/3dep-spatial-metadata
- TNMAccess API documentation: https://tnmaccess.nationalmap.gov/api/v1/docs
- USGS 3DEP products and services: https://www.usgs.gov/3d-elevation-program/about-3dep-products-services
- USGS TNMAccess products API: https://tnmaccess.nationalmap.gov/api/v1/products
- ISGS St. Clair DTM 2020 service: https://data.isgs.illinois.edu/arcgis/rest/services/Elevation/IL_St_Clair_DTM_2020/ImageServer
- ISGS terms of use: https://isgs.illinois.edu/terms-of-use/

No runtime renderer, terrain asset, road asset, or deployment is changed by this research.


## USGS OPR tile validation (research candidate, 2026-12-30)

- TNMAccess returned 11 OPR products intersecting the mask bbox. Ten small tiles from the `IL_HicksDome_FluorsparDistrict_2019_D19` project were pinned in `research/terrain_opr_tiles_manifest.json` with exact source IDs, URLs, sizes, and SHA-256 checksums. One unrelated 12 GB product was deliberately excluded. The pinned manifest avoids depending on a live catalog query for reproducible builds; the TNMAccess query is still run and recorded.
- All ten source tiles downloaded and passed their pinned size and SHA-256 checks. Combined size: 21,489,688 bytes.
- Raster metadata confirms 2 US-survey-foot grid spacing (0.609601 m), horizontal EPSG:6457 (NAD83(2011) / Illinois West, US survey feet), and vertical EPSG:6360 (NAVD88 height, US survey feet). The compound CRS names GEOID12B. This matches the preview's NAVD88 GEOID12B vertical datum; conversion is only the exact US-survey-foot-to-metre factor 0.30480060960121924.
- Sampling the actual 38,386 missing preview grid centres confirms valid OPR elevation at **all 38,386 (100%)**; zero source NoData and zero uncovered nodes.
- The current OSM snapshot contributes one water polygon, Mississippi River relation 2647103, intersecting 51,317.41 m² (7.6737%) of the NoData-region rectangle. Its rasterized mask classifies 2,645 preview nodes as mapped water. The research candidate fills the other 35,741 nodes from OPR and leaves those 2,645 water nodes NoData for a separate water surface. OSM water mapping is a first-pass mask and requires authoritative hydrography cross-check before production.
- Land-side overlap against the 2017 preview has 20,525 samples: median +0.0373 m, mean +0.0126 m, p95 absolute 0.3512 m, p99 absolute 1.2895 m, RMSE 0.3497 m. Mapped-water overlap has 55,900 samples and median −0.9921 m (p95 absolute 1.0407 m), consistent with different river water levels between acquisition dates; it is not a general land vertical offset.
- One isolated land-side outlier cluster reaches 10.18 m near local east +190 m / north +494 m (approximately −90.18256, 38.62892). OSM context places it at North Overlook in Gateway Arch National Park, within about 2.3 m of a railway tunnel and 7.6 m of a retaining wall. It is outside the NoData fill area and appears to be a local structure/grade-separation surface difference; do not apply a global vertical correction. It remains a local review item.
- The current Missouri OSM corridor IR identifies four bridge corridors intersecting the NoData region (984.41 m total): two Doctor Martin Luther King Bridge carriageway ways, Eads Bridge, and a footway bridge. All are explicitly classified `bridge` with layer 2 or 3; none is ground terrain. Bridge decks remain separate from ground terrain.
- A research-only candidate grid and OSM water mask were generated as CI artifacts. Candidate fill count 35,741; remaining NoData count 2,645. Neither was committed to runtime assets or deployed.

### Remaining gates

1. Cross-check the OSM Mississippi River mask against authoritative public hydrography and the USGS project water/breakline metadata. Do not treat unmapped water as ground.
2. Review the isolated North Overlook residual against the source tile and 2017 preview at finer resolution; quarantine only if a distinct surface is confirmed.
3. Carry the same source/vertical-datum and water/bridge policy into citywide terrain compilation. The small downtown preview result does not replace the pending full citywide terrain-header comparison or citywide coverage proof.
4. Only after those gates pass may the candidate be compiled into preview assets for visual QA. No runtime renderer, production terrain asset, road asset, or deployment has changed.


## Project-specific USGS hydrographic source discovered (2026-12-30)

The OSM water mask is not the best available source for this gap. The OPR tiles belong to USGS work unit `IL_HicksDome_FluorsparDist_3_2019` (work unit 222509), the western work unit (contractor report labelled Block 2 West), which includes St. Clair County. The official project report identifies this work unit as QL2, horizontal EPSG:6457, vertical EPSG:6360 / GEOID12B, with a 2.0-unit DEM ground sample distance (the project report specifies US-survey-foot units). It also states that the project hydro treatment is hydro-flattened.

- Project report: https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/metadata/IL_HicksDome_FluorsparDistrict_2019_D19/USGS_IL_HicksDome_FluorsparDistrict_2019_D19_PRJ_Report.pdf
- Work unit breakline directory: https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/metadata/IL_HicksDome_FluorsparDistrict_2019_D19/IL_HicksDome_FluorsparDist_3_2019/breaklines/
- Contractor report: https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/metadata/IL_HicksDome_FluorsparDistrict_2019_D19/IL_HicksDome_FluorsparDist_3_2019/reports/G17PC00007_Block-2_West_IL_HicksDome_FluorsparDistrict_2019_D19_Final_Report.pdf
- Project breakline archive: https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/metadata/IL_HicksDome_FluorsparDistrict_2019_D19/IL_HicksDome_FluorsparDist_3_2019/breaklines.zip
- The breakline archive is approximately 10.8 MB and contains a FileGDB. A CI-only inspector now inventories its feature classes and extracts geometry intersecting the preview NoData region, retaining native attributes and CRS.

The contractor's Block_2_West report confirms that the survey area includes St. Clair County; it delivered detailed breaklines and 2-foot bare-earth DEMs, with a FileGDB among the formal project deliverables. The report documents hydro-feature collection, breakline-driven water classification (ASPRS class 9), separate bridge-deck classification (class 17), and enforcement of final 3D breaklines in the terrain before raster conversion. The reported final DEM 95% vertical accuracy is 0.126 m NVA and 0.119 m VVA. This project-specific source is the strongest authority for waterbody and bridge boundaries in this gap; generalized OSM and 3DHP remain independent cross-checks.

### Updated source hierarchy for this gap

1. **USGS work unit 222509 project breakline FileGDB** — preferred source for project-specific hydroflattening boundaries and bridge breaklines.
2. **USGS 3DHP Waterbody layer** — independent generalized hydrography comparison, with source lineage recorded per feature where available.
3. **OSM water polygons** — contextual cross-check only; not authoritative for terrain masking.

No water mask is accepted until project-specific breakline classes and the 3DHP/OSM comparisons have been inspected. The OPR candidate remains research-only.


## Citywide road/terrain coordinate-operation verification (2026-12-30)

The citywide OSM geometry workflow run [52684835590](https://github.com/aigamedev1984/STL/actions/runs/52684835590) completed successfully using the pinned NADCON5 grid set. Its retained road IR manifest records `pinned_nadcon5_shared_coordinate_operation`, PyProj 3.8.0 / PROJ 9.8.1, the pinned grid-manifest SHA-256, and the selected operation description. The companion frame-audit artifact reports:

- Road IR anchor: [745068.2996751404, 4278870.558401982] m.
- Reconstructed terrain-build anchor: [745068.2996751404, 4278870.558401982] m.
- Numeric delta: **0.000 m**, against a 0.010 m tolerance.
- Both artifacts use the same grid-manifest SHA-256 and coordinate-operation description; operation accuracy metadata is 2.0 m.

This proves the citywide road IR was compiled with the same pinned coordinate operation used by the terrain builder and that the numeric anchor reconstruction agrees exactly. It is not a claim that the citywide terrain raster header itself was directly loaded and compared in that run. The current research workflow now independently rebuilds the road IR from the retained OSM snapshot and reruns this anchor validator.


## 3DHP and project breakline findings (2026-12-30)

The 3DHP Waterbody query returned one intersecting feature, classified as `River`, with `workunit_id=NHD` (legacy National Hydrography Dataset lineage). Its clipped polygon area is 55,340.56 m². The OSM water polygon is 51,317.41 m²; their intersection-over-union is 0.8366, with 6,756.01 m² 3DHP-only and 2,732.85 m² OSM-only. These are boundary differences, not evidence that either source is a survey-grade water edge.

A grid-node comparison against the exact 512 × 544 preview grid is more important for the recovery decision:

- Original NoData nodes: 38,386.
- Candidate nodes filled from the USGS OPR DEM: 35,741.
- Remaining NoData nodes: 2,645.
- Of the original NoData nodes, 2,613 are covered by the 3DHP river polygon; 32 fall in the OSM-only difference; zero fall in the 3DHP-only difference.
- **Zero candidate-filled nodes lie inside the 3DHP river polygon.** All 2,645 water/uncertain nodes remain NoData, including the 32 OSM-only nodes. The 3DHP-only polygon difference lies outside the original NoData grid nodes.

The project FileGDB contains four spatial layers: `Inland_Streams_Rivers`, `Bridges`, `Islands`, and `Inland_Ponds_Lakes`. Within the preview NoData region it contains 24 bridge line features, but no intersecting features in the streams/rivers, islands, or ponds/lakes layers. Therefore, this project package supplies useful bridge breaklines here, but **does not supply an explicit river bank polygon/line intersecting this particular gap**. Do not mistake the absence of a project breakline feature for proof of dry land.

Decision: retain the current conservative NoData policy for this preview. The candidate fills 35,741 nodes without crossing the queried 3DHP river polygon; the remaining 2,645 nodes stay NoData. The 3DHP polygon is tagged as NHD lineage and remains a corroborating mask, not a replacement for project-specific surveyed water boundaries. The project bridge lines should be carried into the bridge/grade QA separately from ground terrain.


### Pinned breakline archive integrity and outlier review

The official breakline ZIP is now pinned by both its published size (10,836,856 bytes) and SHA-256 `f27cbe21ed39d301575fc4085464037167ff6ac9ff9359a05db1119456b14902`. The inspector also builds spatial review windows from the highest land-only vertical residuals in the OPR-vs-2017 audit, so the project FileGDB is checked at the NoData gap and at the outlier clusters rather than only at the gap. The expanded CI report will show which project feature classes, if any, intersect those outlier windows.


### Boundary-inclusive grid-node correction

The first exact-node comparison used strict polygon interior semantics. It identified 2,613 original NoData nodes inside the 3DHP river polygon and 32 OSM-only nodes, but did not classify grid-node centres lying exactly on the 3DHP polygon boundary. A follow-up covers audit found 428 such boundary nodes among the candidate-filled cells.

The candidate build is now corrected conservatively:

- Keep the existing OSM water mask.
- Add 3DHP river-polygon coverage for original NoData nodes, including polygon-boundary points.
- Union both masks and remove any candidate fill at a water/uncertain node.
- Verify preview, candidate, and mask checksums before mutation, then write deterministic compressed grids and updated hashes.

The successful CI run [52753603848](https://github.com/aigamedev1984/STL/actions/runs/52753603848) reports 428 newly excluded candidate nodes, 35,313 candidate-filled nodes remaining, and 3,073 original NoData nodes retained. Accounting closes exactly: 35,313 + 3,073 = 38,386. This is a research candidate only; the 3DHP river polygon has NHD lineage and is not treated as a survey-grade shoreline. No runtime or production terrain assets are changed.

