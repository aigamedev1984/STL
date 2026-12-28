# Building Height Recovery and Accurate 3D Reconstruction Plan

**Status:** Approved research/design workstream; production reconstruction deferred.  
**Decision date:** 2026-12-28  
**Scope:** Saint Louis City first, with St. Louis County expansion only after the City pipeline is validated.  
**Quality objective:** A geographically faithful, traversable simulation—not merely plausible skyline art.

## 1. Decision

The 32% explicit Overture height coverage is a source-attribute coverage statistic, not a ceiling on eventual model coverage. We must not fill the other 68% with unlabelled guesses. The project will pursue multiple independent measurement sources and retain per-building provenance, uncertainty, source date, and quality tier.

Proceed now with source inventory, pilot experiments, data contracts, and validation design. Defer mass production geometry generation until the coordinate/vertical-datum model, terrain, building identity, build pipeline, streaming, LOD, and browser performance architecture are stable.

## 2. Why the current LiDAR experiment is not enough

The 2017 downtown 3DEP project has strong project-level vertical QA (NVA RMSEz 0.037 m; 95% confidence 0.072 m). This is not a guarantee of each building's extracted roof height. The four inspected AOI tiles contain no class-6 building returns; 63.242% of their points are class 1 (unclassified), and class 1 must not be relabelled as building without evidence. The first footprint-constrained roof-candidate experiment had substantial outliers and incomplete ground support. Its output remains research-only.

The 2024 MSDIS six-inch imagery provides excellent visual context and footprint QA, but it is orthophotography, not direct height measurement. OSM/Overture agreement is not independent validation because Overture records cite OSM source objects.

## 3. Source strategy (ordered by evidentiary value)

### A. Authoritative measured geometry
- Seek public, redistributable City/County building-height, floor-count, as-built, plan, and 3D building records.
- Ask the relevant public agencies for written clarification where terms or redistribution rights are ambiguous.
- City permits, occupancy, inspections, parcel, and assessor datasets can help identify structures, dates, floors, additions, demolition, and use. Treat them as corroborating administrative evidence, not automatically as measured geometry. Do not publish restricted assessor geometry or attributes without explicit permission or a clear license.

### B. LiDAR roof-to-ground measurement
- Inventory current 3DEP LAZ/DEM coverage for the full City and adjacent County, not just the four 2017 downtown tiles. Capture acquisition dates, point density, classification scheme, vertical/horizontal CRS, geoid, project accuracy report, and public-domain/redistribution terms.
- Prefer recent, well-classified point clouds. 3DEP point clouds include returns from structures and vegetation; bare-earth DEMs deliberately remove buildings. Use the point cloud, not a bare-earth DEM, for roof heights.
- Segment each footprint into roof planes/clusters; derive a local ground reference from classified ground points around the footprint; robustly reject trees, wires, bridge decks, roof equipment, and adjacent structures.
- Combine multiple estimators (plane fitting, robust cluster statistics, roof-edge sampling, and spatial consistency). Do not use a single p95 return as truth.
- Preserve point count, density, classes, ground support distance, roof coverage, plane-fit residuals, estimator spread, and confidence. Reject or quarantine weakly supported estimates.

### C. Photogrammetry / stereo / multi-view reconstruction
- Evaluate licensed/free aerial stereo pairs, oblique imagery, and multi-view photogrammetry with known camera models and acquisition dates.
- Use stereo parallax and multi-view reconstruction to derive roof elevations and, where image coverage permits, facade geometry. A single nadir orthophoto cannot determine building height.
- Validate camera calibration, image alignment, ground control, occlusion, and independent checkpoint residuals before using outputs as measured geometry.
- Keep imagery licensing and derivative-work permissions explicit. Do not assume a publicly viewable image service permits bulk extraction or redistribution.

### D. Administrative corroboration and constrained estimation
- Use verified floor counts and known floor-to-floor ranges only as a secondary estimate where direct measurement is absent. Account for mixed-use podiums, mezzanines, high-ceiling industrial spaces, roof structures, and nonstandard residential floors.
- Cross-check addresses and parcel/building IDs, permits, occupancy certificates, inspections, demolition, and temporal changes.
- Preserve the estimate formula and uncertainty interval. Never convert an estimate into a measured height field.
- If no reliable evidence exists, keep height unknown. A game-ready placeholder may be generated for distant background only, visibly classified as procedural and excluded from accuracy claims/collision-critical use.

### E. Landmark-specific reconstruction
- Treat the Arch, Old Courthouse, stadiums, bridges, major civic buildings, and distinctive skyline structures as bespoke assets with dedicated authoritative drawings, survey control, engineering/architectural sources, and independent dimensional checks.
- Mathematical design models and public imagery are references, not as-built certification. Do not generalize a landmark method to ordinary buildings.

## 4. Building data contract

Every building and building part must carry:
- stable source and project IDs; parent/part relationship; footprint geometry and source version;
- geometry/height source, license, attribution, acquisition date, processing version, coordinate and vertical datums;
- measured/estimated height, base elevation, roof elevation, roof form, floor count (if supported);
- method identifier, source point/image count, quality metrics, confidence/uncertainty interval;
- quality tier, validation status, temporal status, and explicit rejection/quarantine reason.

Keep source facts separate from derived values. Preserve raw inputs and deterministic derived outputs. Changes in source data or algorithms must produce new versioned outputs, never silently overwrite prior evidence.

## 5. Quality tiers and acceptance gates

- **Tier A — authoritative:** as-built, surveyed, or authoritative public 3D/height data with usable terms and traceable accuracy.
- **Tier B — measured and validated:** LiDAR or photogrammetric reconstruction with independent checkpoints, documented uncertainty, and passing class-specific thresholds.
- **Tier C — corroborated estimate:** administrative floor/building records and constrained estimation. Useful for provisional massing, not equivalent to measured geometry.
- **Tier D — procedural placeholder:** explicitly synthetic. Suitable only for distant/background visual continuity, never for claims of accurate geometry or authoritative collision.

Define numeric thresholds after pilot testing against street-level traversal and camera distances. Report completeness and error by building class, not only a citywide average. At minimum report signed bias, MAE, RMSE, 95th-percentile absolute error, confidence calibration, and percent accepted at each tier. Validate footprint XY separately from height Z.

## 6. Pilot programme

1. Select a stratified sample of 100–200 buildings across low-rise residential, row houses, commercial blocks, high-rise towers, industrial buildings, complex roofs, and landmarks.
2. Inventory current 3DEP point clouds and metadata over those samples; identify where newer data supersede 2017.
3. Compare robust footprint-constrained LiDAR methods against independently measured heights for the sample.
4. Test stereo/oblique reconstruction only where suitable imagery and licensing exist.
5. Reconcile administrative records for the same buildings; quantify how often they add valid corroboration.
6. Publish per-class error, coverage, uncertainty, runtime cost, and licensing findings. Do not select an estimator from aggregate averages alone.

## 7. Scheduling and dependencies

**Can proceed during Stage 1:** source inventory, licensing review, data-contract design, small pilot acquisition, algorithm research, and validation-set construction.

**Must wait for framework/build functions:** full-city asset baking, final LOD generation, collision mesh generation, production tile hierarchy, and mass runtime integration. These depend on stable world coordinates, terrain/vertical datum handling, building identity, streaming boundaries, asset versioning, and measured browser performance.

**Mandatory Stage 2 gate:** no production city release until the height pipeline has independent validation, source provenance/licensing, tiered completeness reporting, and explicit handling for unknown/low-confidence geometry.

## 8. No-cost tool direction

Use open formats and free/open-source processing where possible: PDAL for point-cloud filtering/ground normalization, GDAL/OGR for raster/vector transforms, Python scientific/geospatial tooling for robust estimation, and glTF/GLB for runtime assets. Tool choice is subordinate to reproducibility, licensing, accuracy, and performance; avoid adding dependencies to the browser runtime for offline data preparation.

## 9. External source leads

- USGS 3DEP provides point clouds and elevation products; USGS describes lidar as capturing returns from surfaces including structures and vegetation, while bare-earth DEMs remove structures. Use LidarExplorer/National Map to inventory coverage and project metadata.
- USGS 3DEP products are free of charge and without use restrictions; confirm the specific source item metadata as part of each ingestion manifest.
- Missouri DNR/MSDIS documents statewide imagery and lidar programmes. The 2024 six-inch imagery is useful for visual review but does not itself provide height.
- St. Louis City's open-data catalogue lists parcels, building permits, inspections, occupancy and other building records. These are potential identity/temporal/corroboration sources; each dataset's current terms and fields must be reviewed before use.

This plan is a research and production gate, not approval to treat any current estimate as accurate geometry.
