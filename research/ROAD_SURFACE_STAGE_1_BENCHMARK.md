# Road Surface Stage 1 — Geometry Benchmark Harness

**Status:** Synthetic correctness baseline passes in GitHub Actions; real OSM sampling and city-scale performance measurements remain open. No production renderer, road assets, or runtime dependencies are changed.

## Purpose

Establish a repeatable correctness baseline for the selected candidate pipeline before implementing a citywide surface compiler:

1. Construct width-aware corridors from centerlines.
2. Union corridors into one same-grade surface.
3. Triangulate the resulting polygon while respecting exterior and interior rings.
4. Measure geometry validity, area coverage, exterior leakage, deterministic output, and a control triangulator.

The benchmark is offline. It combines synthetic fixtures with a bounded source-derived OSM preview sample. It is not a claim that the candidate is ready for citywide use or that the preview sample represents all St. Louis topology cases.

## Existing dependency decision

The repository already pins `shapely==2.2.0` in `requirements-research-osm.txt`. The benchmark uses that existing offline dependency and its GEOS-backed constrained Delaunay operation. It adds no package and no browser dependency. Exact installed Shapely and GEOS versions are included in the report.

## Fixture coverage

- Four-way, T, acute, skewed multi-arm, and short-segment junctions.
- Curved centerline corridor.
- Closely spaced parallel roads, to ensure the union does not fill the non-road gap.
- Polygon with an interior hole, to verify constrained triangulation preserves holes.
- Deterministic normalized-WKB hashing across repeated builds.
- Six source-derived OSM preview junction groups, each with four or five incident features and retained OSM source record IDs. Shared connector positions are reconstructed from each feature's fractional connector location and checked against a 5 cm tolerance.

## Measurements

For each fixture the report records raw corridor pairwise overlap area, union validity and component count, union area, constrained triangle count/area, absolute area error, triangle area outside the surface, invalid triangles, an unconstrained triangulation control, and a normalized geometry hash.

The unconstrained control retains only triangles fully covered by the surface. This is intentionally conservative: missing area is recorded rather than silently clipping triangles and disguising boundary violations.

## Initial CI findings (2026-12-30)

The first corrected CI run passed all synthetic geometry assertions using Shapely 2.2.0 and GEOS 3.14.1:

- All seven corridor/polygon fixtures produced valid geometry and deterministic normalized-WKB hashes.
- Constrained Delaunay triangulation had zero invalid triangles, zero measured exterior area, and zero area error across all fixtures.
- The acute-junction fixture demonstrates why unconstrained triangulation is not an acceptable production shortcut: keeping only fully contained unconstrained triangles left a **31.85849011 m²** coverage deficit (398.28301979 m² surface; 366.42452968 m² retained triangles). Constrained triangulation covered the complete surface with six triangles.
- The four-way cross had 64 m² of pairwise overlap among its raw buffered corridors, then produced one valid unified surface of 896 m².
- The close-parallel fixture remained two components, so the union did not bridge the non-road gap.
- The polygon-with-hole fixture retained its 224 m² hole and triangulated its 976 m² surface exactly.
- Iterative pairwise union and GEOS unary union produced zero symmetric-difference area on all corridor fixtures. The run recorded a process peak RSS of 45,764 KiB. Per-fixture operations were sub-millisecond on these tiny synthetic inputs; the measurements are too small to establish city-scale performance or choose a union strategy.

The second CI run also measured per-stage buffering, union, and triangulation time. For example, the four-way fixture took 0.2563 ms to buffer, 0.1048 ms for unary union, and 0.1882 ms for constrained triangulation. These timings are fixture-scale only and must not be extrapolated to citywide workloads.

These results support **Shapely/GEOS union + constrained Delaunay** as the leading Stage 1 candidate. They do not yet establish a final production selection: source-derived OSM junctions, grade-separated cases, citywide runtime, and memory scaling still need measurement.

## Source-derived OSM preview sample

The benchmark now includes six at-grade geometry stress groups extracted from the existing `public/data/roads-preview.454906977271a998.json` preview asset. The source subset is OpenStreetMap, ODbL-1.0, snapshot `2026-12-05`, in EPSG:6344. It contains 28 unique OSM road features across six connector groups, covering primary, tertiary, residential, and service streets. Each feature retains its OSM record ID, preview feature ID, road class, connector fraction, and projected centerline coordinates.

The sample is deliberately restricted to the Arch-centered preview extent. It is not a citywide sample and is not the current citywide PBF export. The preview's connector IDs are useful for selecting shared endpoints, but this geometry-only test does not prove grade classification or replace the authoritative OSM node graph. Road widths in this sample use the compiler's documented class defaults because the preview asset does not carry the full source tag set.

### OSM preview benchmark findings (2026-12-30)

The source-derived sample also passed in GitHub Actions with Shapely 2.2.0 / GEOS 3.14.1:

- All six connector groups (28 source OSM features) passed the 5 cm shared-node-position check; observed maximum spread was 0.0 m at the report precision.
- Constrained triangulation produced zero invalid triangles, zero exterior area, and zero area error in all six groups.
- The unconstrained control failed to cover three of the six groups: measured deficits were 248.85374234 m², 100.29677616 m², and 345.22017204 m². This is a direct source-derived demonstration that filtering ordinary Delaunay triangles by containment can leave large road-surface holes.
- The sample's largest observed constrained triangulation in this run used 115 triangles. The entire benchmark process peaked at 45,196 KiB RSS. These are preview-scale measurements only.

This strengthens the choice of constrained triangulation for the next engineering stage. It does not close Stage 1: the source snapshot is an Arch-centered preview, and no citywide OSM PBF sample or grade-separated fixture has yet been benchmarked.

## Interpretation and limitations

- This stage tests the polygon union and triangulation primitives, not the complete grade classifier, source-way provenance map, tile clipping, or terrain conformity.
- The fixture suite now samples the existing Arch-centered OSM preview asset, but it does not yet sample the live citywide OSM export. A representative citywide OSM-node benchmark is a required follow-on before Stage 1 can close.
- Buffer join/cap parameters are explicit experiment settings, not approved production width policy.
- Flat caps avoid introducing round endpoint disks; topology-driven continuity is evaluated separately.
- A green CI run validates only the encoded assertions. It does not replace visual inspection or citywide validation.

## Acceptance for this harness

All fixtures must yield valid finite unions; repeated geometry hashes must match; constrained triangulation must have no invalid triangles, no exterior area, and area error within the strict fixture tolerance; the parallel-road fixture must remain two components; and the hole fixture must preserve its interior void.

## Next experiment

Next, extend the harness from the Arch-centered preview to a bounded, provenance-preserving sample of the pinned citywide OSM export, stratified by junction degree, arm angle, road class, and grade tags. Benchmark candidate union/triangulation on those real source geometries and record time/memory before selecting the production implementation.
