# Citywide water layer

## Purpose

Add geographically sourced water to the Saint Louis 3D map so the survival-game world includes the Mississippi and Missouri Rivers, lakes, ponds, reservoirs, basins, wetlands, and smaller mapped waterways.

## Full-scan source scope

The compiler reads the complete validated citywide OpenStreetMap source snapshot, which covers the 2026 Census St. Louis city boundary plus the established 1,500 m context margin. It scans every exported feature and selects only explicit water tags:

- Water areas: `natural=water`, `water=*`, legacy `landuse=reservoir` / `landuse=basin`, `waterway=dock`, and `leisure=swimming_pool`.
- Wetlands (`natural=wetland`) remain in the green-space layer rather than being misrepresented as open water; OSM defines them as saturated land that may be seasonally or permanently wet.
- Waterways: `waterway=river`, `canal`, `stream`, `tidal_channel`, `drain`, `ditch`, and `fairway`.
- Stable OSM feature identities and source tags are retained. The source inventory records 419 water-area features in the citywide export snapshot; the new compiler will produce the exact selected category and tile counts from the full snapshot rather than extrapolating from a downtown sample.

## Geometry policy

- Source water polygons retain their mapped area geometry, including polygon holes.
- Linear waterways are converted to renderable corridor polygons. A valid explicit OSM `width` tag is used when it parses to a plausible 0.5–500 m value.
- Where a linear waterway has no usable width, the renderer uses a visibly documented cartographic estimate: river 12 m, canal 8 m, stream 2 m, drainage 1.5 m. These are visualization widths, not surveyed shorelines.
- Polygon geometry and estimated-width line corridors remain distinguishable through `render_width_m` and `width_source` metadata.
- Water surfaces are locally level per 500 m fragment rather than draped over terrain slopes. If terrain samples are NoData over water, a source `ele` tag is preferred; otherwise the median valid local terrain/shoreline sample supplies a clearly approximate water level. Fragments with no defensible elevation sample are skipped rather than assigned a guessed citywide elevation.
- No water is inferred from terrain depressions, building context, or green-space polygons. Unmapped water is not fabricated.
- Source identity and tags are not rewritten. Water and green-space categories remain separate so marsh/vegetated wetlands do not become false blue lakes.

## Runtime

Water tiles use the existing 500 m local tile frame, integrity-checked gzip JSON assets, bounded asynchronous loading, distance/frustum selection, and disposal on eviction. Water is rendered as a terrain-conforming blue surface. No live map-provider calls are made by the browser.

## Validation gates

1. Unit tests cover explicit tag classification, polygon retention, line buffering, deterministic output, tile checksums, and malformed payload rejection.
2. The citywide source workflow compiles and validates every water tile from the complete source snapshot.
3. The deployment workflow refuses to publish a new source snapshot if the water package is missing or fails integrity validation.
4. Browser verification checks river/lake placement and water/road/building alignment across representative parts of the city.

Source: OpenStreetMap contributors, ODbL-1.0. Attribution is included in the compiled manifest.


## Shoreline elevation safety invariant

The runtime water plane is constrained below the lowest valid terrain sample along each rendered polygon boundary by a 0.35 m shoreline margin. Explicit `ele` tags are treated as upper bounds only when they remain below that shoreline constraint; a higher tagged level is clamped. If no valid shoreline terrain samples exist, the polygon is omitted rather than assigned a fabricated elevation. This is a conservative visual safety rule, not a hydrological flood model.
