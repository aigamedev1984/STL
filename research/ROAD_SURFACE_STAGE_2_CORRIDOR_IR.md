# Road Surface Stage 2 — Corridor and Grade-Aware Topology IR

**Status:** Complete and merged in PR #257; citywide CI validation passed  
**Scope:** Offline research/compiler product only. No production road assets or browser runtime are changed.

## Purpose

Stage 2 separates the authoritative logical road network from the renderable corridor surface graph. The compiler emits one deterministic corridor record per eligible source highway way and one junction record per shared source node. A surface compiler can later union compatible corridor polygons without losing source identities, node sequences, tags, or road-to-surface provenance.

## Inputs and provenance

- Input is the validated citywide OSM semantic feature export, not an unpinned live API.
- Source provider and ODbL-1.0 license are required and retained.
- The compressed feature asset checksum is verified before scanning.
- Only OSM way line features in the transportation layer with a highway tag are candidates.
- A source way must have a numeric OSM identity, a node-aligned geometry, and one coordinate per ordered source node ID.
- Non-network sibling records are ignored. Invalid or unaligned network line records are recorded in a quarantine sidecar rather than silently converted.
- CRS84 coordinates are transformed with the repository's non-ballpark EPSG:6344 operation and translated into the existing provisional local simulation frame. This is not the resolved production world origin.

## Version 1.0.0 assets

### corridors.jsonl.gz

One record per eligible OSM highway way:
- Stable `corridor_id` and complete source object identity/version/timestamp/snapshot provenance.
- Original ordered OSM node IDs.
- Full projected source centerline coordinates; no snapping, simplification, or centerline movement.
- Road class and every tag retained by the validated OSM export allowlist (the export already excludes addresses and personal/contact fields).
- Operational status distinguishing current/unspecified roads from proposed, planned, and under-construction corridors. Non-operational source ways remain in the IR and are not discarded.
- Width in metres with explicit evidence:
  - `explicit_width_tag`: parsed source width tag;
  - `lane_count_estimate`: lane count multiplied by the documented 3.2 m estimate;
  - `highway_class_default`: low-confidence class default.
- Grade signature and classification.
- Start/end node IDs, closed-way flag, and node count.

### junctions.jsonl.gz

One record per source node shared by at least two distinct eligible ways:
- Exact OSM node identity and one shared projected position.
- All grade-signature groups at that node.
- Corridor IDs and arm records with source node index, adjacent node identity, direction, vector, and length.
- Explicit connection status.

### quarantine.jsonl.gz

Source way IDs and deterministic exclusion reasons for network line features whose geometry cannot safely enter the corridor IR. Quarantine is part of the product, not a silent omission.

### manifest.json

Declares schema/compiler version, source PBF/extract/feature hashes, ODbL attribution, projected frame, width and grade rules, shared-node tolerance, record counts, quarantine counts, and compressed/uncompressed hashes and byte counts for every sidecar.

## Grade classification policy

The IR preserves the normalized `layer`, `bridge`, and `tunnel` signature independently of its classification.

- `ground`: known layer 0, bridge=no, tunnel=no.
- `bridge`: recognized positive bridge values (including `boardwalk`, `viaduct`, `aqueduct`, `suspension`, `cantilever`, and `trestle`), tunnel=no, with a valid layer value.
- `tunnel`: recognized positive tunnel values (including `culvert`, `building_passage`, and `avalanche_protector`), bridge=no, with a valid layer value.
- `layer`: known non-zero layer with bridge=no and tunnel=no.
- `ambiguous`: unknown/malformed layer or bridge/tunnel state, or conflicting bridge+tunnel tags.

Only members with the same complete grade signature are grouped together. Ambiguous groups are never marked as union candidates. If a source node is shared by more than one grade signature, the node is explicitly marked `cross_grade_shared_node`; a single-way group at such a node is marked `grade_conflict_do_not_union`. A multi-way group with a known shared grade is a `same_grade_connection_candidate`, not an assertion that all real-world vertical semantics are perfect.

This conservative classification is a rendering-surface safety policy. It does not rewrite OSM's logical graph or infer connectivity from XY proximity.

## Validation and tests

The unit suite verifies:
- Three ground corridors sharing a source node are grouped as one same-grade connection candidate.
- A bridge sharing the same XY source node remains in a separate grade group and is not joined to ground roads.
- Explicit width, lane-count estimate, and class-default provenance remain distinguishable.
- Unaligned source ways are quarantined.
- Non-transport sibling records do not shadow eligible network geometry.
- Repeated builds produce identical compressed sidecar hashes.
- Source checksum mismatches fail closed.
- Every output sidecar passes compressed/uncompressed integrity and record-count validation.

The citywide workflow runs these tests, then builds and validates the IR against the same pinned OSM export used by the Stage 1 geometry benchmark. The resulting citywide sidecars are retained as a short-lived CI artifact, not committed as production assets.

## Citywide validation results

GitHub Actions run `52652941181` passed all unit, source snapshot, citywide geometry/topology/checksum, benchmark, IR build, and IR validation steps using the pinned Missouri PBF SHA-256 `d69095b924c82e522aeeb1fae1f7cef50839e4bf199c63f982e6c17c4bb21339`.

- 69,305 aligned highway corridors compiled; 0 quarantined features.
- 104,323 shared source nodes and 106,476 grade groups.
- 2,152 shared nodes have multiple grade signatures.
- Maximum projected position spread at shared source nodes: 0.0 m.
- Width evidence: 381 explicit width tags, 5,795 lane-count estimates, 63,129 highway-class defaults.
- Grade classes: 103,914 ground, 1,632 bridge, 455 tunnel, 452 layer-specific, 23 ambiguous.
- Junction statuses: 102,268 same-grade connection candidates, 4,185 grade-conflict do-not-union groups, 23 ambiguous do-not-union groups.
- Corridor sidecar: 10,709,382 compressed bytes (69,305 records).
- Junction sidecar: 16,381,702 compressed bytes (104,323 records).
- Quarantine sidecar: 20 compressed bytes (0 records).
- Full CI source + IR artifact: `stl-citywide-osm-geometry-snapshot`, artifact ID `18198929592`, 47,171,440 bytes, 14-day retention.

## Known limitations / next gates

- Width defaults and lane estimates are visual-massing inputs, not surveyed carriageway widths. They need later calibration and explicit uncertainty treatment.
- OSM bridge/layer/tunnel tags can be incomplete or inconsistent. Ambiguous records are kept separate; later QA must quantify and review quarantines and grade conflicts.
- The IR currently stores source centerlines and junction arms, not corridor polygons.
- It does not perform polygon buffering, union, repair, triangulation, terrain draping, or 500 m surface tiling.
- The citywide build must account for every network line record as eligible or quarantined. Any duplicate identities or shared-node position disagreement above 0.05 m fail the build.
- Full connected-component scale, memory, tile seams, and terrain-conformance validation remain open.

## Next stage

Stage 3 will construct width-aware corridor polygons from this IR, union only compatible grade groups, preserve holes/non-road areas, create source-way-to-surface mappings, and use constrained triangulation. It must include dense connected-component scaling and geometry validity/coverage tests before any runtime integration.
