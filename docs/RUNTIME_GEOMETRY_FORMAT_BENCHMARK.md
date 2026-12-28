# Runtime geometry format benchmark

**Date:** 2026-12-28  
**Input:** committed STL downtown preview, Overture release 2026-12-16.0  
**Purpose:** compare transport/package sizes for current JSON geometry, one GLB, and a tiled GLB package described by a 3D Tiles 1.1 tileset. This is a format experiment, not a runtime replacement decision.

## Measured package

The benchmark processed 437 building features and 2,986 road features (3,423 semantic feature records). Each rendered GLB node carries the normalized feature ID and persistent STL identity ID in glTF extras; a separate semantic JSON sidecar preserves the complete per-feature properties and source snapshots.

| Package | Raw bytes | Gzip bytes |
|---|---:|---:|
| Current building + road JSON | 6,266,795 | 1,047,722 |
| Single GLB geometry only | 3,936,504 | 989,391 |
| Single GLB + full semantic sidecar | 6,662,931 | 1,529,511 |
| 76 tiled GLBs + tileset + full semantic sidecar | 6,663,915 | 1,671,057 |

The single GLB geometry by itself is about 5.6% smaller than the compressed JSON geometry. That apparent advantage disappears when the full semantic metadata required by gameplay is included: the complete single-GLB package is 45.98% larger after gzip and 6.32% larger raw than the JSON baseline. The 256 m tiled package is 59.49% larger after gzip and 6.34% larger raw.

## Interpretation

**Decision: retain JSON for the current downtown runtime package. Do not switch to GLB or 3D Tiles on this benchmark alone.**

Reasons:
- Current JSON coordinates and repeated properties compress exceptionally well.
- GLB geometry is smaller than the JSON geometry component, but semantics must remain available independently for stable IDs, gameplay queries, provenance and saves.
- The tiled candidate adds tileset/index overhead and is not smaller in this sample.
- Meshopt compression was tested at both `medium` and `high` levels with glTF Transform 4.5.1. The two modes produced byte-identical outputs for all 77 candidates because this preview contains POSITION attributes only; it has no normals, tangents, or texture coordinates to distinguish the modes.
- The compressed single-GLB package is 23.85% larger than JSON after gzip (1,297,637 bytes versus 1,047,722); the tiled package is 37.93% larger (1,445,097 bytes). Raw sizes are 3.33% smaller for the single package and 0.85% smaller for tiled. Thus Meshopt narrows the raw-size difference but does not win the transfer-size comparison.
- A single-GLB POSITION precision sweep produced gzip package sizes of 1,283,429 bytes (10-bit), 1,291,280 (12-bit), 1,297,637 (14-bit), and 1,306,465 (16-bit). Every candidate remains larger than JSON after gzip.
- The theoretical mesh-local POSITION rounding bound for 14-bit quantization is 1.417 mm median, 9.573 mm at p95, and 141.912 mm maximum across 3,423 meshes. At 16 bits it is 0.354 mm median, 2.393 mm at p95, and 35.475 mm maximum. These are conservative mathematical bounds from source mesh AABBs, not measured decoded-geometry errors.
- File size alone does not measure parsing, decoding, GPU upload, peak memory, draw calls, frame time, cache behavior or network request overhead.

## Meshopt compression results (2026-12-28)

The pinned CI experiment used `@gltf-transform/cli@4.5.1`, retained the full unchanged semantic sidecar in each package total, and independently validated all compressed outputs. Both the single GLB and all 76 tiled GLBs preserved every stable feature ID, persistent identity ID, and entity type.

| Candidate | Raw package bytes | Gzip package bytes | Gzip delta vs JSON |
|---|---:|---:|---:|
| JSON baseline | 6,266,795 | 1,047,722 | Baseline |
| Meshopt single GLB, 14-bit POSITION | 6,058,027 | 1,297,637 | +23.85% |
| Meshopt 76-tile package, 14-bit POSITION | 6,213,627 | 1,445,097 | +37.93% |

The single GLB package is 3.33% smaller raw than JSON, but 23.85% larger after gzip. Tiling is 0.85% smaller raw but 37.93% larger after gzip. The complete semantic sidecar is included in every package total.

The `medium` and `high` modes were byte-identical for the single GLB and all 76 tiles. The input contains POSITION attributes only. The experiment therefore does not demonstrate a meaningful quality/size difference between these modes for this data; it must not be generalized to assets containing normals, tangents, UVs, or animation.

| POSITION bits | Gzip package bytes | Delta vs JSON | Median mesh-local upper bound | p95 upper bound | Maximum upper bound |
|---:|---:|---:|---:|---:|---:|
| 10 | 1,283,429 | +22.50% | 22.720 mm | 153.453 mm | 2,274.755 mm |
| 12 | 1,291,280 | +23.25% | 5.672 mm | 38.307 mm | 567.855 mm |
| 14 | 1,297,637 | +23.85% | 1.417 mm | 9.573 mm | 141.912 mm |
| 16 | 1,306,465 | +24.70% | 0.354 mm | 2.393 mm | 35.475 mm |

The bounds use the source mesh POSITION AABB and glTF Transform's signed normalized quantization grid with a per-mesh quantization volume. They are conservative mathematical rounding bounds, not a measured nearest-vertex or decoded-world-coordinate error. The source preview has 3,423 meshes. The largest bound is driven by the largest mesh extent; it is not representative of a typical building.

**Decision: JSON remains the production runtime format.** Meshopt saves raw bytes, but loses after gzip once the full semantic sidecar is counted. Even 16-bit precision does not beat JSON on transfer size. No Meshopt runtime decoder, geometry format, deployment, or canonical data change is approved by this experiment.

## Benchmark scope and limitations

- Building geometry: extruded meshes for source-tagged 1–150 m display heights; unknown-height buildings remain footprint outlines. These heights are unvalidated and are not approved production heights.
- Road geometry: cartographic-width ribbon meshes derived from road centerlines, not surveyed pavement boundaries.
- Terrain is a common separate raster asset and is excluded from all geometry package totals.
- The tiled candidate uses 256 m centroid ownership and keeps each complete feature in one tile. It does not clip cross-tile geometry or prove seam-free production tile boundaries.
- The generated GLB uses glTF 2.0 with feature IDs and persistent identity IDs in node extras. The 3D Tiles 1.1 tileset candidate has not yet passed an independent conformance validator.
- No browser decode, GPU, memory, network throttling, or frame-time measurements are claimed.
- The benchmark is deterministic in its geometry and gzip encoding; output directories are transient CI artifacts and are not part of the deployed game.

## Next experiment

Meshopt package-size and POSITION-precision experiments are complete. Keep JSON as the production format. Do not spend runtime integration effort on Meshopt until a future representative production dataset or measured CPU/GPU benefit justifies its larger gzip package. If that gate is reopened, measure actual decoded geometry error, browser decode time, request count, peak CPU/GPU memory, draw calls, triangles, and frame-time stability before changing the runtime. Keep canonical world data and persistent semantic IDs independent of render format.
