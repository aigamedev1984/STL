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
