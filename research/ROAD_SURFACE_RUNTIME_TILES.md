# Road Surface Runtime Tiles

**Status:** Runtime loader and offline packager are implemented. A full-city package has been built and independently audited; its mesh seams pass, but ground coverage is still incomplete because 0.221% of road area lies outside the current terrain grid. No road-surface geometry has been published to production, and the existing OSM road renderer remains active until coverage and separate-grade elevation gates pass.

## Purpose

Convert the Stage 4 terrain-conformed road geometry into independent, locally hosted 500 m mesh tiles. The browser performs only integrity checks, mesh creation, visibility selection, and streaming; polygon union, clipping, triangulation, and terrain conformance remain offline build steps.

## Package layout

The offline package contains:

- `manifest.json`: package summary, index checksum, and separate-grade sidecar descriptor.
- `road-surface-tile-index.json`: deterministic tile catalogue and aggregate accounting.
- `tile-x-y.json.gz`: one compressed ground-road mesh per occupied 500 m tile.
- `separate-grade-surfaces.jsonl.gz`: bridge, tunnel, and other non-ground surfaces retained separately with source identity and an explicit pending elevation policy.
- `omitted-ground-surfaces.jsonl.gz`: fully terrain-omitted ground fragments retained with source corridor IDs and area-loss accounting; these are diagnostics, not renderable geometry.

Every tile records its local bounds, surface/triangle/vertex counts, preview-frame anchor, source corridor IDs, and compressed/uncompressed byte counts and SHA-256 hashes. The index checksum binds the manifest to the exact tile catalogue; each tile descriptor independently binds its compressed and decompressed content.

The coordinate contract is EPSG:6344 projected metres, east/north axis order, with Three.js positions mapped to east=X, elevation=Y, and negative north=Z. The preview frame is explicitly temporary and is not the final production world origin.

## Runtime behavior

`CitywideRoadSurfaceTileStreamer`:

- selects nearby/frustum-visible 500 m tiles;
- caps residency at 16 tiles and 650,000 triangles;
- permits at most two concurrent tile requests;
- updates selection at most four times per second;
- aborts obsolete requests and disposes evicted geometry/materials;
- verifies compressed and decompressed SHA-256 values before parsing;
- validates tile identity, frame, bounds, source ranges, finite coordinates, and aggregate counts.

The existing terrain base offset is applied to conformed elevations at mesh creation. The compiler's 0.30 m ground-road clearance is preserved.

## Full-city package audit (2026-12-31)

**Build:** CI run [52885982975](https://github.com/aigamedev1984/STL/actions/runs/52885982975).  
**Artifact:** stl-citywide-road-surface-runtime-package, ID 18298465212.

| Metric | Result |
|---|---:|
| Occupied runtime tiles | 993 |
| Ground mesh triangles | 4,242,181 |
| Ground mesh vertices | 12,726,543 |
| Maximum triangles in one tile | 17,882 |
| Compressed tile geometry total | 152.10 MB |
| Uncompressed tile geometry total | 722.39 MB |
| Adjacent tile pairs audited | 1,877 |
| Boundary coverage/height mismatches | 0 |
| Maximum measured boundary height residual | 0.000 m |

The automated mainline build [52888225877](https://github.com/aigamedev1984/STL/actions/runs/52888225877) passed the integrated full-artifact seam validator. It compared every shared boundary with 1 cm horizontal and vertical tolerances, handles different triangulation subdivisions without requiring identical triangle layouts, and reported 1,877 adjacent tile pairs, 3,636 boundary sides, 50,518 unique boundary edges, zero mismatches, zero unmatched boundary length, and 0.000 m maximum vertical residual.

The package is suitable for the existing streaming budget: the largest tile contains 17,882 triangles, while the runtime allows 16 resident tiles and 650,000 triangles, with at most two concurrent tile requests. The tile package remains offline and is not yet staged to the production site.


**Expanded terrain source validation (PR #288):** source workflow run [52888942724](https://github.com/aigamedev1984/STL/actions/runs/52888942724) successfully acquired a 885 × 1,661 terrain grid at approximately 19.97 × 19.99 m spacing. Its metadata records all 1,027 road tiles, the exact matching EPSG:6344 anchor (0.000 m delta), and a 100 m margin around the full road-tile extent. The grid contains two NoData vertices. This proves the expanded acquisition and coordinate-frame contract; the full-city road conformance/package must still be rebuilt against this terrain to verify zero omitted road area.

**Coverage remains incomplete:**

- Source ground-road area: 23,452,206.59 m².
- Outside-terrain-grid omission: 51,831.36 m² (approximately 0.221%).
- NoData omission: 0.00 m².
- Fully omitted ground fragments: 16 surfaces across 8 source corridors; additional partially omitted area is included in the outside-grid total.
- The ground_coverage_complete flag is therefore false, and the runtime loader correctly rejects the package.

The separate-grade sidecar contains 1,268 surface parts: 914 bridge, 193 tunnel, and 161 layer-classified parts. These retain XY geometry and source identity but do not yet have renderable deck/tunnel elevations. They must not be draped onto the ground mesh.

The terrain-extent correction is being implemented in PR #288. It expands the terrain request to the complete 500 m road-tile index plus a 100 m margin while maintaining a 20 m target pixel size. The expected grid from the current index is 885 × 1,661; the new USGS acquisition and subsequent full-city conformance run must confirm zero road area outside the terrain grid before activation.

## Fail-closed integration gates

The new surface renderer is preferred only when:

1. The citywide terrain and road package expose the same numeric projected anchor within 0.01 m.
2. The package declares complete ground-road coverage. Incomplete coverage is rejected, leaving the existing OSM road streamer active rather than silently displaying gaps.
3. Every tile fits the declared runtime triangle budget and passes schema, bounds, source-range, and checksum validation.

Non-ground surfaces are never flattened onto the terrain or mixed into the ground mesh. They require an independent elevation policy and later rendering work.

## Verification and release policy

- Python package tests validate tile construction, deterministic compression, source mapping, tile ownership, checksums, and package accounting.
- Browser tests validate manifest/index integrity, malformed tile metadata, unsafe asset paths, aggregate counts, incomplete-coverage rejection, and runtime budget rejection.
- CI must pass before merge.
- Production asset publication is a separate release gate. It requires full-city package validation, review of NoData/outside-grid omissions, tile seam checks, grade-separated crossing review, and visual QA at representative St. Louis locations.
- Do not deploy a package merely because the packager reports a syntactically valid artifact. In particular, a package with incomplete ground coverage must not replace the existing road renderer.
