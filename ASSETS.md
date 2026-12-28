# Geographic Data and Asset Register

**Status:** source priorities approved; no source datasets or third-party visual assets have been downloaded or committed.

## Source priorities to evaluate
| Source | Intended use | Required checks |
|---|---|---|
| OpenStreetMap | Roads, building footprints, water, land use, and other suitable vectors | Coverage, tag completeness, extraction date, ODbL attribution/share-alike implications |
| Overture Maps | Secondary building/transport/place geometry and reconciliation | Release version, schema, coverage, license/terms, stable identifiers |
| USGS 3DEP / MSDIS | Terrain, elevation, lidar point clouds/derived surfaces | 2017 St. Louis QL2 collection discovered: 0.71 m nominal pulse spacing, 1 m bare-earth DEM, classified LAS 1.4; verify downtown point-cloud coverage, CRS metadata conflict, vertical geoid, checkpoint report, and product terms |
| City of St. Louis open data | Parcels, blocks, land use, zoning, parks, streets, orthophotos | Current parcels/blocks/zoning listed as updated 2026-08-27; streets download is dated 2013; 2012/2015 six-inch orthophotos are large offline QA references. Inspect schema and license; no authoritative building footprints/heights confirmed |
| St. Louis County open data | Supplemental county coverage and later expansion | County Geospatial Data Center provides an all-data catalog and REST services; inspect each dataset's schema, accuracy, license, and geographic scope |

Municipal tree inventories must not be described as a complete canopy surface. Keep observed tree points/inventories distinct from canopy products and estimated procedural vegetation.

## Data provenance required for every source
Record source title/owner, canonical URL, dataset/release identifier, retrieval date, source date, checksum, source CRS and vertical reference, processing steps, license/terms URL, attribution text, and intended use. Keep this metadata with baked outputs.

## Height provenance
Every building height should be traceable to one of:
1. lidar-derived measurement,
2. authoritative explicit height,
3. floor-count-derived estimate,
4. building-type/neighborhood estimate.

Store method, source, confidence, and whether the value is measured or estimated. Do not silently substitute an estimate for a missing measurement.

## Visual/3D assets
- Prefer original procedural or hand-authored assets where licensing is uncertain.
- For downloaded assets, record creator, source URL, license, modifications, and attribution requirements.
- Keep asset files separate from source datasets and generated bake outputs.
- Validate scale, orientation, materials, texture dimensions, polygon/triangle count, and file size before use.
- Do not use trademarked logos or branded signage without explicit rights.

## Licensing safeguards
- Review each dataset's actual license/terms before download, modification, redistribution, or public deployment.
- OSM-derived data requires specific ODbL review, attribution, and consideration of derivative database obligations. Do not assume that merely mixing OSM with other sources removes those obligations.
- Keep data with incompatible licenses separated where required.
- Maintain in-game credits and a public data/asset credits page before public release.

## Current asset inventory
- No downloaded data.
- No third-party 3D models or textures.
- No generated city tiles.
- Preliminary source/coverage desk audit recorded in RESEARCH_AUDIT.md; exact AOI intersections, source-file metadata, and licensing checks remain unverified.
