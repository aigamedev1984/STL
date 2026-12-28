# Changelog

Notable project changes are recorded here. Entries distinguish repository setup from playable features.

## 2026-12-28
- Added a provisional Arch/downtown AOI and a standard-library USGS 3DEP work-unit preflight tool with unit tests and pinned GitHub Actions workflow; no raw lidar is downloaded by this tool.
- Merged Stage 1 source-validation research PR #2 (squash commit 92e2f159320986b98a1870fce4227c27a615825a).
- Completed assistant review and merged Stage 0 PR #1 using squash merge.
- Corrected the operating model: the assistant owns all coding, repository operations, pull request review/merging, and deployment; the promoter's role is limited to browser/real-world verification.
- Clarified that the 2017 lidar horizontal CRS remains unresolved pending original source metadata and control-point validation.
- Extended Stage 1 source research: identified USGS WESM/LAS-header metadata as the authoritative path to resolve the lidar CRS conflict; identified a public City Assessor building layer and its redistribution restriction; documented Overture building-height provenance and ODbL obligations.
- Updated Stage 1 gates to prevent publishing City Assessor-derived data without permission and to require project-specific lidar work-unit coverage/CRS validation.
- No application code, city geometry, raw datasets, or 3D assets added.

## 2026-12-27
- Initialized the previously empty GitHub repository with a minimal README bootstrap commit on the main branch.
- Created the stage-0/engineering-foundation branch.
- Added Stage 0 governance, status, architecture, decision, roadmap, performance, and data/asset documentation for review.
- Added a preliminary research audit identifying a 2017 St. Louis QL2 lidar source, a horizontal CRS metadata conflict requiring source-file verification, municipal GIS source dates, and benchmark/hosting constraints.
- No application code, external dependencies, city datasets, or runtime features added.
