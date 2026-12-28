# Building-height recovery and confidence policy

**Status:** Approved engineering policy for research and future production preparation. This document does not approve any inferred height as geographic truth.

## 1. What the 32% figure means

The pinned Overture 2026-12-16.0 / schema v2.1.0 Arch/downtown sample contains 437 parent-building features. All 437 have geometry, but only 140 (32.037%) carry an explicit parent height. The 66 building-part features have 54 explicit heights (81.818%). Coverage is not accuracy: every supplied value still needs feature-level semantic, provenance, topology, and plausibility checks.

The immediate gap is therefore **vertical attributes**, not missing footprints. Footprints can support a ground-plan representation; they cannot by themselves establish building height, roof form, or a traversable building volume.

## 2. Height-source hierarchy

1. **LiDAR-derived measurement (preferred where defensible).** Estimate roof elevation minus local ground elevation using classified returns and a validated ground surface. Require adequate point density, building-footprint assignment, robust roof-surface statistics, class semantics, edge/vegetation rejection, and a documented vertical datum/geoid. Record coverage and uncertainty per feature. The current 2017 data has no class-6 building points; class-1 returns are unclassified and the existing candidate experiment has outliers. Do not promote that experiment directly into production heights.
2. **Independent authoritative height.** Accept municipal, engineering, survey, or owner-provided height only after units, reference point (ground/eave/ridge/top), measurement method, accuracy, date, and redistribution rights are verified. The City Assessor layer is not approved for public redistribution: its field units/method/accuracy are unspecified and its terms restrict redistribution without written permission.
3. **Source-tagged OSM/Overture height.** Preserve exact source object/version and lineage. Validate units and meaning, compare parent/part topology, inspect outliers and contradictions, and check selected values against independent evidence. Overture is mixed-source and many records cite OSM; OSM/Overture agreement is not independent validation.
4. **Floor-count estimate.** Use only when the floor count is credible and a locally calibrated floor-to-floor distribution exists for the relevant building class/district. Store it as an estimate with an uncertainty interval; never write it back as a measured height.
5. **Contextual estimate.** If visual continuity is useful, a conservative district/building-class prior may be used only as a clearly labelled low-confidence display estimate. It must remain distinguishable in metadata and tooling and must never be used for surveying, navigation clearance, or claims of geographic accuracy.

## 3. Required per-feature record

Every building record must retain:
- stable feature ID and parent/part relationships;
- footprint source, source object IDs and versions, source release, retrieval date, and license;
- raw candidate height values and original units/semantics;
- selected height and reference definition (ground-to-eave, ground-to-ridge, top-of-structure, etc.);
- derivation method and algorithm version;
- horizontal and vertical CRS, vertical datum/geoid, and every transformation;
- confidence class, uncertainty interval, sample/point support, and validation evidence;
- review state (unreviewed, accepted, quarantined, or rejected) and reason;
- explicit missing-height state when no candidate passes the gates.

Do not collapse these into one generic height field without the accompanying method and quality metadata.

## 4. LiDAR recovery gates

Before a LiDAR candidate can be accepted:
- use only checksum-verified source tiles and bounded-memory processing;
- validate CRS and vertical reference from original LAS metadata;
- resolve parent/part relationships and assign each point to at most one footprint using a documented rule;
- reject unsupported classes and distinguish building returns from trees, bridges, vehicles, and unclassified returns;
- establish local ground with a robust neighborhood and record its support distance/density;
- derive roof candidates with robust quantiles/planes rather than a single maximum return;
- test sensitivity to footprint erosion, edge buffers, density thresholds, and neighborhood radius;
- compare against independent height evidence not used in derivation;
- quarantine outliers and low-support results instead of auto-repairing them.

The current Arch/downtown LiDAR experiment does not yet pass these gates: there are no class-6 building points, class-1 returns are unclassified, ground references are not universal, and large outliers remain. Generic derivation must exclude the Gateway Arch and other complex landmark structures.

## 5. Parent/part and landmark policy

- Do not copy parent height to every part or sum part heights without resolving vertical reference and overlap.
- Do not transfer a parent height to a separately mapped tower/garage/annex solely because polygons overlap.
- Preserve nested/overlapping features until topology and semantics are resolved; avoid blanket deduplication.
- Gateway Arch is a dedicated landmark with authoritative design dimensions and a separate parametric asset pipeline. Its OSM/Overture 192 m tag is a cross-check; the 63-floor tag is rejected.

## 6. Sequencing and release decision

The citywide height-recovery/bake effort should **not block completion of the framework**, but it must block production claims and final citywide building massing. Continue source research and height-pipeline prototyping in parallel. First stabilize:
- engine-neutral world schema and metadata contract;
- coordinate-transform service and local-origin handling;
- deterministic tile IDs, bounds, feature ownership, and source-snapshot hashing;
- build/bake validation and artifact publication;
- streaming contracts and benchmark instrumentation.

Then bake a controlled downtown subset with explicit height-status classes. OGC 3D Tiles and custom-index candidates must use the exact same source snapshot, geometry, LOD, materials, metadata, local origin, camera scenarios, and feature ownership. A footprint-only feature must remain footprint-only in both candidates; do not add arbitrary extrusion to improve visual completeness. Benchmarking this controlled subset does not certify full-city accuracy.

## 7. Acceptance criteria

A building height can enter a production bake only when its source/method is documented, units and vertical reference are resolved, topology is valid, plausibility checks pass, uncertainty/confidence are assigned, and the applicable independent validation gate passes. Unknown heights remain unknown. Citywide acceptance additionally requires representative independent checks across dense downtown, residential districts, industrial areas, and complex landmarks.

**Current disposition:** research-only. The 32.037% Overture coverage is a known limitation; the remaining 67.963% must be resolved through the hierarchy above or remain explicitly unknown. No percentage target justifies lowering the evidence standard.


## Independent 2012 St. Louis LiDAR candidate

A separate USGS 3DEP acquisition, `MO_STLOUIS_2012`, intersects the approved Arch/downtown AOI in the current USGS Lidar Point Cloud index. This is an independent acquisition from the 2017 St. Louis QL2 collection and is therefore a potentially valuable cross-epoch check for stable buildings. Secondary catalog metadata reports collection on 2012-01-29 through 2012-02-01 and approximately 2.10 points/m². However, the USGS index currently reports the vertical CRS as Unknown, while the secondary catalog reports NAVD88 / GEOID03 metres. This discrepancy must be resolved from original tile LAS headers and project metadata before comparing elevations.

A newer `MO_Northern_SEMO_2021_D21` dataset was also investigated. Its DEM service description includes St. Louis County among a broad list of counties, but the current USGS 3DEP work-unit spatial index did not return that work unit as intersecting the Arch/downtown AOI. It is therefore not assumed to cover the independent City of St. Louis AOI.

The next bounded experiment inventories all 99 2012 LAZ public headers using HTTP byte ranges only, projects the AOI into the USGS index horizontal CRS, and identifies candidate tiles by header bounds. It does not download point records. Only after header CRS, tile coverage, vertical metadata, and source terms are reconciled should a small set of candidate tiles be downloaded for classification and roof-surface inspection.

The 2012 acquisition is older than the 2017 collection. It can provide an independent historical comparison, not current-day truth for buildings constructed, demolished, or modified after 2012. The 2012 and 2017 data must not be compared as if they were simultaneous observations.
