# Project Status

**Last updated:** 2026-12-28  
**Current stage:** Stage 0 — Engineering Foundation  
**Overall state:** Approved plan; foundation documentation under assistant review  
**Implementation state:** No application, city data, runtime, or baking pipeline has been implemented.

## Approved product baseline
- Browser-based, accurately scaled 3D Saint Louis explorer.
- Version 1: walk, fly, orbit landmarks, change time of day, and guided cinematic tour.
- No-cost development approach; use free/open-source tooling and free hosting tiers where technically and legally suitable.
- Stack direction: TypeScript + Vite + Three.js + WebGL 2; Python geospatial data pipeline; glTF/GLB for suitable 3D assets.
- World scale: 1 unit = 1 metre.
- Origin: ground-level midpoint between the Gateway Arch legs.
- Horizontal CRS leading candidate: EPSG:6344 (NAD83(2011) / UTM zone 15N), pending resolution of a conflict with the 2017 lidar ImageServer's exposed WKID 26915. Neither CRS is approved until original source headers and control points resolve the discrepancy. Vertical candidate: NAVD88/GEOID12B for the 2017 lidar source; preserve geoid model per dataset.
- Art direction: clean stylized realism.
- Production hosting: GitHub Pages. Pull-request preview hosting: Cloudflare Pages, subject to confirming free-tier limits and deployment behavior.
- Data priorities: OpenStreetMap primary for suitable vectors; Overture Maps secondary; USGS 3DEP terrain/elevation/lidar; Saint Louis City and County open data as supplements.
- Geography expands outward in gated rings. Ring 5 (County-scale expansion) is a stretch goal.
- Performance goals: 60 FPS at 1080p on a midrange laptop at Medium; at least 30 FPS on integrated graphics at Low. These are goals to validate, not current achievements.

## Repository baseline
- Repository: https://github.com/aigamedev1984/STL
- Default branch: main
- Stage branch: stage-0/engineering-foundation
- Repository was empty at Stage 0 start. A minimal README bootstrap commit was required on main to establish the first Git commit; Stage 0 documentation is isolated on its own branch for PR review.
- No application dependencies or generated city data are present.

## Stage 0 deliverables
- [x] Establish engineering rules and project governance documentation.
- [x] Record approved baseline and unresolved technical decisions.
- [x] Define stage roadmap and verification labels.
- [x] Assistant review of Stage 0 PR, including corrections to operating responsibilities and CRS wording.
- [x] Perform preliminary Stage 0 research/architecture audit and record source/CRS findings in RESEARCH_AUDIT.md.
- [ ] Merge Stage 0 pull request after final automated/technical review.
- [ ] Resolve 2017 lidar CRS metadata conflict from original source files and control points.
- [ ] Complete source-license and exact AOI coverage checks before Stage 1 data baking.

## Verification ledger
| Area | State | Evidence |
|---|---|---|
| Repository metadata and permissions | Verified by repository inspection | Public repository; main; write access available |
| Repository initially empty | Verified by repository inspection | GitHub reported empty repository before bootstrap |
| Product plan and scope | Promoter-approved | Approved project plan |
| Runtime/build | Not implemented | No application code |
| City geography/data | Not implemented | No baked data |
| Performance targets | Unverified goals | Must be measured on representative hardware |
| Visual quality | Unverified | No rendered scene exists |

## Current blockers / risks
- 2017 St. Louis QL2 lidar is discoverable, but exact downtown tile availability and its conflicting advertised CRS metadata must be resolved from original source files. Source-by-source license and redistribution review remains required.
- Need benchmark OGC 3D Tiles against a smaller custom tile format before selecting the runtime format.
- Need test tile dimensions and LOD strategy against dense downtown blocks and open riverfront/park areas.
- Cloudflare Pages preview deployment and limits must be validated; do not assume account configuration.
- No real-GPU benchmark environment has been established.

## Next action
Assistant completes the final Stage 0 review and merge. Before Stage 1 baking, resolve the 2017 lidar source CRS discrepancy and confirm exact downtown AOI coverage, source terms, and reproducible extraction.
