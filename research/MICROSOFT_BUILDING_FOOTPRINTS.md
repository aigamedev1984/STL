# Microsoft Global ML building footprints — St. Louis source assessment

**Status:** source acquisition and source-version comparison verified; not yet promoted to canonical runtime geometry.  
**Project area:** 2026 U.S. Census TIGER/Line St. Louis city (GEOID \`29510\`) plus a 1,500 m context margin.  
**Microsoft source index:** 2026-11-12.  
**Overture comparison release:** 2026-12-16.0.

## Decision

Use Microsoft's Global ML Building Footprints as an approved primary candidate for broad building-footprint coverage, including residential neighborhoods. Preserve OSM as a separate semantic and supplemental geometry source. Do not treat Microsoft height estimates as surveyed heights, and do not infer residential occupancy from a Microsoft footprint alone.

The direct Microsoft source is worth retaining: the St. Louis context extract contains 152,283 footprints, compared with 139,406 Overture parent footprints whose source provenance identifies Microsoft ML Buildings. The direct source therefore provides a broader Microsoft footprint inventory in this AOI. The spatial comparison also shows that most geometry and nearly all matched height values are shared between the two distributions.

## Source and license

- Provider: Microsoft / Bing Maps Global ML Building Footprints.
- Official repository: https://github.com/microsoft/GlobalMLBuildingFootprints
- Dataset index: https://bfppub.blob.core.windows.net/$web/2026-11-12/dataset-links.csv
- License: CDLA Permissive 2.0.
- Attribution retained in source manifests: Microsoft Global ML Building Footprints; Bing Maps imagery contributors.
- Source CRS: EPSG:4326 (longitude, latitude).
- Distribution: country and Bing L9 quadkey-partitioned gzip-compressed GeoJSON Lines.
- Selected St. Louis tile: \`023111311\`.
- Tile compressed size: 74,698,571 bytes.
- Tile SHA-256: \`6a37204b3e3bf94ae25f4c79567fdfaee3cba491fc86069b573dedc4f7dbd262\`.
- Dataset index SHA-256: \`b3e3e9966cdfd3e3cef4aeed43a36c6d144e96d537501506a669ded68b127612\`.

The exporter downloads only the L9 tile intersecting the buffered St. Louis AOI, streams its JSONL records, retains complete source polygons that intersect the project area, and verifies the index and tile against committed SHA-256 pins. It also restricts tile downloads and redirects to the expected Microsoft Azure Blob hosts. The filtered research snapshot is retained as a GitHub Actions artifact; the global corpus and raw tile are not committed to the repository.

## St. Louis inventory

| Measure | Result |
|---|---:|
| Microsoft footprints retained in city + context | 152,283 |
| Inside Census city polygon | 113,349 |
| Crossing Census boundary | 245 |
| Context-only footprints | 38,689 |
| Positive height estimates | 152,143 |
| Height coverage | 99.908% |
| Missing/unmeasured heights | 140 |
| Confidence attributes | 0 |
| Invalid/unsupported records quarantined | 5 |

Microsoft height estimates in this AOI have a median of 4.542 m, p90 of 6.705 m, p95 of 7.388 m, and maximum of 30.544 m. 673 estimates are below 1 m and should be retained with a plausibility-review flag rather than silently clamped; none exceed 150 m. These are model-derived values, not field measurements. The absence of a confidence attribute means no per-footprint confidence should be invented or inferred.

The source exporter retains EPSG:4326 geometry unchanged. A 4 m coordinate-operation estimate is recorded for the research-only transformation used to classify footprints against the Census city/context polygons. That value is not the footprint's positional accuracy and must not be presented as such.

## Comparison with Overture's Microsoft-derived subset

The comparison used a common local EPSG:26915 projection and best spatial intersection-over-union (IoU). It is a version/distribution comparison, not identity resolution or independent positional validation.

| Best spatial overlap | Microsoft → Overture ML subset | Overture ML subset → Microsoft |
|---|---:|---:|
| IoU 0.99–1.0 | 105,070 | 105,070 |
| IoU 0.90–0.99 | 3,011 | 3,011 |
| IoU 0.80–0.90 | 9,043 | 9,043 |
| IoU 0.50–0.80 | 22,248 | 22,248 |
| IoU 0–0.50 | 1,490 | 33 |
| No intersection | 11,421 | 1 |

- Direct Microsoft inventory: 152,283 footprints.
- Overture Microsoft-derived subset: 139,406 footprints.
- 117,124 direct Microsoft footprints have a best Overture overlap of at least 0.8.
- 105,070 have a best overlap of at least 0.99.
- 139,405 of the 139,406 Overture Microsoft-derived features select a spatially intersecting Microsoft counterpart.
- Among 117,074 high-overlap pairs with both heights present, 117,073 heights are identical within 0.000001 m. Median and p90 absolute height differences are zero; one pair differs by 5.303 m.

This demonstrates that the Overture Microsoft subset and the direct Microsoft distribution are strongly related and share the same height values for nearly all well-matched features. They are not two independent sources of truth. The additional or changed footprints need to be retained as source-version candidates, not automatically merged or deleted.

## Residential-area strategy

Microsoft supplies building polygons and height estimates, but this release does not classify a building as residential, commercial, industrial, or another occupancy type.

Use OSM for semantics:
- Explicit \`building=*\` and \`building:use=*\` tags can identify a building type when present.
- \`landuse=residential\` polygons provide residential-neighborhood context, not proof that every building inside is residential.
- Transfer OSM semantic tags to a Microsoft footprint only after a spatial match is strong and unambiguous; retain both source geometries and provenance.
- Do not label an untagged building as residential solely because it is located inside a residential landuse polygon.

This provides broad Microsoft coverage for houses and other structures while retaining OSM's richer local semantics where contributors have mapped them. The reproducible residential-context join and its measured coverage are documented in research/MICROSOFT_RESIDENTIAL_CONTEXT.md.

## Production integration gates

1. Compare Microsoft footprints against OSM building polygons and residential landuse context; keep spatial overlap as evidence, not identity.
2. Resolve stable persistent IDs for source records. The Microsoft distribution does not expose a stable feature ID in the inspected tile, so the research exporter uses a deterministic geometry-hash fallback; changed geometry must be reconciled through the persistent identity registry.
3. Review low-overlap, non-overlap, and changed-geometry candidates against the MSDIS 2024 orthophoto and other suitable public evidence.
4. Independently assess footprint position and height quality. Neither the source's image resolution nor its estimated heights establish survey accuracy.
5. Preserve separate license and attribution manifests for Microsoft (CDLA Permissive 2.0), Overture (ODbL-1.0), and OSM (ODbL-1.0).
6. Promote only validated geometry into the engine-neutral world compiler; keep JSON as the current production runtime format until packaging and performance benchmarks justify a change.

## Reproduction

Run the GitHub Actions workflow **Microsoft citywide building footprints (research)**. It:
- downloads only the selected Microsoft L9 tile;
- exports and validates the pinned Overture citywide snapshot;
- runs the Microsoft/Overture spatial and height comparison;
- verifies checksums and feature counts; and
- retains the source snapshots and comparison report as a 14-day artifact.

The source-version comparison and exporter are implemented in:
- \`scripts/research/export_microsoft_citywide_buildings.py\`
- \`scripts/research/compare_microsoft_overture_buildings.py\`
- \`tests/research/test_microsoft_building_footprints.py\`
- \`tests/research/test_compare_microsoft_overture_buildings.py\`
