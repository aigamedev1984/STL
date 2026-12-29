# Building recovery and estimation pipeline

**Status:** Research and candidate generation. No image-model or inferred building geometry is automatically approved for runtime.

## Objective

Recover buildings missing from the current Microsoft/OSM city package while preserving actual block layout and footprint placement. The city should not become a plausible-looking generic city: each building must have traceable evidence, uncertainty, and source lineage.

The production geometry pipeline should distinguish:
- **Observed footprint:** a source polygon with known provider and release.
- **Corroborated candidate:** independent sources support the same building and approximate outline.
- **Estimated footprint:** a model-derived polygon with explicit confidence and review state.
- **Unknown / unresolved:** no reliable footprint; do not invent a building.

## Current strongest free sources

### 1. Missouri 2023/2024 six-inch leaf-off aerial imagery

- MSDIS dynamic ImageServer: https://stateimagery.msdis.missouri.edu/arcgis/rest/services/Missouri_6inch_Statewide_2023_2024_Dynamic/ImageServer
- Native pixel size: 0.15 m (six inches); northern Missouri was collected in 2023 and southern Missouri in 2024.
- AWS Open Data registry lists the statewide imagery under CC BY 4.0. Preserve attribution: Missouri Spatial Data Information Service (MSDIS), Missouri Statewide Aerial Imagery Collection, 2023/2024.
- This is the primary image input for roof segmentation and manual QA. It is substantially better than typical 0.6 m NAIP for detached houses, garages, and narrow rooflines.
- Keep the image itself out of runtime; compile derived vectors and required attribution into local assets.

### 2. USGS 2017 St. Louis QL2 LiDAR

- A real 2017 LAZ tile intersecting the residential QA area was downloaded from the official USGS delivery host and validated against the VPC inventory, LAS header, bounds, point count, CRS, and streamed SHA-256.
- The tile contains 8,185,480 points at approximately 3.638 points/m². It has 5,048,479 class-1 unclassified points and 3,127,392 class-2 ground points, but no class-6 building points.
- The absence of class 6 is not evidence that buildings are absent. Class 1 must not be relabelled as buildings.
- Practical extraction: build a local ground model from class-2 points, calculate height-above-ground for unclassified first returns, then use local planarity, roughness, point density, roof-height range, and aerial-image agreement to propose roof surfaces. Tree canopy, bridges, vehicles, and roof appendages must be rejected or kept uncertain.
- Keep raw LAZ temporary. Store only derived polygons, summary statistics, checksums, and source metadata.

### 3. FEMA / ORNL USA Structures

- Official source: https://gis-fema.hub.arcgis.com/pages/usa-structures
- Latest Missouri delivery used in this audit: 2025-09-13.
- ORNL Manual residential records use 2024 imagery (primarily 2024-10-09). This is the strongest independent, recent residential footprint source found so far.
- Citywide first-pass conflation identified 5,043 Manual residential candidates in the city-plus-context AOI. Exact polygon comparison of the 3,004 candidates whose Census GEOID places them in St. Louis city classified 75 strong duplicates, 1,052 possible overlaps, 270 near-adjacent within 1 m, 633 near-adjacent 1–5 m, 765 low-overlap candidates 5–10 m away, and 209 low-overlap candidates more than 10 m away.
- The 974 candidates more than 5 m from existing Microsoft/OSM polygons are being written to a separate research-only local GeoJSONL layer. They are not automatically accepted; adjacent homes, rowhouses, additions, and attached structures need imagery and topology review.
- The source has no usable per-building height in this release.

### 4. USACE National Structure Inventory (NSI) 2026

- API: https://nsi.sec.usace.army.mil/nsiapi/
- Official technical documentation: https://www.hec.usace.army.mil/confluence/nsi/technicalreferences/latest/technical-documentation
- The public API supports a county/FIPS query and returns point-based structure records. Public attributes include occupancy, estimated footprint area, footprint source and ID, building height, story count, and a source link to USA Structures where applicable.
- This is useful for corroborating that a structure exists and for weak fallback estimates of height/stories. It is not a footprint polygon source.
- USACE explicitly describes NSI as a modeled regional screening inventory, not authoritative building-by-building truth. Locations may be footprint or parcel centroids; multiple records can represent mixed occupancy in one footprint; detached garages are generally not separate.
- Use NSI only as a secondary attribute/evidence layer. Do not let its points move footprints or define building outlines. Ignore population, value, and other non-rendering attributes.

### 5. Open City Model (OCM)

- Project: https://github.com/opencitymodel/opencitymodel
- St. Louis City (FIPS 29510) has three 2019-jun CityGML/CityJSON partitions.
- OCM provides LOD1 3D buildings, footprint area, height, source attribution, and UBID under ODbL-1.0. Its source lineage includes Microsoft US footprints, Microsoft 2017 footprints, OSM, and LA County LARIAC.
- OCM heights are partly estimated using a simple footprint-area-to-height regression. This is a low-confidence height fallback, not measured roof height.
- Because its geometry largely shares Microsoft/OSM lineage with STL, treat it as a cross-check and possible historical-source supplement, not an independent coverage source. Audit source IDs and overlap before adoption.

### 6. Overture, OpenBuildingMap, and other footprint aggregators

- Overture combines OSM, Microsoft, Google Open Buildings, Esri Community Maps, and other compatible sources. The current STL Overture extract has no independent Esri Community Maps source in this area, so it did not fill the known coverage gap.
- OpenBuildingMap combines OSM, Google Open Buildings, and Microsoft footprints and estimates some heights from GHSL. It is useful for conflation and height cross-checks, but not independent evidence where its lineage overlaps existing inputs.
- Keep provider/source lineage per feature. Do not count a re-packaged copy of Microsoft or OSM as a new independent detection.

## Street-level imagery: useful, but not the footprint source

### KartaView and Mapillary

- KartaView images and 3D spatial data are published under CC BY-SA 4.0; its public photo API supports location searches without authentication. Terms: https://kartaview.org/terms and API FAQ: https://kartaview.org/doc/faq
- Mapillary states that contributed imagery is CC BY-SA. Its imagery and map-feature APIs can support targeted inspection: https://help.mapillary.com/hc/en-us/articles/115001770409-CC-BY-SA-license-for-open-data
- These sources are valuable for validating visible facade, apparent storeys, roofline shape, additions, and whether an address corresponds to a building. They are not suitable for accurately tracing the building's full footprint because the camera sees the facade obliquely.
- Use street imagery as corroboration for attributes and identity, not as the geometry authority. Store image attribution and capture date; if derived output is treated as an adaptation, retain CC BY-SA obligations.
- First check local coverage. Do not assume every St. Louis street has current imagery.

### Google Street View and Google satellite imagery

Google's current Maps Platform terms prohibit extracting/scraping Google Maps content for use outside the service and explicitly prohibit tracing or digitizing features from satellite imagery to build 3D/terrain models or constructing a location index from Street View imagery. Therefore, do not scrape, download, trace, or train the persistent STL geometry pipeline on Google Maps/Street View content. It may be used only within a compliant Google Maps application, not as a source for our local building files.

## Computer-vision models tested and next

- WHU Building U-Net++ / EfficientNet-B4 was run on the 200 m 2023/2024 aerial chip at 0.3 m pixels. At the 0.5 probability threshold it produced three roof candidates; a lower threshold produces more small masks but also more false-positive risk. Visual review showed it missed many visible roofs, particularly where tree canopy and shadows obscure outlines. It is not accepted as a standalone footprint generator.
- A US-trained Mask R-CNN model trained on NAIP and Overture-derived labels produced zero candidates on the same chip. Its training labels are not independent of Overture and its local performance was not useful.
- Next model experiment: SpaceNet 2 Mask R-CNN R50-FPN, trained on 30 cm imagery and tested across Las Vegas, Paris, Shanghai, and Khartoum. It may transfer better to our 0.3 m imagery, but St. Louis performance is unknown. Its weights and training data are CC BY-SA 4.0; any derived candidate layer must preserve attribution and share-alike obligations. Keep the output in research artifacts until local precision/recall is measured.
- Do not use model benchmark scores from other cities as STL accuracy claims. Thresholds must be calibrated against manually reviewed St. Louis blocks.

## Estimation and acceptance rules

1. **Footprint position and outline:** prefer the most recent directly observed polygon. Otherwise accept a model-derived outline only when high-resolution imagery and an independent source (LiDAR/NSI/ORNL/OSM) corroborate it.
2. **Height:** prefer local LiDAR roof-minus-ground measurement. Next use an explicit, source-tagged height. Next use an independent OCM/NSI height estimate with a low-confidence flag. Never treat footprint area regression as measured height.
3. **Storeys:** use explicit source attributes where credible; otherwise combine NSI's estimated story count with street-level facade evidence and aerial roof structure. Keep uncertainty and avoid false precision.
4. **Missing structures:** use ORNL Manual and image segmentation as a candidate queue. Do not fabricate footprints from parcel polygons or interpolate a house merely because a parcel exists.
5. **Temporal change:** use imagery dates, permits, occupancy records, and demolition records to detect buildings that have been built or removed. These are change signals, not footprint geometry.
6. **Topology:** ensure buildings do not overlap roads, cross parcels in impossible ways, float above terrain, or contradict attached-building relationships. Preserve source feature identity and provenance.
7. **Runtime:** only validated geometry enters the production tile package. Candidate layers stay separate and can be regenerated.

## Licensing and source boundaries

- Missouri aerial imagery: CC BY 4.0; retain attribution.
- FEMA/ORNL USA Structures: U.S. Government Works as catalogued by Data.gov; retain FEMA/ORNL attribution.
- Microsoft Global ML Building Footprints: CDLA-Permissive-2.0.
- OSM: ODbL-1.0; keep its data and attribution lineage explicit.
- OCM / OpenBuildingMap: ODbL-1.0.
- KartaView / Mapillary imagery: CC BY-SA 4.0.
- SpaceNet 2 model weights and training data: CC BY-SA 4.0.
- City Assessor/CityWorks polygons remain blocked from runtime because redistribution terms are not established. Real-estate portals and paid parcel vendors are not free redistributable footprint sources. Parcels are not building footprints.
- Never persist Google Maps imagery-derived geometry.

## Immediate implementation sequence

1. Generate and store the 974-feature ORNL/Microsoft/OSM gap candidate layer in research/results/, with manifest, source attribution, exact overlap metrics, and ODbL share-alike treatment.
2. Query NSI 2026 for St. Louis City and match its public footprint/height/story attributes to existing footprints and gap candidates without using its points as outlines.
3. Test SpaceNet 2 aerial segmentation on the same local image chip; compare against WHU and manual QA.
4. Build an unconstrained LiDAR roof-surface candidate extractor from class-1 first returns and class-2 ground, then intersect/score with aerial candidates.
5. Check KartaView/Mapillary coverage and use available street imagery to corroborate selected candidate identity and storey/roof attributes.
6. Expand to citywide tiles only after local precision/recall and source-coverage checks are measured.
