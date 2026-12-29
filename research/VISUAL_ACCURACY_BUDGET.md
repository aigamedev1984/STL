# Player-visible geographic accuracy budget

**Status:** proposed engineering acceptance policy for the game world. It is not a survey specification and does not certify any source dataset as ground truth.

## Purpose

STL is a playable visual simulation, not a cadastral, engineering, or survey product. Geographic data should be judged by the visible and gameplay consequences of its errors. A single global metre tolerance is inappropriate: the same displacement can be obvious beside the player and imperceptible in the distant skyline.

Keep three concepts separate:

1. **Source accuracy:** what the source provider claims or what independent comparisons measure.
2. **Geometric accuracy:** how closely the compiled geometry represents the source geometry.
3. **Player-visible accuracy:** whether the resulting scene looks coherent at the camera distances and interactions the game supports.

Never turn a game acceptance threshold into a claim about source accuracy. Preserve source provenance, uncertainty, and validation measurements independently of visual corrections.

## Screen-space interpretation

For a perspective camera, approximate projected error using:

`pixelsPerMetre = viewportHeightPx / (2 * distanceM * tan(verticalFovRadians / 2))`

`projectedErrorPx = worldErrorM * pixelsPerMetre`

This is a pinhole-camera approximation. It does not account for occlusion, orientation, geometry shape, antialiasing, temporal movement, or depth-dependent visibility. Use conservative distance to the nearest relevant visible geometry, not merely distance to the tile centre.

At 1080p and a 60-degree vertical field of view, one metre of lateral error is approximately 46.8 pixels at 20m, 18.7 pixels at 50m, 9.4 pixels at 100m, and 1.9 pixels at 500m. Therefore, the visibility of small dimensional errors changes with distance. Keep geographic identity and placement stable at every distance; relax only the rendering detail and harmless dimensional variation that cannot change the recognizable city layout. Reuse the screen-space LOD policy in `TILE_LOD_SELECTION_POLICY.md` for mesh/resource detail, not as permission to distort geography.

Suggested visual budgets below are engineering starting points. They require browser inspection and can be tuned for the actual camera, resolution, target hardware, and art direction.

## Geographic fidelity priorities

Accuracy is not one distance-based slider for the entire city. The street network and general building geography should remain faithful throughout the playable city, including in distant views. Distance is relevant to rendering detail and tiny dimensional discrepancies, but it is not permission to move streets, omit blocks, or distort the city layout.

### 1. Streets and the street network — highest geographic priority

Residents navigate by streets and intersections. Preserve the real network and its geometry as faithfully as available source data permits:

- Correct street locations, routes, curves, block shapes, intersections, junctions, and connectivity.
- Preserve the identity and continuity of streets across tile boundaries.
- Keep intersections connected at the correct places. Do not introduce false junctions, disconnected endpoints, missing links, or shortcuts.
- Preserve meaningful bends and alignment changes. LOD simplification may remove redundant vertices, but must not materially change the route or topology.
- Keep street centre lines, road surfaces, sidewalks, and adjacent building frontages spatially coherent.
- Retain real street names and classifications when licensing and source data support them; don't infer a street where the source has none.

A local difference of about one foot (0.3m) in a street's length is normally immaterial. That does not mean a 0.3m shift of the whole street, an intersection, or a block is automatically acceptable. Length difference and geographic displacement are different errors. Small length changes should not accumulate across a long route or move a junction enough to change the street layout.

**Do not relax street-network geographic fidelity simply because a street is distant from the camera.** Distant geometry may use fewer vertices or simpler road-surface meshes, but the route, block pattern, intersection placement, and overall alignment should remain recognizable and correct.

### 2. General buildings — preserve the real city fabric

Keep the building layer geographically faithful across the city:

- Preserve source footprints, orientation, placement, building count, and block-by-block distribution wherever the source coverage supports them.
- Avoid dropping buildings, moving them to neighboring parcels/blocks, merging unrelated buildings, or inventing large structures.
- Preserve distinctive footprint shapes and the street frontage relationship.
- Use source height where present, while retaining provenance and uncertainty. A high-rise being one metre taller or shorter is normally not a meaningful visual defect.
- When height is unknown or unreliable, estimate massing conservatively and consistently; do not let uncertain height values distort the city's recognizable skyline.
- Use simpler geometry, facade detail, and roof detail at distance, but retain the underlying building's location and footprint.

The more consequential building errors are missing or misplaced structures, materially wrong footprints, incorrect block density, and a changed skyline silhouette—not small differences in an otherwise plausible building height.

### 3. Terrain — preserve landforms and street-ground relationships

Preserve the city's broad real-world landforms and the way roads, buildings, riverfronts, and neighborhoods sit on them. Small elevation residuals are acceptable when they do not create visible or gameplay defects.

- Avoid misplaced hills, valleys, ridges, river bluffs, or major grade changes.
- Roads should follow plausible real grades and remain coherent with the terrain.
- Building bases must meet the ground without floating or burial.
- Playable ground must support stable movement and avoid abrupt raster steps.
- A coarse citywide DEM is a broad landform base, not a source of curbs, sidewalks, stairs, drainage, road crowns, or small retaining walls. Model those as separate detail geometry or higher-resolution local terrain.

### 4. Landmarks and neighborhood character

Preserve recognizable landmarks, parks, waterfronts, rail corridors, distinctive blocks, and neighborhood-scale patterns. Correct obvious source gaps or misclassifications with a separate authored layer when justified. Do not silently overwrite source geometry or provenance.

## Dimensional tolerances versus geographic correctness

The following examples describe the distinction, not universal numeric specifications:

| Difference | Typical game-world significance |
|---|---|
| A street is about one foot shorter or longer, with its intersections and alignment still correct | Negligible |
| A street or intersection is shifted onto the wrong alignment | Significant |
| A street connection is missing or a false connection is added | Significant; can change navigation and neighborhood layout |
| A high-rise is about one metre too tall | Usually negligible |
| A building is missing, on the wrong block, or has a materially incorrect footprint | Significant |
| A small terrain elevation difference with smooth road and building transitions | Usually acceptable |
| A hill, bluff, valley, or road grade is visibly in the wrong place | Significant |
| A distant building has simplified facade/roof geometry but retains its correct footprint and massing | Acceptable |
| A distant street has fewer vertices but retains its actual route and intersections | Acceptable |

The numeric error must be interpreted in context. A small displacement at a junction can matter more than a larger height error on a high-rise. Topology, identity, and spatial relationships often dominate raw measurement differences.

## Rendering detail may vary; geographic identity should not

Use LOD and streaming to control cost, not to progressively turn Saint Louis into a different city.

- Road LOD can simplify tessellation and surface detail, but preserve route geometry, intersections, connectivity, and street continuity.
- Building LOD can simplify facades, roof equipment, windows, and small appendages, but preserve footprints, location, orientation, and overall massing.
- Terrain LOD can reduce mesh density, but preserve major landforms, road grades, and seamless tile boundaries.
- Tile streaming must not create missing streets/buildings or temporary false gaps that are visible during normal play.
- Cross-tile geometry and stable feature identity must be validated independently from visual mesh simplification.

## Screen-space interpretation

Screen-space projection remains useful for deciding how much mesh detail, facade detail, and small geometric variation the renderer needs. It must not be used as the sole geographic acceptance test for streets or building placement.

For a perspective camera, approximate projected error using:

`pixelsPerMetre = viewportHeightPx / (2 * distanceM * tan(verticalFovRadians / 2))`

`projectedErrorPx = worldErrorM * pixelsPerMetre`

At 1080p and a 60-degree vertical field of view, one metre of lateral error is approximately 46.8 pixels at 20m, 18.7 pixels at 50m, 9.4 pixels at 100m, and 1.9 pixels at 500m. This pinhole-camera approximation does not account for occlusion, orientation, geometry shape, antialiasing, or motion.

Use screen-space error to choose tessellation, mesh detail, and when a small dimensional difference is perceptible. Do not use it to justify moving or removing city streets, changing intersections, or discarding building footprints just because they are far away. Reuse the existing screen-space LOD selection policy for resource detail, with topology and source geography preserved.


## Cross-layer coherence

Player-visible accuracy is often governed by relative alignment, not absolute coordinates. Validate these relationships explicitly:

- Building bases meet the terrain; no visible floating, burial, or light gaps.
- Roads, paths, sidewalks, and entrances connect without obvious offsets or steps.
- Adjacent terrain tiles meet without cracks, cliffs, or lighting seams.
- Terrain layers normalized to different vertical anchors are converted into one shared world elevation frame before sampling or rendering; matching horizontal CRS alone is not sufficient.
- Building footprints do not intrude conspicuously into roads or neighboring buildings.
- Bridges, riverbanks, retaining walls, and embankments agree with the terrain profile.
- Landmark assets align with their site, surrounding roads, and skyline.
- Tile boundaries do not create duplicated, missing, or visibly shifted geometry.

Two layers each displaced by 0.5m in opposite directions can produce a 1m relative mismatch. The cross-layer budget therefore needs to be measured directly; do not assume that individually passing layers will compose correctly.

## Terrain-specific policy

The current citywide terrain grid is approximately 20m spaced. It is a broad landform and city-context surface, not a representation of curbs, sidewalks, steps, drainage, road crowns, or small retaining walls.

Use layered terrain responsibilities:

1. **Citywide base:** broad elevation, skyline, and regional continuity. It can be lower resolution and carry metre-scale residuals where those do not create visible defects.
2. **Playable-area detail:** higher-resolution terrain for places where the player can walk, stand, or closely inspect the ground. Add local corrections and controlled transitions.
3. **Authored micro-detail:** curbs, sidewalks, stairs, road crowns, ramps, retaining walls, and landmark plinths are separate geometry or detail layers; do not expect a 20m DEM to supply them.

For playable surfaces, prioritize smooth gradients, stable foot placement, and absence of abrupt adjacent-cell jumps. A surface that is numerically close on average but produces a sudden step or camera jolt is not acceptable. Where detailed elevation is unavailable, a visually coherent authored surface is preferable to pretending the coarse raster contains details it cannot resolve.

## Building-specific policy

Microsoft Global ML footprints are machine-extracted geometry. Their imagery-derived height estimates are low-confidence and unreviewed. They are useful for citywide massing, but do not treat them as authoritative building heights.

- Preserve the original footprint and estimated-height provenance.
- Use explicit validated height/floor data when available; otherwise use clearly labelled procedural estimates.
- Apply visual corrections in a separate authored/derived layer, never by overwriting source geometry or claiming the correction came from the provider.
- Preserve footprint location, orientation, and street-frontage alignment throughout the city.
- For close gameplay, prioritize base/ground contact and visible roofline quality.
- At distance, simplify facade and roof detail; do not progressively shift footprints or omit buildings.
- Avoid false precision in windows, roof equipment, facade articulation, and other details not supported by the source.

## How to judge a dataset

Do not approve or reject a dataset using RMSE alone. A validation report should include:

- Median signed error (systematic bias).
- Mean signed error.
- RMSE and MAE.
- 90th/95th/99th percentile absolute error.
- Maximum absolute error, with its location and local context.
- Spatial distribution and clustering of residuals.
- Valid coverage and NoData gaps.
- Cross-layer offsets at roads, building bases, tile edges, and landmarks.
- Projected screen-space error at representative near, middle, and far camera distances.
- A visual inspection of the worst residual areas, not only a random sample.

A small global RMSE can conceal a concentrated severe defect. A large maximum can be a single harmless outlier or a highly visible failure; locate it before deciding.

## Application to the current citywide terrain comparison

The current comparison against the existing downtown 2017 LiDAR terrain covers all 240,142 valid downtown reference samples. The comparison now uses the same top-right-to-bottom-left triangle interpolation as the runtime terrain mesh, rather than bilinear interpolation. Current results are median bias −0.042m, mean bias −0.222m, RMSE 0.703m, MAE 0.468m, 95th-percentile absolute difference 1.040m, 99th-percentile 1.925m, and maximum absolute difference 11.526m.

### Investigation of the maximum residual

The previous 11.410m maximum was located and inspected. After matching the runtime triangle interpolation, the maximum is 11.526m at downtown reference row 148, column 300:

- Local preview-frame position: east +190.384m, north +490.364m from the provisional Arch anchor.
- EPSG:6344 projected position: east 745,258.684m, north 4,279,360.922m.
- Approximate WGS84 coordinate for inspection: 38.628884° N, 90.182557° W.
- 2017 downtown reference elevation: 142.191m NAVD88.
- Citywide 20m-grid elevation at the same point: 130.665m NAVD88.

The high-resolution 2017 reference shows a narrow, steep terrain break at this location. The approximately 20.55m × 19.59m citywide grid smooths that feature. This is a resolution/landform-representation difference, not an anchor offset: the anchor difference is only 0.130m, and changing the comparison from bilinear to the runtime triangle surface changes this maximum by only about 0.12m.

Importantly, this point is inside valid downtown 2017 terrain coverage. The runtime draws that high-resolution terrain as an overlay above the citywide base and the composite terrain sampler prefers the downtown surface wherever it is valid. Therefore, the 11.526m interior residual is not the surface the player should see at that location. Do not "correct" it by shifting the whole citywide DEM or applying a global vertical offset; that would damage the surrounding terrain.

### Overlay boundary / transition check

The comparison now separately measures valid downtown samples adjacent to NoData or the edge of the high-resolution grid. Across 1,967 boundary samples, the signed mean residual is −0.226m, RMSE 0.614m, 95th-percentile absolute difference 1.073m, and maximum absolute difference 2.501m.

These boundary values are much smaller than the interior outlier, but a maximum 2.501m difference can still produce a visible transition in some locations. Keep the high-resolution overlay and citywide base separate; do not blend or vertically shift either dataset without a spatially controlled transition design and browser inspection. The boundary metric is now included in automated QA so future source refreshes can be compared consistently.

### Interpretation and remaining limits

- The median and mean biases remain small and encouraging for broad terrain context.
- The 0.703m RMSE is a reasonable city-context result, but does not certify close-up walkable ground.
- The maximum residual is now spatially classified as a narrow high-relief feature smoothed by the coarse citywide grid, within the high-resolution downtown overlay.
- The overlay-boundary residuals are materially lower, but still require visual review before expanding the detailed/playable area.
- This is a comparison between datasets, not independent survey truth. It does not establish absolute vertical accuracy.
- The approximately 20m citywide grid cannot represent small terrain details. As the playable area expands, add higher-resolution terrain selectively around major bluffs, steep grades, riverfront transitions, landmarks, and player-accessible ground. Prefer streamed terrain tiles over loading a much denser citywide mesh as one object.
- Keep the citywide grid as the broad terrain foundation and retain the high-resolution downtown terrain where available. Do not advertise the entire citywide surface as survey-accurate or fully walkable-detail terrain.

## Acceptance principle

A feature passes when its source uncertainty is honestly represented, its projected error is appropriate for its viewing distance, and it composes cleanly with neighbouring layers. Prioritize visible defects, gameplay consequences, and recognizable landmarks over arbitrary global precision.

The final authority for player-visible acceptance is a repeatable browser review at the target resolution and camera distances, supported by automated numeric checks. Automated checks narrow the search; they do not replace visual review.
