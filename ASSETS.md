# Geographic Data and Asset Register

**Status:** source priorities approved; no source datasets or third-party visual assets have been downloaded or committed.

## Source priorities to evaluate
| Source | Intended use | Required checks |
|---|---|---|
| OpenStreetMap | Roads, building footprints, water, land use, and other suitable vectors | Coverage, tag completeness, extraction date, ODbL attribution/share-alike implications |
| Overture Maps | Secondary building/transport/place geometry and reconciliation | Release version, schema, coverage, license/terms, stable identifiers |
| USGS 3DEP | Terrain, elevation, lidar point clouds/derived surfaces | Product/quality level, point density, horizontal/vertical CRS, accuracy, coverage, download terms |
| City of St. Louis open data | Municipal features and supplemental context | Dataset owner, update date, schema, accuracy, license, geographic scope |
| St. Louis County open data | Supplemental county coverage and later expansion | Dataset owner, update date, schema, accuracy, license, geographic scope |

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
- No verified source coverage or licensing audit yet.
