# Screen-space tile LOD selection policy

## Purpose

The bake now provides independently downloadable per-tile LOD resources. This policy chooses a resource level from a screen-space error budget rather than arbitrary world-distance thresholds.

## Contract

The caller supplies ordered LOD IDs and their horizontal Hausdorff tolerances, camera distance to the nearest relevant tile geometry or conservative bounds, viewport height in pixels, vertical field of view, maximum acceptable projected error in pixels, and optional previous LOD state.

The policy approximates projected geometric error using:

    pixels_per_metre = viewport_height / (2 * distance * tan(vertical_fov / 2))
    projected_error_px = tolerance_m * pixels_per_metre

It selects the coarsest level within the pixel-error budget. A hysteresis margin prevents rapid oscillation: coarsening requires the candidate to be comfortably inside the budget, while refinement waits until the current level exceeds the outer error threshold.

## Limits

- This is a pinhole-camera approximation, not renderer-measured screen-space error.
- The supplied distance must conservatively represent the nearest relevant geometry; tile AABB distance is a practical starting point.
- It does not account for occlusion, camera orientation, material/texture detail, vertex displacement, animation, or screen-space derivatives.
- Default LOD tolerances remain provisional and must be calibrated against real Saint Louis geometry and target hardware.
- It selects a resource ID only. It does not request, decode, transition, or dispose resources.

## Validation

    python3 -m unittest tests.world.test_tile_lod_selection -v
