# Local map-data production pipeline

## Core rule
The playable game consumes only STL-generated static assets hosted with the STL repository/site. It does not query Overture, OpenStreetMap, USGS, MSDIS, or other source providers at runtime.

External providers are upstream inputs to a controlled production process:
1. Acquire a pinned source snapshot or bounded source extract.
2. Preserve provider, release/epoch, license, attribution, source IDs, CRS and processing provenance.
3. Transform and validate inputs into STL's local coordinate/data contracts.
4. Package outputs as checksummed, content-addressed files under public/data/.
5. Commit those files to the STL repository.
6. Build and deploy the game from those committed assets.

## Workflows
- Refresh local map datasets is an explicit, expensive data-production workflow. It runs manually, or when a main-branch commit explicitly includes [refresh-map-data] and changes the relevant pipeline. It acquires source data and commits generated assets.
- Deploy browser explorer runs for normal code changes and after a successful map-data refresh. It reads only committed local assets and does not run source acquisition scripts or contact geospatial providers.
- GitHub Actions uses GITHUB_TOKEN to commit generated assets. The deploy workflow listens to the refresh workflow completion, so deployment does not depend on a push event caused by that token.

## Local asset contract
public/data/map-manifest.json is the mutable entry point. It references immutable, SHA-256-named files for buildings, roads, terrain metadata, and compressed float32 terrain. The browser revalidates the small manifest once per page load, then fetches content-addressed assets and verifies checksums before decoding. Old generated files are removed from the current public/data tree on refresh; previous Git commits retain historical snapshots.

The package and validator fail closed for empty building/road layers, mismatched Overture releases, invalid terrain checksums, malformed NoData counts, or oversized assets. If an asset exceeds GitHub's safe file-size budget, the correct next step is spatial chunking—not runtime provider calls.

## Accuracy limits
These are downtown preview assets, not the canonical citywide world dataset. The HAER site locator remains provisional; the surveyed Arch leg-midpoint origin is unresolved. Overture height tags are display-only and unvalidated. The road layer is not yet a routable graph. The 2017 bare-earth terrain is historical and resampled for preview. These limitations remain in the manifest.
