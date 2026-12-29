# Citywide building source reconciliation

**Status:** research pipeline verified; source geometry is not promoted to the production runtime.  
**Boundary:** U.S. Census TIGER/Line 2026 St. Louis city, GEOID `29510`, plus a 1,500 m context margin.  
**Sources:** Overture Buildings release `2026-12-16.0`; Geofabrik Missouri OpenStreetMap PBF snapshot dated 2026-12-28.  
**Temporary comparison projection:** EPSG:26915. The 4.0 m value in the source-acquisition inventory belongs to the temporary AOI bounding-box inverse-projection/acquisition calculation; it is not a measured error for Overture/OSM building geometry. Source-specific operations into EPSG:6344 are 2.0 m for the WGS84 ensemble used by Overture/OSM and 0.2 m for a verified EPSG:4269 NAD83 source after the four NADCON5 grids are installed. Pairwise overlap results in this report are relative source comparisons, not absolute positional validation.

## Purpose and safety rules

This pipeline measures how the pinned Overture building dataset relates to the current OpenStreetMap source snapshot. It is designed to preserve information, not force a match.

1. Exact OSM object type and ID are the only automatic identity join.
2. Geometry overlap is a review signal, never an identity decision.
3. No spatial candidate is automatically merged.
4. Overture geometry with a source ID absent from the current OSM snapshot is retained. A missing source ID is not grounds to delete or replace a footprint.
5. OSM features without an exact Overture ID match are kept as either spatial review candidates or supplemental geometry candidates.
6. Parent buildings and building parts are reconciled independently; a dual-tagged OSM feature may participate in both layers.
7. Source snapshots, checksums, licenses, timestamps, and provenance are retained in the build artifact.

## Verified source inventory

| Dataset | Parent buildings | Building parts | Other |
|---|---:|---:|---:|
| Overture | 161,145 | 276 | Pinned release 2026-12-16.0 |
| OpenStreetMap | 57,717 | 284 | 289,815 total exported features |

Overture parent-building source records include 139,406 Microsoft ML Buildings records and 57,975 OpenStreetMap source IDs. Overture's building-part source records are OpenStreetMap-derived.

The OSM snapshot was downloaded from Geofabrik as a 202,867,146-byte Missouri PBF. The buffered smart extract was 10,030,281 bytes. The source PBF SHA-256 is `4252a3c43f9c53908e4c63eddd4628e9c78a36b8b8a7339deda3ac84d9dd82dd`; the extracted feature package has SHA-256 `d374b3bb4d7d428ca2b55f8c6ad3eddd547b9844370504ebe976ffa90025e65e`.

## Parent-building identity accounting

The Overture OSM-source identity inventory is completely accounted for:

| Overture OSM source IDs | Count |
|---|---:|
| Exact matches to current OSM building IDs | 57,349 |
| Absent from the full current OSM PBF snapshot | 626 |
| **Total** | **57,975** |

The current OSM building inventory is also completely accounted for:

| Current OSM building features | Count |
|---|---:|
| Exact Overture source-ID matches | 57,349 |
| Spatial-overlap review candidates | 222 |
| Supplemental geometry candidates | 146 |
| **Total** | **57,717** |

The 222 spatial candidates comprise 41 high-overlap candidates (IoU at least 0.8) and 181 partial-overlap candidates (IoU from 0.5 to below 0.8). Of those 222, 214 overlap Overture geometry attributed to Microsoft ML Buildings and 8 overlap Overture geometry attributed to OpenStreetMap. These remain candidates only.

The 146 supplemental parent-building candidates have IoU below the 0.5 spatial-match threshold or no intersecting Overture footprint. Their boundary classifications are 81 inside, 64 context, and 1 crossing the Census boundary. They are not yet promoted to canonical runtime geometry.

## Parent-building geometry comparison

Of the 57,349 exact-ID matches:

- 57,210 have IoU at least 0.999999 and are classified as geometry-identical by this strict comparison.
- 139 have differing geometry.
- 12 of the 139 differences have IoU below 0.8.
- 2 of the 139 differences have IoU below 0.5.

The geometry-difference buckets are:

| IoU bucket | Count |
|---|---:|
| At least 0.999999 (identical threshold) | 57,210 |
| 0.99 to below 0.999999 | 35 |
| 0.90 to below 0.99 | 81 |
| 0.80 to below 0.90 | 11 |
| 0.50 to below 0.80 | 10 |
| Below 0.50 | 2 |

Version comparison shows 58 geometry-different matches where the current OSM version is newer than the Overture source version, and 81 geometry-different matches with equal source versions. Therefore source version alone is not sufficient to decide which geometry should be canonical. Both geometries and their provenance must remain available until a separate geometry-quality policy is approved.

## Building-part identity accounting

| Dataset | Exact ID matches | Unmatched/stale |
|---|---:|---:|
| Overture parts (276) | 275 | 1 stale source ID |
| OSM parts (284) | 275 | 9 supplemental candidates |

The one stale Overture building-part source ID is absent from the full current OSM PBF snapshot. The nine unmatched OSM parts are retained as supplemental candidates. No building-part spatial matches were produced.

## Stale source audit

The validator checks stale Overture source IDs against **all 289,815 OSM features**, not only the building layers.

- 626 stale parent-building source IDs are absent from the full PBF extract.
- 1 stale building-part source ID is absent from the full PBF extract.
- 0 stale source IDs were found in other OSM layers.
- No stale source geometry is deleted or replaced.

This classification means “not present in this pinned PBF snapshot”; it does not assert why the object is absent or make a legal/physical claim about whether a building still exists.

## Coordinate and production limitations

The source exports use the Census 2026 boundary and a 1,500 m context margin. EPSG:26915 is used here as a temporary common comparison projection. The 4 m value recorded in the acquisition inventory describes the AOI bounding-box inverse-projection/acquisition calculation, not the accuracy of the source building geometries. For final project placement, use the source-specific operation into EPSG:6344: WGS84 ensemble to NAD83(2011) is stated by PROJ as 2.0 m, while a verified NAD83 EPSG:4269 source can use the 0.2 m NADCON5 chain after the required grids are installed. Neither operation accuracy establishes the positional accuracy of the underlying source features.

This pipeline does not resolve the Gateway Arch midpoint, independently validate building footprint accuracy, validate roof heights, or construct a pedestrian/vehicle routing graph. It does not modify canonical world assets or browser runtime files.

## Next engineering gates

1. Establish and record a strict, suitable transformation into EPSG:6344; do not silently reuse the 4 m research operation.
2. Review the 12 exact-ID geometry differences below IoU 0.8 and the 146 supplemental parent candidates against independent imagery or authoritative public evidence.
3. Define a geometry selection policy that keeps Overture, OSM, and any independent validation geometry separate, with stable identity and full provenance.
4. Resolve parent/part relationships from explicit source relationships only; do not infer them from overlap alone.
5. Only after those gates, compile a citywide engine-neutral building layer and validate tile seams, geometry integrity, and runtime performance.

## Reproduction

Run the GitHub Actions workflow **Citywide source reconciliation (research)**, or from the repository root:

```sh
python -m unittest tests.research.test_citywide_overture -v
python -m unittest tests.research.test_citywide_osm_pbf -v
python -m unittest tests.research.test_export_citywide_overture -v
python -m unittest tests.research.test_validate_citywide_overture_export -v
python -m unittest tests.research.test_export_citywide_osm -v
python -m unittest tests.research.test_validate_citywide_osm_export -v
python -m unittest tests.research.test_reconcile_citywide_buildings -v
```

The workflow downloads pinned public sources, validates both source packages, writes eight reconciliation assets, validates the combined manifest and checksums, and retains the complete package as a 14-day GitHub Actions artifact.
