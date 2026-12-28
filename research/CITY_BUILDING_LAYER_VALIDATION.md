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

The City's Mapping and Graphics terms state that map pages are informational and that no information may be sold or redistributed without written permission from the City. The terms also disclaim completeness and accuracy warranties.

**Do not download, persist, bake, redistribute, or incorporate feature records from this layer into the game until written permission is received.** Public accessibility of the REST endpoint is not a license. Do not infer that noncommercial or free-to-play use is exempt.

The City must explicitly answer whether permission covers:
1. Accessing and retaining a research copy of the layer and its attributes.
2. Creating derived building geometry, height/roof attributes, tile packages, screenshots, and other derivative works.
3. Redistributing those derivatives inside a publicly accessible browser game and its downloadable assets.
4. Commercial use, if the game ever becomes commercial, or confirmation that the grant is limited to noncommercial use.
5. Required attribution, notices, update obligations, and any restrictions on source or derivative data publication.

Also request the data dictionary and technical lineage: units; height measurement definition (ground-to-eave, ground-to-ridge, maximum roof, or other); vertical datum/geoid; whether BASEELEV is terrain elevation or another base reference; acquisition date and method; horizontal accuracy; QA process; update frequency; and authoritative owner/contact.

## Critical independence check

The public Assessor Buildings layer (MapServer layer ID 9) also advertises BLDGHEIGHT, EAVEHEIGHT, ROOFFORM, and BASEELEV. The CityWorks layer may be a republished or joined view of the same underlying records. Do not count agreement between these two endpoints as independent validation until the City confirms their data lineage.

The Assessor Building Sections dataset remains separately excluded pending written redistribution permission and adequate technical metadata. This newly identified CityWorks layer is not assumed to be independent of that dataset.

## Bounded pilot acceptance plan

1. Archive the written permission and exact applicable terms with the source snapshot manifest.
2. Retrieve a bounded downtown pilot, not the full city, with stable source identifiers and source metadata.
3. Profile null/zero/outlier distributions for all height and roof fields; confirm units and reference semantics with the City before converting values.
4. Compare footprints with the pinned Overture snapshot using spatial matching, overlap/IoU, centroid displacement, split/merge diagnostics, and manual review of representative cases.
5. Test height/eave/base-elevation values against independent LiDAR-derived roof-minus-ground measurements with documented ground support, vertical datum transformation, and uncertainty. Never validate LiDAR-derived heights against the same LiDAR surface used to derive them.
6. Measure coverage and errors by neighborhood, building type, and height band; report unmatched and ambiguous matches rather than silently selecting.
7. Only promote fields that pass provenance, license, semantic, and accuracy gates. Retain per-feature source identity, raw value/unit, reference definition, transformation, uncertainty, and review state.

## Decision

**Proceed with the permission and metadata inquiry; do not ingest feature records yet.** If the City grants the necessary rights and supplies sufficient technical definitions, run the bounded pilot. If permission is denied or the required metadata cannot be established, reject the source for game-data redistribution and continue with licensed open sources plus validated LiDAR.

This source investigation does not change the existing rule that unknown building heights remain unknown. The failed floor-count fallback remains rejected.
