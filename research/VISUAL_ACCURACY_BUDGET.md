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

At 1080p and a 60-degree vertical field of view, one metre of lateral error is approximately 46.8 pixels at 20m, 18.7 pixels at 50m, 9.4 pixels at 100m, and 1.9 pixels at 500m. Therefore, tolerances should tighten near the player and relax with distance. Reuse the screen-space LOD policy in `TILE_LOD_SELECTION_POLICY.md` rather than introducing a second unrelated distance-only rule.

Suggested visual budgets below are engineering starting points. They require browser inspection and can be tuned for the actual camera, resolution, target hardware, and art direction.

## Suggested budgets by feature and viewing scale

These are starting points for browser review, not universal hard limits. The near field is deliberately stricter because even small world-space shifts occupy many screen pixels.

| Feature | Immediate interaction (0–25m) | Near scene (25–100m) | City-scale (100–500m) | Distant background (500m+) |
|---|---:|---:|---:|---:|
| Building footprint placement | 0.1m target; investigate >0.25m | 0.25–0.5m | 1–2m | 3–5m |
| Building height | 0.5m or 5% of height | 1m or 5–10% | 2–3m or about 10% | Preserve skyline silhouette and relative massing |
| Road centreline / edge alignment | 0.1–0.25m target | 0.25–0.5m | 1–2m | 3–5m |
| Terrain elevation | 0.1–0.25m target for playable ground; no abrupt steps | 0.25–0.5m | About 1m preferred | 2–3m can be acceptable if large landforms remain convincing |
| Major landmark placement | 0.25m target | 0.5m | 1m | 2m |
| Landmark silhouette | Keep high-contrast visible edges within roughly 2–3px where practical; hand-author/correct when needed | Preserve recognizable profile | Preserve recognizable profile | Silhouette and relative placement dominate |

The screen-space formula shows why even these near-field tolerances can remain visible: at 20m, 0.1m of lateral error is about 4.7 pixels. High-contrast silhouettes and landmark edges may need local correction below 0.1m to look registered. The world-space values are triage targets, not a promise that errors below them are invisible.

A nearby building that visibly overlaps a road can fail even if its absolute position error is within a nominal tolerance. An isolated distant building can tolerate more. Numeric thresholds guide inspection; projected appearance and gameplay decide.

## Cross-layer coherence

Player-visible accuracy is often governed by relative alignment, not absolute coordinates. Validate these relationships explicitly:

- Building bases meet the terrain; no visible floating, burial, or light gaps.
- Roads, paths, sidewalks, and entrances connect without obvious offsets or steps.
- Adjacent terrain tiles meet without cracks, cliffs, or lighting seams.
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
- For close gameplay, prioritize alignment of the visible building base, roofline, and street frontage.
- Use progressively simpler massing and more relaxed positional tolerances at distance.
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

The current comparison against the existing downtown 2017 LiDAR terrain covers all 240,142 valid downtown reference samples. It reports median bias −0.042m, mean bias −0.222m, RMSE 0.706m, MAE 0.469m, 95th-percentile absolute difference 1.040m, 99th-percentile 1.966m, and maximum absolute difference 11.410m.

Interpretation:

- The median bias is small and encouraging for broad terrain context.
- The 0.706m RMSE is a reasonable city-context result, but does not certify close-up walkable ground.
- The 95th-percentile result calls for local inspection wherever the player can approach the surface.
- The 11.410m maximum must be spatially inspected and classified; do not dismiss it as harmless until its location and cause are known.
- This is a comparison between datasets, not independent survey truth. It does not establish absolute vertical accuracy.
- The 20m-ish grid spacing independently limits what small terrain details it can represent, even if its elevation values were exact at the sample points.

Keep the citywide grid as the broad terrain foundation. Retain higher-resolution downtown terrain where available, and expand playable-area detail progressively. Do not advertise the entire citywide surface as survey-accurate or fully walkable-detail terrain.

## Acceptance principle

A feature passes when its source uncertainty is honestly represented, its projected error is appropriate for its viewing distance, and it composes cleanly with neighbouring layers. Prioritize visible defects, gameplay consequences, and recognizable landmarks over arbitrary global precision.

The final authority for player-visible acceptance is a repeatable browser review at the target resolution and camera distances, supported by automated numeric checks. Automated checks narrow the search; they do not replace visual review.
