# Architecture Decision Register

This register separates promoter-approved product decisions from technical hypotheses that still require evidence. Update it whenever a decision changes.

## Approved decisions

### D-001 — Product scope
**Decision:** v1 is a Saint Louis 3D explorer: walk, fly, orbit landmarks, change time of day, and take a guided cinematic tour.  
**Reason:** establish a polished, bounded foundation while leaving clean extension points.  
**Status:** Approved by project owner.

### D-002 — World scale and origin
**Decision:** 1 world unit = 1 metre. Origin is the ground-level midpoint between the Gateway Arch legs.  
**Status:** Approved by project owner.

### D-003 — Visual direction
**Decision:** clean stylized realism, emphasizing geographic accuracy, recognizable silhouettes, lighting, materials, and environmental composition rather than claiming photorealism.  
**Status:** Approved by project owner.

### D-004 — Hosting
**Decision:** GitHub Pages for production and Cloudflare Pages for pull-request previews, subject to free-tier and deployment validation.  
**Status:** Approved direction; technical validation pending.

### D-005 — Geographic sources
**Decision:** OpenStreetMap primary for suitable vector data; Overture Maps secondary; USGS 3DEP for terrain/elevation/lidar; City and County open data as supplements.  
**Status:** Approved source priority; source-by-source license and coverage checks pending.

### D-006 — Geographic expansion
**Decision:** Expand outward in gated geographic rings. Ring 5 (County-scale expansion) is a stretch goal, not a promise for the initial release.  
**Status:** Approved by project owner.

### D-007 — Performance goals
**Decision:** target 60 FPS at 1080p on a representative midrange laptop at Medium and at least 30 FPS on representative integrated graphics at Low.  
**Status:** Approved as goals; representative test hardware and acceptance methodology must be established.

## Technical decisions still open

### T-001 — Horizontal CRS
**Provisional source CRS:** EPSG:6344 (NAD83(2011) / UTM zone 15N), metre units. The live USGS WESM record for project MO_Saint_Louis_Lidar_2017_B17 / work unit MO_StLouis_2017 reports horiz_crs=6344 for the downtown-intersecting work unit.  
**Remaining discrepancy:** the same MSDIS ImageServer REST properties expose WKID/EPSG:26915 (NAD83 / UTM zone 15N). WESM and VPC tile WKT support EPSG:6344, and four intersecting LAZ files are available. A range-only inspection of the Arch tile's original LAS header and independent control/check points must confirm the delivered source coordinates before final approval. See RESEARCH_AUDIT.md.  
**Status:** EPSG:6344 supported by WESM; original file headers, independent control points, transformation accuracy, and local-origin checks pending.

### T-002 — Vertical datum
**Current candidate:** EPSG:5703 (NAVD88 height) with GEOID12B for the 2017 St. Louis work unit, as reported by WESM, the survey report, and sampled per-tile VPC WKT. The older 2012 work unit is reported by WESM as vertical Unknown/GEOID09, conflicting with an OpenTopography Geoid03 catalog record; do not use it until source files and metadata are reconciled.  
**Validation required:** inspect vertical CRS metadata for every elevation/height source. Never combine ellipsoidal and orthometric heights, or different geoid models, without an explicit documented transformation.

### T-003 — Spatial tile representation
**Candidates:** OGC 3D Tiles with glTF content; custom lightweight versioned tiles; potentially a clearly bounded hybrid.  
**Validation required:** benchmark size, request count, parse/decode cost, memory, rendering cost, LOD, metadata queries, toolchain maturity, and maintainability.

### T-004 — Tile dimensions and hierarchy
**Candidates:** 256 m, 512 m, and hierarchical subdivision.  
**Validation required:** test dense downtown, riverfront, and open-space content; measure request overhead, culling granularity, streaming churn, and memory.

### T-005 — Terrain representation and sampling
**Candidates:** tiled mesh/heightfield strategies at multiple levels of detail.  
**Validation required:** actual USGS coverage, quality level, vertical accuracy, source resolution, shoreline behavior, file size, and visual inspection.

### T-006 — Building height strategy
**Candidate priority:** lidar-derived measurement with verified source classes/ground model; Overture/OSM source-tagged heights with feature-level provenance and verified units; local assessor attributes only if units, method, accuracy, and redistribution rights are verified; floor-count-derived estimates; building-type/neighborhood estimates.  
**Validation required:** compare against known surveyed/published heights and lidar where available; carry provenance and confidence per building.

### T-007 — Preview hosting
**Current proposal:** Cloudflare Pages.  
**Validation required:** deploy a pull-request preview, verify asset paths, caching, CORS, file-count and per-asset limits, and teardown/retention behavior.

### T-008 — Automated test stack
**Candidates:** a maintained TypeScript unit-test runner and Playwright for browser automation.  
**Validation required:** maintenance, license, browser support, deterministic CI, setup complexity, and report artifacts.

### T-009 — City Assessor building layer
**Finding:** the public Assessor Buildings layer exposes polygon geometry and BLDGHEIGHT/EAVEHEIGHT/ROOFFORM/BASEELEV fields, but the REST schema does not specify units, measurement method, or accuracy; it also reports HasZ=false. The City's Mapping Division terms prohibit sale/redistribution without written permission.
**Decision:** do not include this layer or derivatives in public runtime data unless written permission or an applicable redistribution license is obtained. Internal QA use is also subject to the applicable terms.
**Status:** Excluded from public build pending permission and technical metadata.

## Decision policy
A technical choice is not locked merely because it appears in this register. Mark it **Approved** only after its validation criteria are met and the rationale/alternatives are recorded. Keep a dated change history for reversals.
