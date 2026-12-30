# Road Surface Stage 1 — Geometry Benchmark Harness

**Status:** Harness implemented; CI execution pending. No production renderer, road assets, or runtime dependencies are changed.

## Purpose

Establish a repeatable correctness baseline for the selected candidate pipeline before implementing a citywide surface compiler:

1. Construct width-aware corridors from centerlines.
2. Union corridors into one same-grade surface.
3. Triangulate the resulting polygon while respecting exterior and interior rings.
4. Measure geometry validity, area coverage, exterior leakage, deterministic output, and a control triangulator.

The benchmark is deliberately offline and synthetic at this first increment. It is not a claim that the candidate is ready for citywide use or that synthetic fixtures reproduce every OSM topology case.

## Existing dependency decision

The repository already pins `shapely==2.2.0` in `requirements-research-osm.txt`. The benchmark uses that existing offline dependency and its GEOS-backed constrained Delaunay operation. It adds no package and no browser dependency. Exact installed Shapely and GEOS versions are included in the report.

## Fixture coverage

- Four-way, T, acute, skewed multi-arm, and short-segment junctions.
- Curved centerline corridor.
- Closely spaced parallel roads, to ensure the union does not fill the non-road gap.
- Polygon with an interior hole, to verify constrained triangulation preserves holes.
- Deterministic normalized-WKB hashing across repeated builds.

## Measurements

For each fixture the report records raw corridor pairwise overlap area, union validity and component count, union area, constrained triangle count/area, absolute area error, triangle area outside the surface, invalid triangles, an unconstrained triangulation control, and a normalized geometry hash.

The unconstrained control retains only triangles fully covered by the surface. This is intentionally conservative: missing area is recorded rather than silently clipping triangles and disguising boundary violations.

## Interpretation and limitations

- This stage tests the polygon union and triangulation primitives, not the complete grade classifier, source-way provenance map, tile clipping, or terrain conformity.
- The fixture suite does not yet sample the live citywide OSM export. A representative OSM-node benchmark is a required follow-on before Stage 1 can close.
- Buffer join/cap parameters are explicit experiment settings, not approved production width policy.
- Flat caps avoid introducing round endpoint disks; topology-driven continuity is evaluated separately.
- A green CI run validates only the encoded assertions. It does not replace visual inspection or citywide validation.

## Acceptance for this harness

All fixtures must yield valid finite unions; repeated geometry hashes must match; constrained triangulation must have no invalid triangles, no exterior area, and area error within the strict fixture tolerance; the parallel-road fixture must remain two components; and the hole fixture must preserve its interior void.

## Next experiment

After CI reports the synthetic baseline, extend the harness to consume a bounded, provenance-preserving sample of the pinned OSM export, stratified by junction degree, arm angle, road class, and grade tags. Benchmark candidate union/triangulation on those real source geometries and record time/memory before selecting the production implementation.
