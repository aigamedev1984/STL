# Project Status

**Last updated:** 2026-12-28  
**Current stage:** Stage 1 — Downtown Feasibility Laboratory (source validation)  
**Overall state:** Stage 0 foundation merged; Stage 1 source research identified a strong USGS lidar candidate and a City Assessor licensing blocker  
**Implementation state:** No application runtime, city geometry, or baking pipeline has been implemented.

## Approved product baseline
- Browser-based, accurately scaled 3D Saint Louis explorer.
- Version 1: walk, fly, orbit landmarks, change time of day, and guided cinematic tour.
- No-cost development approach; use free/open-source tooling and free hosting tiers where technically and legally suitable.
- Stack direction: TypeScript + Vite + Three.js + WebGL 2; Python geospatial data pipeline; glTF/GLB for suitable 3D assets.
- World scale: 1 unit = 1 metre.
- Origin: ground-level midpoint between the Gateway Arch legs.
- USGS WESM, VPC per-tile WKT, and all four original LAS headers confirm EPSG:6344 (NAD83(2011) / UTM zone 15N) and EPSG:5703 (NAVD88 height, GEOID12B). The ImageServer still exposes WKID 26915; treat that as a service-metadata discrepancy, not the source LAS CRS. Project terms review is complete: USGS 3DEP program policy and the USGS Science Data Catalog identify the point-cloud/DEM products as public domain, free, and without use restrictions. The project FGDC XML itself records access/use as Unknown; the distinction is documented. A separate St. Louis County grid with an explicit no-sharing restriction and a boundary shapefile with placeholder terms are excluded. Remaining checks: numeric horizontal/geometric validation and valid point returns. Source terms summary: research/results/usgs-2017-source-terms-summary.json. Vertical accuracy is supported by the official project-wide QC report; its results are not a per-building/per-tile guarantee.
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
- [x] Query project-specific WESM record for the 2017 work unit: horizontal EPSG:6344, vertical EPSG:5703, GEOID12B, QL2, 1 m DEM GSD.
- [x] Verify EPSG:6344 and EPSG:5703/GEOID12B in all four original LAS tile headers.
- [x] Review the official 2017 project accuracy report and NVA/VVA checkpoint tables. The derived DEM reports overall RMSEz 0.040 m, NVA RMSEz 0.037 m, VVA RMSEz 0.044 m, and VVA 95th-percentile error 0.080 m; all stated project limits are met.
- [x] Independently sample the 1 m DEM at all 35 NVA checkpoint locations. Both nearest-neighbor and bilinear requests returned 35/35 valid samples with identical values; independent RMSE 0.04349 m, mean bias -0.01887 m, and 95th-percentile absolute residual 0.08446 m. Returned sample WKID 102384 matches EPSG:6344.
- [ ] Resolve remaining horizontal-accuracy limitation: the report provides only visual checks on selected points, not a numeric horizontal accuracy statistic. Perform independent geometric checks against surveyed/authoritative features.
- [ ] Confirm individual 2017 LAZ tile coverage and availability over the proposed Arch/downtown AOI using tile-level metadata and file inventory.
- [x] Perform preliminary source-terms review: USGS 3DEP public-domain terms, Overture Buildings ODbL, and City Assessor redistribution restriction identified.
- [ ] Obtain written permission or exclude City Assessor data and derivatives from public runtime outputs.
- [ ] Inspect OSM/Overture schemas, feature provenance, and height completeness for the same AOI.
- [ ] Define a reproducible AOI and source inventory before any baking.
- [ ] Benchmark OGC 3D Tiles/glTF against a custom documented tile format and compare tile hierarchy/dimensions.
- [ ] Establish measured browser load, memory, rendering, and streaming results before committing to production architecture.

- Stage 1 source-validation audit PR #2 merged by assistant using squash merge (commit 92e2f159320986b98a1870fce4227c27a615825a).

- [x] Implement and run the standard-library USGS 3DEP work-unit preflight query; GitHub Actions verified 7 unit tests and uploaded the live WESM report.

## Stage 1 research findings
- The 2017 WESM work unit reports EPSG:6344, EPSG:5703, and GEOID12B. The ImageServer still exposes WKID 26915; original LAS/DEM headers and independent control points must confirm the delivered coordinates.
- The WIFIRE catalog's project-named GeoJSON resource contains only one tile footprint west of downtown; it is not a complete projectwide tile index and cannot prove downtown absence or availability.
- The City Assessor Buildings layer has useful polygon and height/roof fields, but its published schema lacks units/accuracy and the Mapping Division terms prohibit redistribution without written permission. It is not approved for public game data unless permission is secured.
- Overture offers height/building-part data in metres where present, but the theme mixes community and ML-derived sources and is ODbL. Per-feature provenance and completeness must be inspected.
- No raw data, city geometry, application code, or 3D assets have been downloaded or generated.

## Verification ledger
| Area | State | Evidence |
|---|---|---|
| Repository metadata and write access | Verified by repository inspection | GitHub repository and PR operations succeeded |
| Stage 0 documentation | Merged | PR #1 merged; merge commit recorded above |
| Product plan and scope | Promoter-approved | Approved project plan |
| Runtime/build | Not implemented | No application code |
| City geography/data | Not implemented | No baked data |
| Horizontal CRS | Provisional EPSG:6344 supported by WESM | Work unit 70931 reports horiz_crs 6344; LAS/DEM headers and controls pending |
| City Assessor redistribution | Blocked pending permission | Published Mapping Division terms |
| Performance targets | Unverified goals | Must be measured on representative hardware |
| Visual quality | Unverified | No rendered scene exists |

## Stage 1 tooling
- The USGS preflight workflow is automated-verified: 7 unit tests passed, the live WESM query returned 3 intersecting index records including the 2017 St. Louis project work unit, and the JSON artifact uploaded successfully.
- The metadata-resource inventory identified four AOI-intersecting LAZ tiles (24,282,616 points; 108.54 MiB total); all four direct asset HEAD checks returned HTTP 200. All four original LAS 1.4 headers then passed: point counts, file sizes, projected bounds, compression, and EPSG:6344 + EPSG:5703 WKT agree with VPC. The complete report is preserved in research/results/usgs-2017-aoi-laz-header-inspections.json. Full source re-inspections are now opt-in to avoid redundant rate-limited downloads; routine CI still runs tests and the small WESM query. The official 2017 Accuracy Report and Acquisition Processing Report are now text-extracted in CI. The measured DEM results meet the stated vertical-accuracy limits. Checkpoint counts match their DBF/SHP pairs (35 NVA, 25 VVA, 20 calibration); the QC workbook has one extra Z311 row, and the report narrative/table differ on the calibration-control count (35 narrative vs 20 analysed table/DBF). These discrepancies are recorded. Horizontal accuracy is only visually checked in the report, with no numeric statistic.

## Current blockers / risks
- WESM and per-tile VPC WKT support EPSG:6344 + EPSG:5703/GEOID12B for the 2017 St. Louis QL2 source. Original LAS/DEM headers and independent control points still must confirm it before transforming or baking data.
- [x] VPC polygon intersection identified four AOI LAZ tiles; all four asset links returned HTTP 200. The Arch reference coordinate is in tile 7448_4278.
- [x] Verify all four original LAS 1.4 headers by HTTP Range: LASF signature, LAZ compression, WKT record 2112, EPSG:6344 + EPSG:5703, file size, point count, and projected bounds all match the VPC snapshot.
- [ ] Review project accuracy report and independent NVA/VVA checkpoint data.
- Original LAS/DEM CRS and vertical headers plus project checkpoints must be checked before transformation or baking.
- The 2012 legacy WESM record reports vertical Unknown/GEOID09, conflicting with the OpenTopography Geoid03 catalog; do not use this fallback until resolved.
- City Assessor geometry/height data cannot be redistributed without written permission or a clearly applicable license.
- OSM/Overture and municipal source schemas, coverage, and licenses require AOI-specific review.
- Tile format and dimensions remain experimental decisions.
- Cloudflare Pages preview deployment and limits must be validated.
- No real-GPU benchmark environment has been established.

## Next action
Continue Stage 1 source validation. Inspect the linked metadata XML and point-cloud directory inventory, identify LAZ files covering the AOI, and verify original LAS/DEM headers and project checkpoint accuracy. Do not begin city-data baking or runtime implementation until these gates are satisfied.
