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
