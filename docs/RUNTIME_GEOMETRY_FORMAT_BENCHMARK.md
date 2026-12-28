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
- The current GLB prototype is not meshopt- or Draco-compressed. A meshopt-compressed candidate may materially change the result.
- File size alone does not measure parsing, decoding, GPU upload, peak memory, draw calls, frame time, cache behavior or network request overhead.

## Benchmark scope and limitations

- Building geometry: extruded meshes for source-tagged 1–150 m display heights; unknown-height buildings remain footprint outlines. These heights are unvalidated and are not approved production heights.
- Road geometry: cartographic-width ribbon meshes derived from road centerlines, not surveyed pavement boundaries.
- Terrain is a common separate raster asset and is excluded from all geometry package totals.
- The tiled candidate uses 256 m centroid ownership and keeps each complete feature in one tile. It does not clip cross-tile geometry or prove seam-free production tile boundaries.
- The generated GLB uses glTF 2.0 with feature IDs and persistent identity IDs in node extras. The 3D Tiles 1.1 tileset candidate has not yet passed an independent conformance validator.
- No browser decode, GPU, memory, network throttling, or frame-time measurements are claimed.
- The benchmark is deterministic in its geometry and gzip encoding; output directories are transient CI artifacts and are not part of the deployed game.

## Next experiment

Benchmark `EXT_meshopt_compression` using the same source snapshot and complete semantic payload, then validate the generated GLB and tileset with independent tooling. If the compressed package is competitive, measure browser decode time, transfer request count, peak CPU/GPU memory, draw calls, triangles and frame-time stability under camera travel. Keep the canonical world dataset and persistent semantic IDs independent of whichever render format eventually wins.
