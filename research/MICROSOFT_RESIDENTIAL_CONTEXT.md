# Microsoft building footprints with OSM residential context

**Status:** reproducible research sidecar; not yet canonical world geometry or runtime data.  
**Microsoft source:** Global ML Building Footprints, index release 2026-11-12 (CDLA Permissive 2.0).  
**OSM source:** Missouri regional PBF extract, city + 1,500 m context (ODbL-1.0).  
**Area:** 2026 U.S. Census St. Louis city boundary, GEOID 29510.

## Result

The Microsoft dataset supplies broad building geometry and model-derived heights. OSM supplies the semantic context that Microsoft does not: explicitly tagged building types and residential landuse polygons.

An initial full-source run found:

| Measure | Result |
|---|---:|
| Microsoft footprints | 152,283 |
| OSM building-area features | 57,717 |
| OSM residential landuse polygons | 1,777 |
| Microsoft footprints whose representative point lies in an OSM residential landuse polygon | 133,168 (87.448%) |
| Inside-city Microsoft footprints in residential landuse context | 100,913 of 113,349 (89.029%) |
| Boundary-crossing footprints in residential landuse context | 203 of 245 |
| Context-only footprints in residential landuse context | 32,052 of 38,689 |
| Mutual, unique Microsoft↔OSM building matches at IoU ≥ 0.8 | 14,712 |
| Explicit residential building types among those matches | 2,756 |
| Explicit non-residential building types | 707 |
| Ancillary structures (e.g. garages and sheds) | 793 |
| Generic/insufficient OSM building tags | 10,456 |
| Microsoft footprints without a transferred OSM building classification | 137,571 |

Inside the Census city polygon, the semantic sidecar records 2,562 explicit residential types, 644 non-residential types, 677 ancillary structures, 9,916 generic/unclassified matches, and 99,550 with no transferred building classification. No equal-best-match ambiguities were found in either direction in this snapshot.

The landuse-context result means that a footprint lies in a mapped residential neighborhood. It does **not** mean that the individual building is residential. The semantic class remains unknown unless an explicit OSM building or building-use tag can be transferred through a mutual, unambiguous spatial match.

## Conservative semantic transfer

The analyzer produces one sidecar row for each Microsoft footprint. It contains source references and semantic attributes only; it copies no geometry and merges no identities.

1. Microsoft and OSM geometries are projected into the same local EPSG:26915 comparison plane.
2. Candidate building pairs are scored using polygon intersection-over-union (IoU).
3. OSM tags transfer only if the Microsoft footprint's best OSM match and the OSM feature's best Microsoft match are reciprocal, unambiguous, and both have IoU ≥ 0.8.
4. Explicit residential types include house, detached, residential, apartments, terrace, semi-detached house, dormitory, bungalow, cabin, houseboat, static caravan, and ger.
5. Explicit non-residential types include commercial, industrial, retail, office, warehouse, school, university, hospital, church, government, hotel, restaurant, and parking.
6. Garages, sheds, roofs, barns, hangars, and farm auxiliaries are classified as ancillary, not automatically as non-residential; many are accessory structures on residential properties.
7. Generic values such as building=yes, missing tags, mixed or unsupported values remain unclassified or unknown.

Residential landuse is joined separately by testing whether a Microsoft footprint's representative point is covered by an OSM landuse=residential polygon. This context is never promoted to an occupancy label.

## Licensing and provenance

- Microsoft footprint geometry remains a separate CDLA Permissive 2.0 source asset with its own SHA-256-pinned dataset index and tile.
- OSM geometry and tags remain separate ODbL-1.0 source data.
- The semantic sidecar is licensed ODbL-1.0 because it contains OSM-derived semantic relationships. It includes Microsoft feature references but no Microsoft geometry.
- Attribution: © OpenStreetMap contributors; Microsoft Global ML Building Footprints / Bing Maps imagery contributors.
- Spatial matching is a reconciliation aid, not a persistent identity key or an absolute positional-accuracy test.

## Reproduction

Run the GitHub Actions workflow **Microsoft residential semantic context (research)**. It downloads the one Microsoft L9 tile for the buffered St. Louis AOI, exports the Missouri OSM source, validates both source snapshots, creates the semantic sidecar, checks compressed asset hashes and feature counts, and retains the source package for 14 days.

Implementation:
- scripts/research/analyze_microsoft_residential_context.py
- tests/research/test_microsoft_residential_context.py
- scripts/research/export_microsoft_citywide_buildings.py
- scripts/research/export_citywide_osm.py

## Remaining gates

- Review the sidecar against orthophoto evidence, especially high-density blocks and ambiguous source matches.
- Build persistent identity assignments without treating geometry hashes or IoU matches as permanent identities.
- Convert Microsoft heights into an explicit imagery_ml_estimate height method with low confidence and unreviewed state; the current world schema needs that method added before these values can enter canonical world features.
- Resolve the exact Gateway Arch ground-level midpoint and vertical reference before production local-origin conversion and world-tile baking.
- Only after these gates should the combined source layers be compiled into engine-neutral world tiles and browser runtime assets.
