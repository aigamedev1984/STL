# Road Surface Runtime Tiles

**Status:** Runtime loader and offline packager implemented in PR #274. Full-city package validation is running. No road-surface geometry has been published to the production asset directory, and the existing OSM road renderer remains the active fallback until all gates pass.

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
