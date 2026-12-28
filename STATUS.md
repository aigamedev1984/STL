# Project Status

**Last updated:** 2026-12-28  
**Current stage:** Stage 1 — Downtown Feasibility Laboratory (research and source validation)  
**Overall state:** Stage 0 foundation merged; Stage 1 implementation is gated by geospatial source validation  
**Implementation state:** No application runtime, city geometry, or baking pipeline has been implemented.

## Approved product baseline
- Browser-based, accurately scaled 3D Saint Louis explorer.
- Version 1: walk, fly, orbit landmarks, change time of day, and guided cinematic tour.
- No-cost development approach; use free/open-source tooling and free hosting tiers where technically and legally suitable.
- Stack direction: TypeScript + Vite + Three.js + WebGL 2; Python geospatial data pipeline; glTF/GLB for suitable 3D assets.
- World scale: 1 unit = 1 metre.
- Origin: ground-level midpoint between the Gateway Arch legs.
- Horizontal CRS remains unresolved: EPSG:6344 (NAD83(2011) / UTM zone 15N) is the survey-report candidate, while the 2017 lidar ImageServer exposes WKID 26915. Neither is approved until original source headers and independent control points resolve the discrepancy. Preserve vertical datum/geoid model per dataset.
- Art direction: clean stylized realism.
- Production hosting: GitHub Pages. Pull-request preview hosting: Cloudflare Pages, subject to confirming free-tier limits and deployment behavior.
- Data priorities: OpenStreetMap primary for suitable vectors; Overture Maps secondary; USGS 3DEP terrain/elevation/lidar; Saint Louis City and County open data as supplements.
- Geography expands outward in gated rings. Ring 5 (County-scale expansion) is a stretch goal.
- Performance goals: 60 FPS at 1080p on a midrange laptop at Medium; at least 30 FPS on integrated graphics at Low. These are goals to validate, not current achievements.

## Repository baseline
- Repository: https://github.com/aigamedev1984/STL
- Default branch: main
- Stage 0 PR: https://github.com/aigamedev1984/STL/pull/1 — merged by assistant using squash merge.
- Stage 0 merge commit: 57ddd6f22e6f9e62aa5ee861abcf693dba5b7000.
- Stage 0 established 11 project-governance and research documents. No application dependencies, runtime, or generated city data were added.
- Assistant is responsible for coding, repository operations, review, merging, and deployment. Promoter performs only browser/real-world verification that cannot be reliably done assistant-side.

## Stage 0 — Engineering Foundation
- [x] Establish engineering rules and project governance documentation.
- [x] Record approved baseline and unresolved technical decisions.
- [x] Define stage roadmap and verification labels.
- [x] Perform preliminary research/architecture audit.
- [x] Review, correct, and merge PR #1.
- [x] Verify merged PR state on GitHub.
- **Validation note:** documentation-only stage; application build/runtime tests were not applicable. GitHub had no check-runs configured for the PR commit.

## Stage 1 — Downtown Feasibility Laboratory
- [ ] Resolve 2017 lidar horizontal CRS discrepancy from original LAS/DEM headers and independent control/check points.
- [ ] Confirm exact 2017 lidar point-cloud coverage and availability over the proposed Arch/downtown AOI.
- [ ] Review source-specific licenses, terms, attribution, and redistribution rights.
- [ ] Inspect municipal and OSM/Overture schemas and coverage for the same AOI.
- [ ] Define a reproducible AOI and source inventory before any baking.
- [ ] Benchmark OGC 3D Tiles/glTF against a custom documented tile format and compare tile hierarchy/dimensions.
- [ ] Establish measured browser load, memory, rendering, and streaming results before committing to production architecture.

## Verification ledger
| Area | State | Evidence |
|---|---|---|
| Repository metadata and write access | Verified by repository inspection | GitHub repository and PR operations succeeded |
| Stage 0 documentation | Merged | PR #1 merged; merge commit recorded above |
| Product plan and scope | Promoter-approved | Approved project plan |
| Runtime/build | Not implemented | No application code |
| City geography/data | Not implemented | No baked data |
| Horizontal CRS | Unresolved | 2017 report and ImageServer metadata conflict |
| Performance targets | Unverified goals | Must be measured on representative hardware |
| Visual quality | Unverified | No rendered scene exists |

## Current blockers / risks
- The 2017 St. Louis QL2 lidar is promising, but its horizontal CRS conflict must be resolved before transforming or baking data.
- Exact downtown point-cloud coverage and access/terms still need confirmation.
- OSM/Overture and municipal source schemas, coverage, and licenses require AOI-specific review.
- Tile format and dimensions remain experimental decisions.
- Cloudflare Pages preview deployment and limits must be validated.
- No real-GPU benchmark environment has been established.

## Next action
Continue Stage 1 source validation and feasibility research. Do not begin city-data baking or runtime implementation until the coordinate reference, exact source coverage, and source-use terms are sufficiently verified.
