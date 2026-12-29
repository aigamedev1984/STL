# Player-visible geographic accuracy budget

**Status:** proposed game-engineering acceptance policy. This is not a survey specification and does not certify source datasets as ground truth.

## Purpose and definitions

STL is a playable visual simulation, not a cadastral or engineering product. Geographic error should be judged by visible and gameplay consequences at the camera distances the game supports. Keep three concepts separate:

1. **Source accuracy:** provider claims and independent comparisons.
2. **Geometric accuracy:** fidelity of compiled geometry to its source.
3. **Player-visible accuracy:** whether the scene looks coherent and behaves plausibly in play.

A game tolerance is never a claim about source accuracy. Preserve provenance and uncertainty separately from any visual correction.

## Screen-space interpretation

For a perspective camera, approximate projected error as:

`pixelsPerMetre = viewportHeightPx / (2 * distanceM * tan(verticalFovRadians / 2))`

`projectedErrorPx = worldErrorM * pixelsPerMetre`

At 1080p and a 60-degree vertical field of view, one metre of lateral error is approximately 46.8 pixels at 20m, 18.7 pixels at 50m, 9.4 pixels at 100m, and 1.9 pixels at 500m. This is a pinhole-camera approximation; occlusion, orientation, object shape, antialiasing, and movement affect actual visibility. Use conservative distance to the nearest relevant visible geometry. Reuse the screen-space LOD method in `TILE_LOD_SELECTION_POLICY.md`.

## Suggested visual budgets

These are starting points for browser review, not universal hard limits.

| Feature | Close gameplay (about 0–50m) | City-scale (about 50–500m) | Distant background (500m+) |
|---|---:|---:|---:|
| Building footprint placement | 0.25–0.5m preferred; investigate >1m | 1–2m | 3–5m |
| Building height | 1m or 5–10% of height | 2–3m or about 10% | Preserve skyline silhouette and relative massing |
| Road centreline / edge alignment | 0.5m preferred; investigate >1m | 1–2m | 3–5m |
| Terrain elevation | 0.25–0.5m preferred on playable surface | About 1m preferred | 2–3m can be acceptable if large landforms remain convincing |
| Major landmark placement | 0.5m preferred | 1m preferred | 2m |
| Landmark silhouette | Preserve recognizable proportions and profile; hand-author/correct when needed | Preserve recognizable profile | Silhouette and relative placement dominate |

A nearby building that visibly overlaps a road can fail even if its absolute position error is within a nominal tolerance. An isolated distant building can tolerate more. Numeric thresholds guide inspection; visual coherence decides.

## Cross-layer coherence

Relative alignment often matters more than absolute coordinates. Check that:

- Building bases meet terrain without floating, burial, or light gaps.
- Roads, paths, sidewalks, and entrances connect without obvious offsets or steps.
- Adjacent terrain tiles meet without cracks, cliffs, or lighting seams.
- Buildings do not intrude conspicuously into roads or neighbouring buildings.
- Bridges, riverbanks, retaining walls, and embankments agree with terrain.
- Landmarks align with their site and surrounding roads.
- Tile boundaries do not create duplicated, missing, or shifted geometry.

Two layers each displaced by 0.5m in opposite directions can create a 1m relative mismatch. Measure cross-layer offsets directly.

## Terrain-specific policy

The current citywide terrain grid is approximately 20m spaced. It represents broad landforms and city context, not curbs, sidewalks, steps, drainage, road crowns, or small retaining walls.

Use layered responsibilities:

1. **Citywide base:** broad elevation, skyline, and regional continuity. Metre-scale residuals may be acceptable where they do not create visible defects.
2. **Playable-area detail:** higher-resolution terrain where players can walk, stand, or inspect the ground. Add local corrections and controlled transitions.
3. **Authored micro-detail:** curbs, sidewalks, stairs, road crowns, ramps, retaining walls, and landmark plinths are separate geometry/detail layers.

For playable surfaces, prioritize smooth gradients, stable foot placement, and no abrupt adjacent-cell jumps. A numerically close average that causes a sudden step or camera jolt is not acceptable. If detailed elevation is unavailable, a coherent authored surface is preferable to implying that a coarse raster contains detail it cannot represent.

## Building-specific policy

Microsoft Global ML footprints are machine-extracted. Imagery-derived heights are low-confidence and unreviewed; use them for broad massing, not authoritative heights.

- Preserve source footprint and height provenance.
- Prefer validated explicit height/floor data; otherwise use clearly labelled procedural estimates.
- Keep visual corrections in a separate authored/derived layer.
- For close gameplay, prioritize building base, roofline, and street-frontage alignment.
- Simplify massing and relax positional tolerances with distance.
- Do not imply unsupported precision in windows, roof equipment, or facade detail.

## Dataset evaluation

Do not approve or reject data using RMSE alone. Reports should include median signed error, mean signed error, RMSE, MAE, 90th/95th/99th percentile absolute error, maximum error with location/context, spatial clustering, valid coverage/NoData, cross-layer offsets, and projected screen-space error at representative distances. Inspect worst residual areas, not only random samples.

A low global RMSE can hide a concentrated defect. A high maximum can be harmless or highly visible; locate it before deciding.

## Current citywide terrain comparison

The comparison against the existing downtown 2017 LiDAR surface covers all 240,142 valid downtown reference samples:

- Median bias: −0.042m
- Mean bias: −0.222m
- RMSE: 0.706m
- MAE: 0.469m
- 95th-percentile absolute difference: 1.040m
- 99th-percentile absolute difference: 1.966m
- Maximum absolute difference: 11.410m

The small median bias is encouraging for broad terrain context. The RMSE is reasonable for city context but does not certify close-up walkable ground. The 95th percentile needs local inspection where players can approach. Spatially inspect the 11.410m maximum rather than dismissing it. This is a comparison between datasets, not independent survey truth, and does not establish absolute vertical accuracy. The approximately 20m grid spacing also limits representation of small terrain features regardless of sample-value accuracy.

Keep the citywide grid as broad terrain foundation. Retain higher-resolution downtown terrain where available and expand playable-area detail progressively. Do not describe the citywide surface as survey-accurate or universally detailed walkable ground.

## Acceptance principle

A feature passes when its uncertainty is honestly represented, projected error is appropriate for its viewing distance, and it composes cleanly with neighbouring layers. Prioritize visible defects, gameplay consequences, and recognizable landmarks over arbitrary global precision.

Automated checks narrow the search; they do not replace repeatable browser review at the target resolution and representative camera distances.
