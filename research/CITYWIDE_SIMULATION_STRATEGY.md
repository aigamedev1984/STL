# Citywide Saint Louis simulation strategy

**Decision:** stop treating private survey records and survey-grade origin resolution as prerequisites for building the city. Do not contact agencies or individuals. Use public geographic data for the mapped skeleton, documented procedural estimates for missing visual detail, and dedicated authored landmark assets. Preserve source truth and simulation estimates as separate fields.

**Status:** research direction approved for implementation; this document does not itself promote preview data to production.

## Why the current bottleneck is avoidable

The current browser package is a downtown feasibility slice: 437 Overture parent buildings, 2,986 road features, and a bounded terrain raster. The repository already has the correct high-level architecture—offline source acquisition, deterministic processing, a world schema, local static assets, identity/provenance, and a Three.js renderer adapter. The main scope limitation is that the acquisition AOI is downtown-only and missing heights are currently left footprint-only.

A regional Saint Louis extract published by 314maps contains 194,388 Overture building/building-part records in a 26.2 MB GeoParquet file. Its bounding box includes the City, St. Louis County, and the Illinois riverfront, so this is a regional scale reference rather than a count for the City limits alone. It uses Overture release 2026-11-18.0; STL already uses the newer 2026-12-16.0 release. This proves regional data is readily queryable and not limited to our 437-feature downtown sample.

## External implementations worth learning from

### Milwaukee in Miniature — closest game-oriented Three.js reference

- Repository: https://github.com/tmoody1973/mke3d
- Live demo: https://mke3d.vercel.app/
- MIT-licensed project code; geographic data retains its own licenses.
- Downloads a regional Geofabrik OpenStreetMap PBF, clips it locally with Osmium, and extracts buildings, roads, paths, parks, water, and coastline. It avoids depending on rate-limited Overpass requests.
- Combines OSM geometry with terrain and available city parcel/story data.
- Generates building massing from explicit height tags, floor counts, then documented building-type/footprint-area estimates.
- Bakes 2 km tiles into a compact custom binary format. Vertex positions are int16 tenths-of-a-metre relative to each tile center; per-vertex colors are RGB bytes. Full-detail tiles load near the camera; a separate LOD file keeps only buildings at least 12 m tall or 600 m² and major roads farther away. One merged mesh per layer per tile keeps draw calls low.
- Uses a clear height priority: mapped height, then floor count × 3.3 m, then building-type defaults, then footprint-area bands. These are visual massing rules, not survey claims.
- Includes regression tests for geometry winding, height priority, road ribbons, bridge profiles, tile packing, and bridge/tile continuity.

This is the closest reference for STL's offline compiler and walkable city runtime. Its source code is a reference, not a drop-in replacement; its assumptions and data contracts need independent review.

### Procedural Tokyo — strongest procedural-city reference

- Repository: https://github.com/FethiOuerdane/tokyo_full_cities_DT
- Uses real PLATEAU CityGML, OpenStreetMap, and national elevation data; procedurally creates facades, windows, road paint, street furniture, traffic, lighting, and weather.
- Projects all source layers into one local metric frame.
- Uses a shared 5 m elevation grid so adjacent tiles agree at boundaries.
- Builds 256 m tiles in Web Workers and streams nearby tiles.
- Checks building bases against terrain during compilation and tests road-marking clearance.

The useful lesson is to preserve real mapped geometry where available and procedurally generate the visual layer that open data does not contain.

### Three Map Terrain — useful Three.js layer/terrain reference

- Repository: https://github.com/whidrubeld/three-map-terrain
- MIT licensed; TypeScript; plain Three.js integration; streaming and LOD; custom feature layers.
- Useful for studying terrain sampling, geospatial transforms, feature picking, and layer abstractions. It is not a replacement for STL's gameplay/world schema.

### Streets GL — high-quality OSM renderer reference

- Repository: https://github.com/StrandedKitty/streets-gl
- MIT licensed, TypeScript, WebGL2, custom renderer, terrain LOD, complex building shapes, roads, paths, trees, PBR and post-processing.
- It is not a Three.js engine and is marked early-development. Use it as a visual/rendering reference, not as STL's runtime foundation.

### NASA 3D Tiles Renderer — optional standards-based streaming adapter

- Repository: https://github.com/NASA-AMMOS/3DTilesRendererJS
- Apache-2.0; mature Three.js/Babylon.js/React Three Fiber renderer for OGC 3D Tiles.
- Worth benchmarking if STL later adopts 3D Tiles. Do not adopt solely because it is a standard: STL already has a renderer-neutral world schema, tile catalog, cache policy, scheduler, and deterministic baker. A new renderer dependency must beat the existing approach in measured package size, load latency, memory, draw calls, and maintenance cost.

## Public data strategy for STL

### 1. Building footprints and attributes

Primary source: Overture Maps Buildings GeoParquet, pinned to a specific release.

- Query the full City of St. Louis boundary plus a context margin, not just the Arch/downtown AOI.
- Include both parent buildings and building parts; preserve parent/part relationships and Overture IDs.
- Preserve per-feature source records, source timestamps, source confidence, Overture release, schema version, and ODbL attribution.
- Use the official Overture GeoParquet/STAC acquisition path. Do not rely on Overture's own inspection PMTiles as a production dependency; Overture explicitly warns those tiles are intended for data inspection and may change without notice.
- Reconcile Overture features against raw OSM object IDs/versions when possible. Do not treat OSM/Overture agreement as independent accuracy validation.

A regional third-party mirror is useful as a QA scale check, but STL should query the pinned official Overture release itself.

### 2. Roads, paths, parks, water, rail, and bridge topology

Primary source: public Geofabrik Missouri OpenStreetMap PBF extract.

- The Missouri PBF is approximately 192 MB and is directly suitable for Osmium and other OSM tools.
- Download once per refresh, record retrieval time, source URL, byte count, and SHA-256.
- Clip locally to the City AOI plus context margin. Keep complete ways and required relation members.
- Parse offline. Do not make the production browser depend on Overpass or any external map API.
- Preserve highway class, one-way, access, bridge/tunnel, layer, crossing, sidewalk/path, railway, waterway, and relation tags where present.
- Build a pedestrian graph only from supported topology and access evidence. A road centerline layer is not automatically a walkable navigation network.

### 3. City boundary and coordinate frame

- Use the U.S. Census TIGER/Line county-equivalent polygon for St. Louis city (FIPS 29510) as the public, reproducible city boundary; add a configurable context margin.
- Keep EPSG:6344 as the project horizontal CRS and perform explicit non-ballpark transformations.
- A coordinate-frame anchor is a mathematical translation origin, not a claim that the Gateway Arch midpoint has been surveyed.
- For the simulation build, use the existing documented HAER/OSM site-level locator as a **provisional frame anchor**, with an explicit provisional status and source reference. The actual Arch midpoint remains a separate landmark-control question. Because the world is stored relative to an anchor, a later coordinate correction is a uniform translation, not a reason to rebuild every feature's geometry.
- Keep the Arch's authored landmark origin and its geodetic QA status separate from the world-frame anchor.

### 4. Terrain and imagery

- Use USGS 3DEP elevation products as the public base terrain source, selecting the best available resolution by coverage. Use high-resolution local terrain where available and a coarser DEM for citywide continuity.
- Keep vertical datum/geoid provenance attached to every terrain source. Do not silently mix NAVD88, ellipsoidal heights, or different geoid models.
- Use recent public orthophotography for visual QA and alignment checks where terms permit. Do not bundle or redistribute imagery unless its actual license allows it.
- Use one deterministic shared elevation grid or edge-consistent sampling rule so adjacent tiles do not develop terrain seams.

## Height and missing-detail policy: simulate without pretending

The downtown audit showed 140/437 parent buildings with source-qualified heights (32.0%) and 278/437 with floor counts (63.6%). A local floor-to-height calibration had only 49 usable pairs and failed its accuracy screen (7.02 m leave-one-out MAE; 14.62 m p90 absolute error). Therefore a generic floor multiplier is not an accuracy solution.

The first full City of St. Louis Overture inventory (pinned release 2026-12-16.0; 2026 Census GEOID 29510; 1,500 m context margin) returned 241,767 parent buildings and 300 building parts in the broad buffered WGS84 bounding-box query. This is not an exact city-limits count; the next compiler must filter/intersect against the original Census boundary before treating records as city features. The query-only inverse projection reports 4.0 m operation accuracy; this is acceptable for a generously buffered acquisition bbox, but must never be used for final feature clipping or production geometry placement.

Of the 241,767 parent buildings, 218,759 (90.483%) contain a positive numeric height. Per-property provenance shows 218,501 of those heights are attributed to Microsoft ML Buildings and only 258 to OpenStreetMap. The Microsoft height records in this release carry no per-source confidence values. Therefore the headline 90.5% is **attribute coverage, not measured-height coverage or accuracy**. Only 4,117 parent buildings (1.703%) have a positive floor count, all attributed to OpenStreetMap. The parent-height distribution also contains 738 values below 1 m and three above 150 m; these require validation/quarantine before visual use.

Of 300 building parts, 143 have height values (all attributed to OpenStreetMap) and 195 have floor counts (also OpenStreetMap). Twenty-five part heights exceed 150 m, with a maximum of 192 m, so they also require independent review. The 300 part records refer to 96 parent IDs in the same bbox, with no unmatched parent IDs in this query.

This changes the citywide height policy: use Microsoft ML heights only as low-confidence visual massing candidates, preserve their missing confidence as missing (never invent a score), and validate a representative sample against LiDAR/other independent evidence. OSM heights remain community-mapped, not surveyed by default. The report is an aggregate-only preflight; no raw feature records or geometry were committed.

Overture's source model is property-specific: each sources[] record has a JSON Pointer identifying the field it supplies, and an empty pointer applies to the whole feature except fields with dedicated source records. The compiler must resolve provenance for /properties/height and /properties/num_floors individually; it must never infer a height source from another source record attached to the same building. A source-record confidence value is dataset-specific and is not automatically a measure of height accuracy. Microsoft's Global ML Building Footprints documentation explicitly defines its confidence as footprint-detection confidence, not height-estimate accuracy.

For the visual simulation, incomplete height attributes must not leave most of the city as flat footprints. Add a distinct **rendering height** that never overwrites the original source value. Apply this priority:

1. USGS LiDAR-derived height, when its source record specifically applies to /properties/height; preserve survey vintage and vertical datum. Preserve any source confidence metadata, but interpret it only according to that source's documented meaning. Treat as the strongest source, but still validate its age and local alignment.
2. OpenStreetMap or Esri Community Maps height, when specifically attributed to /properties/height; treat as community-mapped information, not automatically as surveyed.
3. Microsoft ML Buildings height, when specifically attributed to /properties/height; treat it as an AI-derived estimate and use it for visual massing only. Preserve source-record confidence when present, but do not treat it as height accuracy. If absent (as in the current pinned release), explicitly record it as unavailable rather than inventing one.
4. Source floor count, when specifically attributed to /properties/num_floors; use a documented building-class-specific floor-height estimate for visual massing only, tagged as a low-confidence derived value.
5. Missing height and floors: use a conservative building-type and footprint-area prior, tagged as a very-low-confidence simulation estimate.
6. High-priority landmarks: author separate models from public plans, published dimensions, and photographic references; record which dimensions are documented and which are interpretive.
7. If no plausible class/area evidence exists, use a neutral low-rise placeholder, still tagged as simulated.

Estimated heights may drive exterior rendering and coarse wall envelopes. They must not be treated as surveyed roof elevations, clearance measurements, floor-access geometry, or navigation truth. Preserve uncertainty and confidence in the world schema and debug tools. Calibrate estimates against independently usable evidence where available, but do not block citywide rendering on a perfect model.

Microsoft's public Global ML Building Footprints project is an additional no-cost comparison source: it publishes 1.4 billion global footprints, with 174 million carrying height estimates. Microsoft describes the height method as a neural network trained on imagery paired with height measurements, averaging predicted height within each building polygon. Its published confidence is for footprint detection, not height accuracy; its documentation also warns that dense urban data can be imperfect. The dataset is licensed CDLA Permissive 2.0. This is a separate dataset and must not be assumed identical to Overture's "Microsoft ML Buildings" source; use it as an independently documented modelled-height cross-check, not ground truth.

Open City Model (OCM) is an additional optional comparison source, not the preferred height source. Its public US data is LOD1 only; its Missouri index lists 149 files, about 591 MB compressed and 2.765 GB uncompressed. Its own documentation says modeled heights use footprint-area regression against a 4-million-building OSM sample and specifically warns that dense urban multi-storey buildings and skyscrapers are weak cases. The Missouri data is an older 2019 release. This makes OCM useful as a low-confidence cross-check, not a production runtime dependency or authoritative height source.


## Citywide source preflight results (2026-12-28)

The first buffered acquisition inventory is complete. A durable aggregate-only snapshot is committed at `research/results/citywide-data-inventory-2026-12-28.json`; the raw PBF and raw Overture features are not committed.

**Overture Maps Foundation, release 2026-12-16.0 (ODbL-1.0):**
- 241,767 parent building features and 300 building-part features were found in the buffered query area.
- 218,759 parent features contain a positive numeric height field (90.483%), but 218,501 are attributed to Microsoft ML Buildings and only 258 to OpenStreetMap. Treat the former as model-derived visual massing, not surveyed heights.
- 4,117 parent features have OSM-sourced floor counts.
- The 300 building parts include 143 OSM-sourced heights and 195 OSM-sourced floor counts; 96 parent IDs match within the query area.
- Microsoft source confidence is unavailable in this pinned release. When present in other Microsoft datasets, the published confidence semantics concern footprint detection, not height accuracy.

**Geofabrik Missouri OSM PBF, data timestamp 2026-12-28T21:21:02Z (ODbL-1.0):**
- The 202,867,146-byte state PBF was reduced to a 10,030,281-byte buffered extract using Osmium's three-pass `smart` strategy.
- PyOsmium inventoried 1,185,842 nodes, 175,204 ways, 3,005 relations, and 91,547 area objects.
- The extract contains 57,734 building areas, 284 building-part areas, 70,052 highway ways (including 35,769 footways and 2,363 pedestrian ways), 1,323 railway ways, 13,193 landuse areas, 7,583 leisure areas, 3,835 natural areas, 304 water areas, and 65,153 tree nodes.
- OSM building metadata includes 206 building height tags and 3,917 floor-level tags; building parts include 144 height tags and 173 floor-level tags.
- `osmium check-refs` passed with zero missing way-node references. Seventeen area objects had ring-quality warnings and remain explicit QA candidates.
- Osmium's smart extraction peaked at approximately 4.1 GB memory on the GitHub runner. The full PBF is temporary; only the aggregate report and checksums are retained.

The OSM extract is Missouri-only. The 1.5 km context margin crosses into Illinois; Overture supplies cross-border building/transport context, but detailed OSM coverage east of the river is incomplete. Add an Illinois extract only if later visual QA shows that East St. Louis context materially matters.

These counts are for the buffered acquisition and are not exact City-limits counts. Osmium makes ways and relevant multipolygon relations reference-complete but does not geometrically clip objects. The production compiler must still clip against the exact Census polygon, use the strict project coordinate operation, reconcile duplicates, and preserve source provenance. The 4.0 m inverse-projection operation is only used to acquire a generous buffer.

## Compilation and runtime architecture

1. Acquire a pinned Overture release and a dated Geofabrik PBF; acquire the Census city boundary and appropriate 3DEP tiles.
2. Normalize source data offline; preserve source IDs, versions, licenses, timestamps, coordinate operations, and source confidence.
3. Reconcile Overture building/part features with OSM building relations without destructive deduplication.
4. Generate a citywide world dataset with explicit source-height and render-height-estimate fields.
5. Bake spatial tiles. Use finer tiles in dense downtown and larger tiles in lower-density districts; benchmark candidate sizes rather than forcing one global size.
6. Build full and simplified LOD geometry. Merge meshes by material/layer per tile; instance repeated trees, lights, street furniture, and vehicles.
7. Keep semantic identities, navigation edges, and feature metadata in sidecars or indexed records so geometry compression does not erase gameplay identity.
8. Publish local, checksummed static assets. The browser fetches only STL assets; it never calls Overture, OSM, USGS, or City GIS at runtime.
9. Stream tiles around the camera with bounded concurrency, request cancellation, retry/error states, memory budgets, LOD transitions, and deterministic disposal.
10. Validate geometry and visuals using automated top-down renders, footprint overlays, tile-boundary tests, terrain seam tests, and later browser verification.

### Tile-format decision

Do not infer that GLB or 3D Tiles is automatically better. The previous small downtown benchmark found gzip-compressed GLB packages larger than JSON, but it did not benchmark a compact quantized binary mesh format like the successful Milwaukee/Tokyo implementations. Run a representative city sample through:
- current JSON tile payloads;
- compact quantized binary geometry with metadata sidecars;
- GLB/3D Tiles only as a standards/interoperability candidate.

Measure transfer size after gzip/Brotli, request count, decode/parse time, peak memory, geometry precision, draw calls, triangle count, and frame time. Preserve stable feature IDs and semantic metadata in every candidate.

## Three.js performance and troubleshooting references

- Three.js object-count optimization: https://threejs.org/manual/pages/optimize-lots-of-objects.html
- Three.js InstancedMesh: https://threejs.org/docs/pages/InstancedMesh.html
- Three.js BatchedMesh: https://threejs.org/docs/pages/BatchedMesh
- NASA renderer raycast overhead issue and completed fix: https://github.com/NASA-AMMOS/3DTilesRendererJS/issues/416 (fixed by #546).
- NASA renderer duplicate tile parse-queue issue and fix: https://github.com/NASA-AMMOS/3DTilesRendererJS/issues/1618.
- NASA renderer tile reorientation / coordinate-frame and raycast caveats: https://github.com/NASA-AMMOS/3DTilesRendererJS/issues/1114.
- Three.js core raycast traversal issue: https://github.com/mrdoob/three.js/issues/27702.
- PyOsmium documentation and geometry/relations cookbooks: https://docs.osmcode.org/pyosmium/latest/cookbooks/.
- Three Map Terrain docs and tests: https://github.com/whidrubeld/three-map-terrain.
- Milwaukee tile/geometry regression tests: https://github.com/tmoody1973/mke3d/tree/main/pipeline.
- Tokyo compiler and worker-tile implementation: https://github.com/FethiOuerdane/tokyo_full_cities_DT/tree/main/tools/pipeline.

The NASA renderer issue history is a useful example of measuring rather than guessing: an older raycast path incurred significant per-tile overhead, and a later fix reduced an extreme-case raycast from roughly 1.8–2.1 ms to about 0.2 ms. Its issue history also documents duplicate parse-queue requests, transformed tile coordinate frames, and raycast bounds. Three.js InstancedMesh and BatchedMesh are candidates for repeated or same-material geometry, but their actual use should follow STL's per-tile profiling.

## Implementation sequence

1. Expand the source inventory to the City of St. Louis boundary plus a context margin. **Complete.**
2. Run a bounded citywide Overture feature/properties/height coverage audit and a Geofabrik PBF extraction audit; store aggregate reports, not raw source dumps. **Complete.**
3. Build the exact Census-polygon clipper and citywide source compiler, preserving source-specific height semantics and provenance.
4. Integrate 3DEP terrain: use the best available citywide elevation surface as the base and higher-resolution downtown LiDAR as a local refinement.
5. Generate a citywide visual-only bake using the provisional frame anchor and explicit simulated-height provenance.
6. Compare JSON against quantized binary tiles on representative downtown, residential, industrial, riverfront, and park samples.
7. Integrate citywide tile streaming into the existing Three.js runtime, retaining the existing identity, scheduler, cache, and semantic systems.
8. Add dedicated landmark geometry in parallel; Gateway Arch survey control is not a prerequisite for citywide progress.
9. Run CI and automated visual QA; request browser testing only when a new runtime build reaches a stable user-verification checkpoint.

## Primary public references

- Overture data access and GeoParquet querying: https://docs.overturemaps.org/getting-data/
- Overture MapLibre/DuckDB/PMTiles example: https://docs.overturemaps.org/examples/build-a-map/
- Overture PMTiles production warning: https://docs.overturemaps.org/examples/overture-tiles/
- Overture St. Louis regional extract reference: https://research.taylorgeospatial.org/314maps/datasets/overture-buildings.html
- Geofabrik Missouri PBF: https://download.geofabrik.de/north-america/us/missouri/
- Census TIGER/Line: https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html
- USGS National Map downloads: https://www.usgs.gov/the-national-map-data-delivery/gis-data-download
- Milwaukee in Miniature README: https://github.com/tmoody1973/mke3d
- Saint Louis City & Property Lab methods: https://ihelfrich.github.io/st-louis/
- Open City Model methodology and limitations: https://github.com/opencitymodel/opencitymodel
- Microsoft Global ML Building Footprints, height methodology, confidence semantics, and license: https://github.com/microsoft/GlobalMLBuildingFootprints


## Polygon-filtered Overture source snapshot (2026-12-29)

The aggregate inventory is now followed by a reproducible geometry export from Overture release `2026-12-16.0`, using the 2026 Census St. Louis city boundary (GEOID `29510`) and a 1,500 m context margin. The broad WGS84 bbox is used only to select partitions; each source footprint is then classified against the Census polygon in EPSG:26915. Complete source footprints are preserved rather than cut at the city or context edge.

- 161,145 parent buildings and 276 building parts were selected: 121,603 parent footprints fully inside, 232 crossing the city boundary, and 39,310 context buildings. Parts comprise 270 inside and 6 context features.
- The 276 parts link to 86 parent buildings; there are zero missing parent IDs.
- The snapshot contains 1,026,582 geometry vertices, 161,421 valid Polygon/MultiPolygon features, and zero quarantined geometries. CI validates every feature, unique source IDs, OGC:CRS84 coordinate ranges, finite numeric attributes, source JSON Pointers, Overture schema 2.1.0, parent/part references, and both compressed and uncompressed SHA-256 checksums.
- Parent geometry compresses to 16.19 MB; building parts compress to 45 KB. The snapshot and validation report are retained as a GitHub Actions artifact for 14 days. Raw geometry is not committed.
- Within this selected parent set, 139,561 features (86.606%) have positive height attributes: 139,356 Microsoft ML Buildings and 205 OpenStreetMap. The 3,915 positive floor counts are OSM-attributed. The 276 parts have 140 height attributes and 172 floor-count attributes, all OSM-attributed. These are source attributes, not surveyed truth.
- The high-accuracy NAD83 grid `us_noaa_ilhpgn.tif` is unavailable on standard GitHub runners. The research extractor therefore uses PROJ's documented 4 m NAD83/WGS84 fallback for source geometry classification and stores that uncertainty on every feature. The Census boundary itself is projected within the same NAD83 datum. This is adequate for a visual research extract with explicit uncertainty, not a legal parcel determination or the strict production EPSG:6344 bake.

This source snapshot is the first full-coverage building input for the city compiler. It does not replace the canonical world dataset or browser runtime. The next compiler stage must reconcile Overture and OSM building identities, apply the strict project CRS transform, integrate citywide terrain, and create deterministic multi-resolution tiles. Height selection must preserve the source hierarchy above: the 139,356 ML heights remain low-confidence visual massing candidates with no height-confidence score; OSM height tags remain community-mapped, not surveyed by default.


## OSM geometry and topology snapshot (2026-12-29)

The Geofabrik Missouri smart extract has now been converted with Osmium into a filtered, topology-preserving semantic source snapshot. Osmium performs the PBF-to-GIS conversion; STL then applies its tag allowlist, projected context classification, and deterministic gzip packaging.

- The export contains 289,815 valid point/line/polygon features and 1,869,288 vertices. The compressed feature asset is 19.95 MB; the separate relation asset is 339 KB. The parser quarantine is empty. The raw 179.65 MB GeoJSONSeq intermediate and PBF are temporary and are not retained in the artifact.
- Layer counts include 69,276 transportation lines, 1,285 railway lines, 57,717 building areas, 284 building parts, 13,190 landuse features, 15,617 leisure features, 7,533 natural features, 65,177 vegetation features, 419 water areas, 283 waterways, 20,185 amenities, 25,020 barriers, and additional transit, power, landmark, shop, man-made, and aeroway features.
- The 70,526 network ways retain source node IDs; all exported network way node sequences align with their line geometries (zero alignment errors). Road and railway ways retain full source geometry for graph construction; other context layers are clipped to the 1,500 m context polygon. Addresses, contact fields, phone/email, usernames, user IDs, and changeset metadata are excluded.
- The separate relation file preserves 818 turn restrictions, 235 route relations, and 37 route_master relations with member roles. 813/818 restrictions have complete member references; 5 are incomplete. 113/235 routes and 36/37 route_master relations are complete. Incomplete relations remain in the snapshot with missing members listed, but must not be applied as routing constraints until resolved. The smart extract guarantees way and multipolygon completeness, not full route-relation completeness.
- Osmium emitted 17 `Could not build area geometry` warnings. The preflight independently found 17 area ring-quality warnings, while reporting zero invalid area-ring node references and zero invalid highway-way node references. The 289,815 emitted features all pass geometry validity, CRS84 bounds, tag allowlist, stable identity, topology alignment, and checksum validation. The 17 warning-affected source areas are explicitly not counted as exported geometry.
- The source PBF is the Geofabrik Missouri snapshot last modified 2026-12-28 23:59:29 UTC (202,867,146 bytes); the smart city/context extract is 10,030,281 bytes. The filtered geometry snapshot is ODbL-1.0 and retained as a 14-day GitHub Actions artifact, not committed as raw PBF or runtime data.

### Overture-to-OSM building reconciliation evidence

The two independent building sources are now joinable by their persistent OSM object IDs. The Overture snapshot contains 57,975 OSM-attributed geometry source IDs (57,839 ways and 136 relations). 57,349 (98.92%) match a current OSM building feature in the Geofabrik extract. Of those matched pairs, 57,210 have identical footprints (intersection-over-union = 1.0); 139 differ, 12 of them below 0.8 IoU. 137 current OSM object versions are newer by one to three versions; 79 version changes retained identical geometry, while 58 also changed geometry. A further 81 geometry differences occur despite the same recorded object version and should remain in the audit set.

There are 626 Overture OSM source IDs absent from the current PBF building export. Preserve those Overture features and their source provenance; do not delete them merely because the newer PBF does not contain the old ID. Conversely, 368 current OSM building IDs have no exact Overture OSM source-ID match. A spatial audit found 222 overlap candidates against Overture footprints (41 at IoU >= 0.8 and 181 between 0.5 and 0.8), while 146 had low/no overlap (81 inside the city, 64 context, 1 crossing). Of the 222 overlap candidates, 214 overlap Microsoft ML-derived Overture footprints and 8 overlap OSM-derived Overture footprints. These are candidate correspondences, not proof of identity: only exact source-ID matches are automatically joined; spatial matches must remain separate/flagged unless stricter evidence supports a merge. The 146 low/no-overlap OSM footprints are candidates for supplemental geometry after a duplicate and building-part check. For building parts, 275/276 Overture IDs match current OSM; 9 additional OSM parts remain candidates.

### Reconciliation policy for the compiler

1. Join exact OSM object IDs first. Enrich the Overture feature with whitelisted OSM tags and source version metadata without replacing its geometry or original provenance.
2. Keep all 626 Overture features whose OSM source IDs are absent from the newer PBF. Mark the OSM reference stale/unresolved; do not delete or silently remap it.
3. Treat spatial overlaps without an exact source-ID match as review candidates. Never merge geometry solely on IoU >= 0.5. High-overlap candidates may be used for tag enrichment only after checking building class, area ratio, and part/parent semantics.
4. Evaluate the 146 low/no-overlap OSM buildings and 9 OSM-only parts as supplemental footprints. Add them only after checking for nearby Overture structures and preserving their lower-confidence community-mapped provenance.
5. Build the pedestrian/vehicle graph from the 70,526 node-aligned network ways. Apply only complete turn restrictions; keep incomplete relations in the data for future reconciliation, not in active routing rules.

This is a research reconciliation stage. No building sources have been merged into the canonical EPSG:6344 world dataset or browser runtime yet.
