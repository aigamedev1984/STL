# City of St. Louis building-layer validation

## Research status

**Bounded noncommercial research pilot authorized by project owner; production ingestion remains gated.** The CityWorks CITYWORKS/CW_PRINT ArcGIS MapServer exposes a polygon feature layer named BUILDINGS (layer ID 3) with building-height and roof attributes. Its advertised extent appears to cover the City of St. Louis. This is a credible local lead for improving building massing and roof form, but the City GIS terms create a hard redistribution gate.

Primary references (reviewed 2026-12-28):

- Layer metadata: https://maps8.stlouis-mo.gov/arcgis/rest/services/CITYWORKS/CW_PRINT/MapServer/3
- Service layer catalog: https://maps8.stlouis-mo.gov/arcgis/rest/services/CITYWORKS/CW_PRINT/MapServer/layers
- City Mapping and Graphics terms: https://www.stlouis-mo.gov/government/departments/planning/mapping-graphics/terms.cfm
- City public datasets portal: https://dynamic.stlouis-mo.gov/opendata/downloads.cfm
- City GIS data guidelines: https://www.stlouis-mo.gov/data/guidelines/gis-datasets.cfm

## Verified from public layer metadata

- Layer name/type: BUILDINGS, polygon feature layer, ID 3.
- Service: CITYWORKS/CW_PRINT, MapServer.
- Spatial reference advertised by the layer: WKID 102100 / EPSG:3857.
- Layer extent: X -10,054,396.316 to -10,038,825.321; Y 4,655,536.723 to 4,689,242.128 in the advertised Web Mercator coordinates. The extent is consistent with citywide coverage but is not a completeness proof.
- HasZ=false: the service does not provide Z-enabled building geometry in this layer. Height/roof fields are attributes, not measured 3D surfaces.
- Relevant attributes include BLDGHEIGHT, EAVEHEIGHT, ROOFFORM, BASEELEV, ROOFDIR, RoofDirAdj, Boundary_T, Const_Date, Demo_Date, GlobalID, BuildingId, and ParcelId.
- Boundary_T has coded values Existing and Demolition.
- The published layer metadata does not specify the units or vertical reference of the height/elevation fields, the measurement method, accuracy, acquisition date, maintenance cadence, or source lineage.
- The layer's copyright text field is blank in the indexed metadata. A blank copyright field is not a grant of rights.

## Use boundary and project-owner direction

The project owner has clarified that this is a free, noncommercial city simulation and that the project will not sell or redistribute the City's source dataset. The owner authorizes a bounded technical evaluation of the publicly exposed service. This is an engineering instruction, not a legal determination that every possible use is permitted.

The pilot queries only the Arch/downtown AOI, keeps feature records in memory during processing, and emits aggregate QA statistics only. It does not commit, publish, bundle, or attach feature records, identifiers, addresses, or source geometries to the repository or game. Public runtime outputs must not reproduce City source records. If City guidance or applicable terms are determined to prohibit this limited evaluation, stop and quarantine the source.

The City's terms are understood to prohibit sale or redistribution without written permission and to disclaim completeness/accuracy warranties. The project will not sell or redistribute source records. If the game is commercialized, or downloadable assets expose source data, pause and obtain a specific rights review.

## Technical provenance gate

The following technical metadata must be established before using any field as a measured height or elevation: units; height reference (ground-to-eave, ground-to-ridge, maximum roof, or other); vertical datum/geoid; BASEELEV meaning; acquisition date/method; horizontal/vertical accuracy; QA; update frequency; and data lineage. Public metadata does not currently provide these definitions.

## Critical independence check

The public Assessor Buildings layer (MapServer layer ID 9) also advertises BLDGHEIGHT, EAVEHEIGHT, ROOFFORM, and BASEELEV. The CityWorks layer may be a republished or joined view of the same underlying records. Do not count agreement between these two endpoints as independent validation until the City confirms their data lineage.

The Assessor Building Sections dataset remains separately excluded pending written redistribution permission and adequate technical metadata. This newly identified CityWorks layer is not assumed to be independent of that dataset.

## Bounded pilot acceptance plan

1. Query only the bounded downtown AOI, with a strict feature-count cap.
2. Profile field completeness and distributions without converting values until units and reference semantics are established.
3. Compare footprints with pinned Overture using spatial matching, IoU, centroid displacement, split/merge diagnostics, and representative visual QA; publish aggregate findings only.
4. Compare candidate heights against independent LiDAR roof-minus-ground measurements with documented ground support, vertical datum, and uncertainty. Never validate LiDAR-derived heights against the same LiDAR surface used to derive them.
5. Report coverage and errors by district and building class, retaining unmatched and ambiguous counts.
6. Promote no field until provenance, applicable-use, semantic, and independent accuracy gates pass.

## Decision

Proceed with the owner-authorized bounded noncommercial research pilot. The query tool emits aggregate statistics only and leaves production eligibility false. A positive data profile does not establish measurement accuracy or rights to redistribute source records. Do not include City source records or source geometries in public runtime packages. Stop if City guidance or applicable terms prohibit the limited evaluation.

Unknown heights remain unknown until units, semantics, provenance, and independent validation pass. The failed floor-count fallback remains rejected.

## First bounded live sample — 2026-12-28

The first live query completed successfully against the existing Arch/downtown bounding box, with a 5,000-feature safety cap. It returned 177 polygon features, all with geometry (3,047 vertices across 193 rings). The layer marked 167 as `Existing` and 10 as `Demolition`.

Aggregate attribute profile:

| Field | Present | Aggregate observation |
|---|---:|---|
| BLDGHEIGHT | 165 / 177 | Median 70.017; p90 225.113; maximum 398.519 (raw source units unknown) |
| EAVEHEIGHT | 165 / 177 | Median and p90 are both zero; maximum 245.519. Treat as suspect until semantics and zero-value meaning are established. |
| BASEELEV | 165 / 177 | Median 456.443; range 397.993–473.219 (raw units and vertical reference unknown) |
| ROOFFORM | 165 / 177 | 149 Flat, 11 Gable, 5 Hip |
| Boundary_T | 177 / 177 | 167 Existing, 10 Demolition |

This suggests a potentially useful height attribute for a subset, but it is not a 93% citywide coverage result: the denominator is the 177 records returned by this layer, not the 437 Overture parent buildings in the same broad AOI. The layer has materially fewer records than Overture, so geometry matching is required to establish which buildings it represents and how many are unmatched. The height values are not converted or accepted because units, reference point, measurement method, accuracy, vertical datum, and source lineage remain unknown. The numeric pattern (including BASEELEV near 456 and BLDGHEIGHT near 70) may be consistent with customary units, but this is not proof and no unit assumption is permitted.

The first report is aggregate-only. It contains no feature IDs, addresses, raw feature records, or source geometries. Artifact: GitHub Actions run 52359675951, artifact 18077826045 (30-day retention). Its SHA-256 is `ad25b0761584af91d9258fca57ef8c05aa10da0202447962ecc3d1379552cb9a`.

**Current result:** promising candidate for geometry-matched height enrichment, not an approved production height source. Next: spatially match the 177 CityWorks footprints to the pinned Overture snapshot, quantify one-to-one/ambiguous/unmatched matches, and compare candidate height scales only as a diagnostic. Do not treat agreement with Overture as independent validation where source lineage overlaps.

## Spatial correspondence result — pinned Overture 2026-12-16.0

A second live, aggregate-only run compared the CityWorks layer against the pinned Overture parent-building snapshot in EPSG:6344. The City layer returned 167 `Existing` polygons; 158 have a non-null BLDGHEIGHT attribute (94.6% of this layer's existing records). This is not citywide coverage.

At an intersection-over-union threshold of 0.50:
- 124 of 167 CityWorks existing polygons matched one-to-one to Overture parents.
- 43 CityWorks existing polygons had no candidate at or above the threshold.
- 124 of 437 Overture parent polygons had a CityWorks candidate; 313 had none.
- No ambiguous CityWorks polygons were found at this threshold.
- Median IoU among one-to-one matches was 0.813 (p90 0.931).

For 46 one-to-one pairs with IoU at least 0.80 and positive height values in both sources, the City raw-height / Overture-metre ratio had median 5.585, p90 10.992, spanning 0.381–32.528. This spread is not consistent with a safe universal unit conversion. Overture has mixed lineage and may share OSM sources; this is a scale diagnostic, not independent validation.

The exact number of matched CityWorks buildings with a non-null BLDGHEIGHT is now reported separately by the matcher. Do not treat a geometry match as proof of height semantics or positional accuracy. City units, ground/eave/ridge reference, vertical datum, acquisition method, accuracy, and lineage remain unresolved. No City height is production eligible.

### Matched-height coverage (first cross-tab pending)

The latest run found 118 of the 124 one-to-one CityWorks matches with BLDGHEIGHT, compared with 80 matched Overture parents with positive `height_m`. The 46 high-IoU pairs used for the raw-unit ratio are a stricter subset (IoU >= 0.80). A cross-tab is being added to distinguish City-only, Overture-only, both-source, and neither-source height coverage; do not infer a net coverage gain by subtracting 80 from 118 until that overlap is measured.

## Final matched-height cross-tab — 2026-12-28

The aggregate-only cross-tab across the 124 accepted one-to-one CityWorks/Overture footprint matches found:

| Height attribute presence | Matched buildings |
|---|---:|
| Both CityWorks BLDGHEIGHT and Overture height_m | 78 |
| CityWorks only | 40 |
| Overture only | 2 |
| Neither source | 4 |
| **Total one-to-one matches** | **124** |

Within this matched subset, Overture has positive height values for 80/124 buildings (64.5%). The union of the two sources has a non-null height attribute for 120/124 (96.8%). CityWorks contributes 40 additional candidate height attributes absent from Overture for these matched buildings. This is a meaningful enrichment opportunity, not a verified-height result: every CityWorks value remains unapproved because units, reference point, measurement method, vertical datum, accuracy, and lineage are unresolved.

Across the full CityWorks sample, 158/167 Existing records (94.6%) have BLDGHEIGHT. Only 124 of those 167 Existing polygons matched Overture at IoU >= 0.50; 43 remain unmatched. Conversely, 313/437 Overture parent polygons had no CityWorks candidate. CityWorks therefore cannot replace Overture as the footprint base.

Additional field-quality observations:
- EAVEHEIGHT is zero on 149/165 non-null records; only 16 values are positive.
- ROOFDIR is zero on 160/165 non-null records; only 5 are positive.
- RoofDirAdj is zero on all 165 non-null records.
- ROOFFORM is present on 165 records: 149 Flat, 11 Gable, 5 Hip.
- BASEELEV has 165 values, but units and vertical reference remain unknown.

For the 46 high-IoU (>=0.80) matched pairs with positive height values in both sources, City raw-height / Overture metre ratio: p10 3.179, median 5.585, p90 10.992, range 0.381–32.528. The wide spread rules out a safe universal unit conversion. This ratio is only a diagnostic; Overture's mixed source lineage means it is not independent truth.

Two aggregate-only JSON reports are committed under `research/results/`. They contain no City feature IDs, addresses, raw feature records, or source geometries. Source run, artifact, and checksums are recorded in `research/results/cityworks-pilot-provenance.json`.


## Next metadata inspection gate
The aggregate report now preserves the layer's public schema metadata (layer description, copyright text, geometry type, spatial reference, field aliases, field types, lengths, and coded domains) alongside the aggregate feature profile. This may clarify whether the service documents units or measurement definitions. If it does not, those semantics remain unknown and must not be inferred from numeric distributions or visual plausibility.


## CityWorks layer schema findings — 2026-12-28

The live ArcGIS layer metadata was captured in a second aggregate-only run. The layer description and `copyrightText` are empty; the layer is an `esriGeometryPolygon` layer in Web Mercator (WKID 102100 / latest WKID 3857). This metadata contains no data dictionary explaining units, vertical datum, height reference, acquisition method, or accuracy. An empty copyright field is not treated as a license grant.

Field schema:
- `BLDGHEIGHT`, `EAVEHEIGHT`, and `BASEELEV`: `esriFieldTypeDouble`, with aliases identical to field names and no domain descriptions.
- `ROOFFORM`: string.
- `ROOFDIR` and `RoofDirAdj`: integer.
- `Boundary_T`: string with coded values `Existing` and `Demolition`; domain description is only "Type of Boundary".
- Construction and demolition dates are date fields.

This confirms the service's schema is technically queryable but does not resolve the semantics required for measured 3D geometry. No unit conversion or height reference can be inferred from field types, field names, distributions, or plausible-looking values. CityWorks remains a candidate enrichment source only.

## Strict geometry-overlap sensitivity — 2026-12-28

The matcher now repeats the aggregate height-scale diagnostic at stricter polygon IoU thresholds. This tests whether the earlier spread is mainly caused by weak footprint correspondence.

| Minimum IoU | Paired heights | Median City raw units / Overture metre | p10–p90 | Full range |
|---:|---:|---:|---:|---:|
| 0.80 | 46 | 5.585 | 3.179–10.992 | 0.381–32.528 |
| 0.85 | 33 | 5.601 | 3.147–9.078 | 0.381–32.528 |
| 0.90 | 21 | 5.670 | 3.231–12.824 | 0.381–32.528 |
| 0.95 | 3 | 5.670 | 4.981–5.752 | 4.809–5.773 |

The median remains near 5.6 as the geometry threshold tightens, so the scale discrepancy is not explained solely by loose polygon overlap. However, the highest-overlap sample contains only three pairs, and Overture heights are not independent ground truth. This result does **not** identify CityWorks units, establish a conversion factor, or validate the City measurements.

The CityWorks layer remains aggregate-only and research-only. The 40 City-only height attributes are candidates for a later independent comparison against LiDAR roof-minus-ground evidence; they are not yet accepted building heights. No source records, feature identifiers, addresses, or City geometries are committed.
