# Citywide bridge identification

## Scope and evidence tiers

The bridge inventory is compiled from the complete validated Saint Louis OpenStreetMap snapshot (the same city boundary and 1,500 m context margin used by the road and water packages). It contains two deliberately separate evidence classes:

1. **Explicit OSM bridges** — highway ways with a positive `bridge=*` value. These retain the complete source way geometry because the source tag applies to that way. Their confidence is `source_tagged`.
2. **Inferred road-water crossings** — road centerline portions that geometrically intersect mapped water surfaces. These are exact clipped line geometries, not whole-road labels. They retain the intersecting water source IDs and any existing `bridge` tag (including `bridge=no`) so conflicting source evidence remains visible. Their confidence is `geometric_candidate`, not independently verified bridge construction.

Tunnel-tagged ways are excluded from inferred bridge candidates. A minimum 1 m crossing length suppresses point touches and numerical slivers. Explicit bridge tags remain in the inventory even if a water surface is not mapped beneath the structure.

## Water geometry used for crossing detection

The crossing scan uses the same water classification policy as the citywide water compiler:

- Mapped water-area polygons are preserved.
- Linear waterways are buffered using a valid OSM `width` tag when available, otherwise the documented category cartographic width.
- Wetlands are not treated as open-water surfaces.
- Water feature IDs are retained as evidence on every inferred crossing.

This means a geometric candidate is evidence that a mapped road centerline traverses mapped open-water geometry. It is not a claim that every crossing has a bridge deck: culverts, fords, missing water boundaries, tagging errors, and map alignment can create false positives. Candidate status is therefore kept distinct from source-tagged bridges.

## Output and provenance

The offline compiler writes `citywide-bridge-inventory/manifest.json` and a deterministic gzip JSONL inventory. Each record includes:

- stable OSM road way ID and original OSM object ID;
- classification and confidence tier;
- exact projected local geometry and span length;
- road name/class, bridge tag and layer when present;
- intersected water source IDs for inferred candidates;
- ODbL-1.0 source attribution and snapshot checksum.

The inventory is a separate semantic layer: source road geometry, OSM tags, and road topology are never rewritten. Inferred records identify only the crossing portion of the road. The inventory is staged alongside the citywide road and water assets for later runtime bridge rendering and gameplay use.

## Validation

- Unit tests cover explicit bridge retention, exact clipped crossing geometry, tunnel exclusion, non-crossings, conflicting `bridge=no` evidence, and deterministic ordering.
- The full source workflow scans the complete city export, compiles the inventory, and verifies its compressed and decompressed checksums and record schema.
- The deployment workflow refuses a current main-branch citywide package without the validated bridge inventory.

## First full-city inventory result

The first end-to-end compile was validated against the latest successful full-city OSM source artifact (snapshot SHA-256 `d69095b924c82e522aeeb1fae1f7cef50839e4bf199c63f982e6c17c4bb21339`). It scanned 69,305 road ways and 1,089 water features and produced:

- 962 source-tagged explicit OSM bridge ways.
- 281 inferred road-water crossing candidates.
- 1,243 bridge records across 1,243 unique road ways.

These counts describe that exact source snapshot and may change on the next fresh source scan. They are inventory counts, not a claim that all 281 geometric candidates are confirmed bridge structures.

## Runtime beam-bridge construction

The browser runtime consumes the validated inventory as a separate semantic layer and streams nearby structures with the city map. No reusable, source-verified 3D bridge models were present in the inventory, so the runtime uses a consistent beam-bridge fallback:

- Asphalt deck follows the exact source-tagged bridge way or exact inferred water-crossing centerline.
- Deck width is selected from the OSM highway class, with a conservative fallback for unknown classes.
- Deck ends meet the terrain-conformed road surface at the inventory geometry endpoints; a shallow raised profile clears the mapped water surface between them.
- Two longitudinal structural beams and paired safety rails make the crossing legible as a bridge rather than a road ribbon.
- Geometry is created only for nearby bridge records and disposed when the camera moves away; source records remain immutable.
- Runtime metadata retains source way ID, bridge classification, and confidence. Explicit OSM bridge tags remain distinct from geometric water-crossing candidates.

The inventory's inferred candidates remain candidates: the visual beam-bridge treatment is a deliberate gameplay/map presentation decision, not a new claim that each candidate was independently surveyed as a bridge. Terrain samples are required at both ends; records without defensible endpoint terrain are skipped rather than assigned invented elevations. Decks use the current temporary simulation frame and are disabled if their anchor does not match the citywide terrain.


## Physical bridge structure de-duplication

An OSM way is evidence for a mapped road/path segment, not automatically a distinct physical bridge. The source inventory retains every source record and its provenance, while the runtime renderability policy prevents access geometry from becoming duplicate bridge decks:

- Consecutive, endpoint-connected road ways with matching road name, highway class, bridge tag, and layer are joined into one render geometry when they form a simple, near-collinear continuation. Original OSM ways remain separate source records and are listed in `render_component_way_ids`.
- Parallel footway/path/cycleway ways within 15 m of, and substantially following, a vehicle bridge alignment are treated as bridge-side access/sidewalk components rather than independent bridge decks. Standalone pedestrian bridges without a nearby vehicle bridge remain renderable.
- Stair (highway=steps) ways are retained in the inventory but are not rendered as independent bridge decks.
- Construction and proposed ways are retained for audit but excluded from the current physical bridge layer.
- Footway, cycleway, path, pedestrian, and bridleway ways that run parallel within 8 m of a vehicle bridge for at least 55% of their length are treated as components of that road bridge, not extra structures.
- Near-identical vehicle ways with the same road name, within 3 m and substantially overlapping, are consolidated into one deck. Clearly separated carriageways remain separate structures (so two real bridge decks can still be shown).
- Nearby, substantially overlapping ways with the same pedestrian-route name are consolidated to one representative deck. Its width expands to cover the mapped parallel components; the source records remain intact.
- Standalone pedestrian/cycle bridges remain renderable, with pedestrian-scale widths (typically 2.0–3.0 m) rather than the vehicle-road fallback.
- Vehicle bridge ways remain distinct when the source geometry indicates separate alignments. The system does not fabricate three decks merely because three path/road ways happen to be tagged as bridges.

This is a conservative cartographic structure interpretation, not proof of exact structural abutments. Renderability and suppression reasons are stored per record so the policy can be audited and refined without deleting OSM evidence.

## Bridge-to-water clearance invariant

Bridge decks are sampled along their full centerlines at no more than 1 m spacing. At each sample inside a resident mapped water polygon, the deck profile is raised to at least 0.75 m above the highest applicable water surface. At each valid terrain sample beneath the span, the deck is also kept at least 0.40 m above terrain. Endpoint deck elevations are independently clamped to the same clearance above water while retaining at least 0.34 m above sampled terrain. The deck camber is calculated to satisfy all interior terrain and water clearance samples, rather than using a fixed rise based only on span length. When water tiles stream in or out, nearby bridge meshes are rebuilt against the updated water-surface set.

The paired invariant is therefore: rendered water is below its sampled shoreline, and rendered bridge deck is above every mapped water surface it crosses. This does not model river hydraulics, floodplains, bridge design codes, or surveyed structural elevations.
