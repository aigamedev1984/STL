# Road Surface Baseline Audit

**Programme:** [Production Road Surface Engineering Programme](ROAD_SURFACE_PRODUCTION_PROGRAM.md)  
**Stage:** 0 — baseline and defect reproduction  
**Repository baseline:** `main` at audit time  
**Scope:** Source inspection and existing automated-test review. This report does not claim that the known field defects have been independently browser-reproduced during this audit.

## Executive finding

The current implementation contains structural causes for both reported symptoms:

1. **Road overlaps:** the renderer constructs independent road ribbons for every feature and then renders junction polygons in a separate mesh group. It does not trim or subtract the road ribbons at junction boundaries. The junction polygon is therefore an overlay, not a replacement for the intersecting road geometry.
2. **Terrain anchoring compromise:** individual ribbon edge vertices are sampled from the terrain function, but the resulting road quads are not subdivided at the terrain mesh's grid-cell/diagonal boundaries. The terrain sampler is piecewise triangular, so a road quad can interpolate across a different surface than the terrain mesh. Junctions are even less constrained: only their polygon vertices are sampled, then a triangle fan interpolates across the polygon.

These findings align with the repeated regression pattern reported during browser QA: suppressing or changing junction patches can remove visible bumps while restoring overlaps, and separately sampling road/junction vertices does not guarantee that the rendered triangles conform to the terrain triangles.

## Inspected implementation

### Runtime road geometry — `src/world/roadPreview.ts`

Observed behavior:

- `drapedPath` subdivides source centerline segments to a maximum nominal length of 6 m.
- Each sampled centerline point generates left/right offset edge coordinates using a miter calculation with a 2.5 half-width cap.
- The renderer samples terrain height independently at the left and right edge vertices.
- Each pair of consecutive samples becomes two triangles (a quad).
- Road meshes are batched by road class, not by connected road-surface component.
- Every source feature is rendered as a ribbon; there is no junction-boundary clipping or polygon subtraction in this renderer.
- Junctions are rendered in a separate set of meshes. Their polygon vertices are sampled once, then triangulated as a fan.
- Junction vertex height receives an additional 0.015 m beyond the road clearance.
- Road and junction materials use different polygon-offset settings and different render orders.

Relevant constants:
- Maximum nominal draped centerline segment length: 6 m.
- Road surface clearance: 0.3 m.
- Maximum miter multiplier: 2.5.

Consequences:
- A 6 m spacing limit does not ensure that road triangles follow terrain triangle boundaries.
- A junction fan can span multiple terrain cells and diagonals.
- A separate junction surface cannot remove overlapping underlying road triangles.
- Render order and polygon offset can change which surface wins visually, but do not create a single non-overlapping surface.

### Terrain geometry — `src/world/terrainPreview.ts`

Observed behavior:

- Terrain is rendered as a regular grid.
- Each grid cell is split into two triangles along the top-right to bottom-left diagonal.
- `sampleHeight` uses the same piecewise triangular interpolation formula for point queries.
- The point sampler is therefore consistent with the terrain mesh at sampled points.

Important distinction:

The sampler is not itself the primary defect. The problem is that the road and junction meshes connect those sampled points using their own triangles, whose edges generally do not coincide with the terrain grid's triangle edges. Matching elevations at a mesh's vertices does not guarantee that its triangle interiors lie on the terrain surface.

### Offline road compiler — `scripts/world/compile_citywide_osm_road_tiles.py`

Observed behavior:

- Original OSM ways and node identities are preserved in topology assets.
- Junction candidate records are generated from shared source nodes and road references.
- The compiler constructs a convex hull from road-edge points around a node.
- It emits a polygon record for that hull, alongside the original road fragments.
- The polygon is not a Boolean union of the full connected road corridors.
- The original way geometries remain in the package.

Consequences:

- A convex hull can include areas that are not part of the true road surface.
- The junction polygon does not trim the road fragments it overlays.
- A node with multiple distinct way references is not necessarily a multi-arm intersection; way splits/continuations can also create shared nodes. The compiler's geometry must be validated against actual corridor connectivity and arms, not just a count of distinct ways.
- Current level grouping compares `layer`, `bridge`, and `tunnel` values. This is a useful conservative signal but does not yet represent a complete explicit vertical-connectivity model, including unknown/ambiguous cases and bridge/tunnel transitions.

### Existing runtime tests — `tests/runtime/roadPreview.test.ts`

Current tests cover:
- Road-class batching and width defaults.
- A simple sloped sampler and long-segment subdivision.
- A single bent centerline's miter coordinates.
- A small four-vertex junction fan.
- Explicit width and lane-derived width.
- NoData and out-of-grid sample handling.
- MultiLineString and invalid input behavior.

Missing critical tests:
- Road ribbon/junction positive-area overlap.
- Corridor union and constrained triangulation.
- Concave junction boundaries and holes.
- Acute/skewed multi-arm intersections.
- Shared-node way continuations versus actual intersections.
- Two roads crossing in XY but separated by bridge/tunnel/layer.
- Road triangles crossing terrain grid-cell and diagonal boundaries.
- Terrain residual at triangle interiors, not just sampled vertices.
- Road/terrain tile-edge continuity.
- Deterministic citywide surface package output.
- Geometry coverage against source centerlines and widths.

## Baseline defect model

| Symptom | Structural cause in current pipeline | Required correction |
|---|---|---|
| Road overlaps return when junction bumps are removed | Full ribbons remain beneath separate junction overlays | Replace ribbons + overlays with unified corridor surface components |
| Circular/patch-like junction artifacts | Junctions are independent polygon surfaces with special render order/offset | Remove patch rendering from final road surface path |
| Road edges float or sink on uneven terrain | Road quad triangles do not conform to terrain triangle boundaries | Split/conform road mesh against authoritative terrain triangles |
| Junction surface differs in height from adjoining roads | Junction fan is independently sampled and has an extra 0.015 m offset | One conformance path and one clearance policy |
| False filled areas around junctions | Convex hull is used instead of actual polygon union | Robust union of corridor polygons with boundary/hole preservation |

## Stage 0 fixture requirements

The following deterministic fixtures are required before algorithm work proceeds:

1. Straight road on flat terrain.
2. Straight road crossing a terrain grid-cell edge.
3. Road crossing the terrain cell's diagonal.
4. Curved road crossing multiple terrain cells.
5. T-junction with three distinct arms.
6. Four-way junction with unequal widths.
7. Acute-angle junction.
8. Skewed/offset junction.
9. Two source ways sharing a continuation node (not a true intersection).
10. Cul-de-sac / dead end.
11. Two roads crossing in XY at different vertical levels.
12. Bridge-to-ground transition.
13. Tunnel segment and portal transition.
14. Junction centered on a 500 m tile edge.
15. Long road crossing multiple tile boundaries.
16. Dense multi-road intersection.
17. NoData terrain edge case.
18. Steep terrain with a road crossing both terrain triangle orientations.

The known field QA location at 7336 Hampshire Dr must remain a browser regression location, but the synthetic fixtures must cover the full defect space independently of that one address.

## Stage 0 conclusion

The baseline supports the programme's selected direction: a grade-aware unified road-corridor surface compiler, with constrained triangulation and explicit terrain-triangle conformance.

Do not attempt another cap-size, render-order, or polygon-offset adjustment as the systemic fix. Such changes may alter the appearance of the symptom without removing the overlapping geometry or guaranteeing terrain conformity.

No production code or deployed assets were changed as part of this audit.
