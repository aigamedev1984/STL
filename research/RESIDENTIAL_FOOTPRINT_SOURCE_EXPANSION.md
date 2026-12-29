# Residential footprint source expansion research

**Status:** Source research and a reproducible FEMA address-area audit are in progress. No new source is approved for production until coverage, positional quality, temporal currency, and redistribution rights are checked.

## How real-world games and digital twins source cities

The research points to a consistent pattern: large-scale real-world game worlds are not hand-modelled one building at a time. They combine source layers, pre-process them into local runtime assets, and use procedural generation or computer vision to fill different levels of detail.

- **Microsoft Flight Simulator:** uses a tiered world pipeline: photogrammetry where available; DEM plus aerial imagery where not; and DEM plus synthesized ground textures as fallback. Microsoft's public developer explanation describes a large Bing Maps corpus and preprocessing of imagery, photogrammetry, vector data, and environmental masks. Blackshark.ai reconstructed building footprints from 2D satellite imagery with computer vision where photogrammetry did not exist. This is the most relevant pattern for STL: use the best direct geometry where available, then image-derived footprints with confidence and provenance, not arbitrary procedural boxes.
- **The Division (Ubisoft):** reported use of photogrammetry to recreate significant portions of downtown Manhattan. Valuable for landmark and dense downtown fidelity, but not a practical citywide free-data solution.
- **Cities: Skylines and GIS-driven serious games:** researchers import real topographic vectors and rasters, then use procedural rules to construct 3D objects. Other projects use lidar to separate terrain and structures, followed by extrusion and manual refinement of important assets.
- **Spider-Man / OSM-based city generation:** published developer accounts describe using OSM building polygons as the geometric scaffold, then generating 3D building masses procedurally. This works where OSM coverage is dense, but OSM completeness remains variable.
- **Common lesson:** use real footprints for plan geometry; use measured/estimated attributes for vertical massing; apply manual/high-fidelity treatment only to landmarks and places where recognizability warrants it. Keep provenance and uncertainty separate.

## Candidate sources and current disposition

### 1. FEMA / Oak Ridge National Laboratory USA Structures — highest-priority independent footprint candidate

- National polygon inventory developed by FEMA and ORNL using commercial satellite imagery, high-performance computing, machine learning, and computer vision.
- Includes occupancy, primary occupancy, address attributes, unique IDs, imagery date, validation method, area, and some height fields.
- FEMA describes coverage of the United States and territories and an inclusion threshold of structures larger than 450 square feet. This means it can miss smaller sheds, garages, and accessory structures, but is relevant to most ordinary homes.
- Data.gov catalogs the dataset as public and links the license to the U.S. Government Works policy. Preserve federal source attribution.
- A public ArcGIS FeatureServer was discovered for a Missouri regional/state extract. Its layer metadata reports a data edit date of 2023-04-17, so it must not be assumed to be the newest state download. FEMA now updates state data in batches; use the latest state GDB where available after identifying the official current download link.
- **Current action:** this PR adds a bounded address-area audit for 2185 Clifton Ave, retaining returned polygons, address/occupancy fields, imagery date, and validation method as a research artifact. It will establish whether USA Structures contains a footprint at this address and nearby homes. It is not wired into runtime.

### 2. Overture Buildings — essential independent conflation check

- Overture combines OSM, Esri Community Maps, Microsoft Global ML footprints, Google Open Buildings, and other compatible sources.
- Its building theme is ODbL; compatible source licenses are checked before inclusion.
- Overture gives OSM highest priority, then adds compatible sources where they do not overlap. Its documentation notes that ML detections can include false positives and that some true small structures may be filtered by area/geometry rules.
- STL already has a citywide Overture research export/reconciliation pipeline. The current citywide runtime package is Microsoft + OSM; Overture has not yet been adopted as canonical production geometry.
- **Action:** extract Overture around Clifton and compare its source attribution with Microsoft/OSM and USA Structures. Overture may add Esri Community Maps buildings, but it can also share Microsoft/OSM lineage; do not count shared provenance as independent evidence.

### 3. Missouri 2023/2024 six-inch aerial imagery — highest-priority image source

- MSDIS publishes statewide 2023/2024 leaf-off imagery at 6-inch (approximately 15 cm) resolution.
- The AWS Open Data registry lists the Missouri Statewide Aerial Imagery Collection under CC BY 4.0. Missouri DNR and MSDIS describe the imagery as free to the public.
- This is much more detailed than NAIP's typical 0.6m resolution and is a strong basis for roof/footprint segmentation and visual QA in Saint Louis.
- The image service is a dynamic 2023/2024 statewide mosaic. Pin the exact imagery service/release, cite MSDIS, retain acquisition date and imagery vintage, and store only derived vector geometry plus required attribution. Confirm whether service terms impose any additional restrictions before producing distributable derivatives.
- **Proposed use:** use imagery as a human-review/ML input, not as a direct raster runtime dependency. Generate candidate polygons with an open-source segmentation model; compare them to Microsoft, OSM, Overture, and FEMA. Review roof edges, tree occlusion, shadows, detached garages, and small accessory buildings.

### 4. USGS 3DEP / St. Louis 2017 LiDAR — strong complementary geometry signal

- The 2017 St. Louis QL2 collection covers approximately 626 square miles and has about 3.68 points/m² in the indexed project.
- Downloaded city/downtown tiles contain 0 LAS class-6 building points; approximately 63.2% are class-1 unclassified, 30.9% class-2 ground, and 3.6% class-17 bridge deck.
- A previous experiment tried footprint-constrained class-1 returns and demonstrated feasibility, but candidate roof heights were unreliable. It must not be treated as a validated footprint or height source.
- USGS describes 3DEPPCC, an open-source deep-learning point-cloud classification initiative intended to improve 3DEP point-cloud classification.
- **Proposed use:** combine point-cloud classification, DSM/DTM height differences, and high-resolution imagery. This can identify building-shaped elevated surfaces missing from vector datasets. It is a derived candidate source requiring validation; trees, bridges, vehicles, roof appendages, and shadows must be separated.

### 5. NAIP imagery — lower-priority imagery fallback

- USGS NAIP imagery is public-domain and generally around 0.6m resolution.
- Useful for broader validation and older imagery comparisons, but Missouri's 6-inch imagery is much better for small urban house footprints.
- Use NAIP only if finer Missouri imagery is unavailable or to compare temporal changes.

### 6. City of St. Louis CityWorks / Assessor building polygons — strong QA reference, redistribution blocked

- A City GIS CITYWORKS/CW_PRINT BUILDINGS polygon layer exposes address, building identifiers, construction/demolition dates, height, eave height, roof form, base elevation, and roof direction.
- An existing downtown comparison found 167 City polygons and 124 one-to-one geometry matches with Overture, leaving 43 City polygons unmatched. This was a research diagnostic and did not export City geometry.
- The Assessor GIS layer is valuable for QA and identifying missing buildings, but City GIS terms restrict redistribution without written permission. Do not add its polygons or attributes to the game without an applicable open license or explicit permission.
- City parcel downloads are not a substitute: parcels represent land ownership boundaries, not building outlines.

### 7. Real-estate data vendors — useful discovery/validation, not a free source

- Regrid reports 134,971 St. Louis City parcels and 133,695 matched buildings; this suggests high building-to-parcel matching coverage, but the footprint add-on is paid and has contractual redistribution limits.
- Zillow API access is approval-based; its terms prohibit bulk retention/extraction and third-party dataset enrichment. It is not suitable for a static world-data pipeline.
- Listing sites, assessor aggregators, and property search maps are not open building-footprint datasets. Scraping their map imagery or listings would not create a lawful distributable geometry source.
- Use real-estate portals only as leads for locating a property or checking whether a structure exists; never scrape them to build canonical geometry.

### 8. Google Open Buildings

- Google's well-known Open Buildings v3 footprint dataset focuses on Africa, South Asia, Southeast Asia, Latin America, and the Caribbean; it does not provide a suitable contiguous United States source for this St. Louis gap.
- Overture can include Google Open Buildings where that source has geographic coverage, but it is not a meaningful direct US fallback here.


### 9. St. Louis public records — temporal and address evidence, not footprint geometry

The City's open-data portal exposes building permits, demolition permits, building inspections, vacant-building records, parcel data, and city-block data. The permit records include address/parcel references, application and completion dates, project/structure types, and building-related identifiers. The current parcel download is updated periodically.

- These records can help identify a property where a building should exist, distinguish a newly constructed building from an older imagery capture, or flag a demolition that explains why a footprint disappeared.
- Parcel polygons are ownership/land units, not building outlines. Never extrude a parcel or place a building at its centroid.
- Use only the minimum non-personal fields needed for QA (address/parcel key, permit type, dates, structure type, and status). Exclude owner names, mailing addresses, contractor contacts, and other personal/contact fields from the world dataset.
- City GIS mapping terms prohibit redistribution of map information without written permission. Review the specific license/terms of each open-data distribution separately; do not assume that a public portal automatically grants permission to redistribute every GIS layer.
- These records are suitable as temporal and address-validation signals, not as a replacement for a permissively licensed footprint source.

References: https://www.stlouiscity.com/data/datasets/ ; https://www.stlouiscity.com/data/datasets/dataset.cfm?id=24 ; https://www.stlouis-mo.gov/government/departments/planning/mapping-graphics/terms.cfm

### 10. Street-level imagery — useful for existence and façade QA

KartaView provides community-contributed street-level imagery and associated 3D spatial data under CC BY-SA 4.0. Mapillary imagery is also shared under CC BY-SA terms.

- These sources can help answer whether a street-facing structure exists, whether a façade/porch/garage is attached, and whether a building has changed since aerial capture.
- Street-level images do not reliably reveal the complete roof outline or footprint, and image perspective makes them unsuitable for tracing building geometry.
- Keep this as an optional manual QA layer. Preserve image attribution and evaluate share-alike compatibility before distributing any derived data. Do not use images as an automatic footprint source.

References: https://kartaview.org/doc/faq ; https://kartaview.org/terms ; https://help.mapillary.com/hc/en-us/articles/115001770409-CC-BY-SA-license-for-open-data

### 11. Commercial real-estate structure products — useful benchmark, not a no-cost production source

LightBox advertises nationwide structure footprints, persistent structure IDs, heights, ground elevations, surface elevations, and links to parcels, addresses, assessments, and property records. Regrid offers matched building footprints linked to parcels and building-level attributes.

- These products are potentially useful as a one-time completeness benchmark if a free sample or evaluation grant is offered, but their normal access is commercial.
- Regrid's API terms grant a non-sublicensable license; its data rights are restricted to the licensed display/use cases. LightBox's structure data is a commercial product. Do not bake their geometry into a distributable game package without an explicit license permitting that use.
- Because STL is a no-cost project, do not build a runtime dependency on these vendors. Their public product descriptions can inform our schema and QA requirements, but cannot be treated as open data.

References: https://developer.lightboxre.com/apis/structures ; https://lightboxre.com/data/building-footprints ; https://regrid.com/terms/api


## Multi-source strategy recommended for STL

1. **Candidate generation:** Microsoft + OSM + Overture + FEMA USA Structures + licensed high-resolution imagery/LiDAR-derived candidates.
2. **Source identity:** retain each original source feature ID and source release. Never use address strings or parcel IDs as the sole building identity.
3. **Conflation:** exact source IDs first; geometry overlap and proximity only as review signals. Do not merge ambiguous matches automatically. Preserve competing geometries and lineage.
4. **Geometry selection:** prefer validated high-quality outlines, but do not blindly privilege a provider. Measure footprint IoU, centroid displacement, area ratio, topology, roof/ground alignment, and imagery-date compatibility.
5. **Small structures:** explicitly audit source minimum-area thresholds. FEMA's 450 sq ft minimum and Overture's ML filtering can omit sheds, porches, and detached garages. The 15 cm imagery is the most promising way to fill these gaps.
6. **Temporal state:** compare imagery date, construction/demolition dates where lawfully available, and source capture dates. A building can be absent because it was built after the imagery or demolished before a newer source.
7. **Uncertainty:** every footprint needs provenance and a confidence class. Inferred footprints remain distinguishable from direct source footprints and reviewable.
8. **No fabricated filler:** never fill missing residential homes with randomly placed boxes or parcel-centroid extrusions.

## Research references

- Microsoft Flight Simulator SDK and developer architecture: https://docs.flightsimulator.com/html/Introduction/Using_The_SDK.htm and https://developer.microsoft.com/en-us/games/articles/2021/07/microsoft-flight-simulator-the-future-of-game-development/
- Blackshark.ai / Flight Simulator satellite reconstruction: https://techcrunch.com/2020/08/17/meet-the-startup-that-helped-microsoft-build-the-world-of-flight-simulator/
- OSM and Spider-Man-style procedural city generation: https://www.chrismccole.com/blog/city-builder-technical-challenges-of-simphl
- Overture Buildings sources, filtering, conflation, and licensing: https://docs.overturemaps.org/guides/buildings/
- FEMA USA Structures: https://gis-fema.hub.arcgis.com/pages/usa-structures and https://catalog.data.gov/dataset/usa-structures
- Missouri aerial imagery license: https://registry.opendata.aws/mo-gis-imagery/
- Missouri imagery service: https://stateimagery.msdis.missouri.edu/arcgis/rest/services/Missouri_6inch_Statewide_2023_2024_Dynamic/ImageServer
- USGS 3DEPPCC: https://www.usgs.gov/centers/community-for-data-integration-cdi/science/3deppcc-automated-dl-based-point-cloud
- Regrid API terms: https://regrid.com/terms/api
- Zillow API terms: https://www.zillowgroup.com/developers/terms/


### Second model experiment: US-specific Mask R-CNN

A second complementary model is available from the GeoAI project: a Mask R-CNN ResNet-50 FPN detector trained for US building extraction using RGB NAIP imagery and Overture-derived building labels. The checkpoint is MIT-licensed. This model predicts separate object instances rather than one semantic building mask, which may help distinguish neighboring homes.

- Pinned repository: `giswqs/geoai`, revision `dc505797fb4042afdbd2503300e68128a8eee7cb`.
- Pinned checkpoint: `building_footprints_usa.pth`; expected SHA-256 `0a6b80a78475be37a9bb58aa0549276a66461f6fdfa1d959f26d040c4443351b`.
- The 30cm Missouri image chip is resampled to 1m to approximate NAIP training scale, then processed as a padded 512px tile.
- Overture-derived training labels mean this model is not independent of the existing Overture/Microsoft/OSM footprint ecosystem. It is a complementary image-inference technique, not an additional authoritative footprint source.
- Outputs remain research-only and are correlated against FEMA/ORNL candidates and the imagery before any use.

References: https://huggingface.co/giswqs/geoai/tree/dc505797fb4042afdbd2503300e68128a8eee7cb ; https://opengeoai.org/examples/train_building_footprints_usa/


## 2185 Clifton Ave — first comparative audit (2026-12-29)

The Census Geocoder placed the address at approximately 38.61634485, -90.29442526. This is an interpolated address-range location, not a surveyed rooftop point. It lies on/near the street access rather than necessarily at the building centroid; do not treat the address marker as the building's exact location.

The 250 m FEMA/ORNL GeoParquet query returned 161 structures: 138 residential, 9 commercial, 13 industrial, and 1 unclassified. FEMA's current Missouri 2025-09-13 delivery was queried from the public GeoParquet mirror. The feature service's address fields are empty for the nearby residential candidates, so a direct address-to-UUID match is not possible.

Important nearby candidates:
- FEMA UUID 507b511c-dbca-46bb-bf42-b3237e5824ab: residential single-family, 763.94 sq ft, 4.28 m height, source NGA, imagery 2012-11-09, validation Unverified. Its nearest edge is about 29.9 m from the Census address point. It has no strong overlap with a nearby Microsoft footprint. Its area is close to public property-record living-area figures for 2185 Clifton (about 712 sq ft), but that is corroboration only, not proof of identity.
- FEMA UUID 7c3b75ef-e425-4644-bbae-43b3d092703a: residential single-family, 980.09 sq ft, source NGA, imagery 2012-11-09, validation Unverified. It is about 31.3 m from the address point and has approximately 0.54 IoU with Microsoft footprint 1cbf50b025dae8a3a354d8ad875cfdf27219d2572fd3e78741815c9ae99c26cb. This is likely the same nearby building represented by both datasets, not an additional building.
- The nearest explicit OSM building polygon is about 63 m away. There is no OSM building footprint directly matching the likely missing-home candidate.

A 1024×1024 chip from the 2023/2024 6-inch MSDIS imagery was successfully exported around the geocoded address. The chip has approximately 19.5 cm per pixel due to the 200 m square export extent. FEMA outlines and Microsoft outlines were overlaid for inspection. This confirms that the sources have nearby geometry, but the 2012 NGA candidate is partly obscured by tree canopy in the newer image; the exact 2185 property-to-polygon match is not yet proven. Treat the 763.94 sq ft polygon as a high-priority candidate, not as automatically accepted production geometry.

The audit reveals two separate QA lessons:
1. An address marker can be on the street while its house footprint is 20–40 m away. Address navigation should distinguish the interpolated street point from the actual building/parcel location.
2. FEMA can add candidate buildings that Microsoft and OSM omit, but older NGA Unverified geometry must be checked against current imagery before adoption. Source age and validation method matter.

## Open-source image extraction model candidate

- GeoAI publishes a U.S. building-footprint model checkpoint and an example pipeline for converting raster predictions into vector polygons. Its model repository is MIT-licensed.
- An alternative WHU Building Dataset U-Net++ / EfficientNet-B4 model is Apache-2.0; its training dataset is CC BY 4.0 and uses 0.3 m aerial imagery. This is a promising starting point for inference on Missouri's 0.15 m aerial imagery.
- The model's published test IoU is not a guarantee of accuracy in St. Louis. We must test on local blocks with known footprints, trees, shadows, garages, and attached houses. Predictions are candidate masks only; polygon boundaries need review and comparison with source outlines.
- References: https://huggingface.co/giswqs/whu-building-unetplusplus-efficientnet-b4 (Apache-2.0 checkpoint and documented direct PyTorch loading); https://huggingface.co/datasets/giswqs/WHU-Building-Dataset (CC BY 4.0 dataset); https://opengeoai.org/examples/building_footprints_usa/.


### Local model comparison results — 2026-12-29

Both open models were run on the same high-resolution Missouri address chip and their predictions were compared with the nearby FEMA/ORNL source polygons.

- **WHU U-Net++ / EfficientNet-B4:** corrected, model-compatible inference produced 3 roof-mask components, with areas 20.16–62.91 m² (median 33.12 m²). Their centres were 76.6 m, 91.0 m, and 109.6 m from the interpolated address point. Their nearest FEMA polygons were 8.98–14.22 m away, with zero IoU. All nearest matches were older NGA-source features. None is a match for the missing home.
- **US-specific Mask R-CNN:** produced zero building polygons at the 0.5 confidence threshold on the same address chip. Its training labels come from Overture, so it is not an independent source and did not add useful local coverage in this test.
- The closest FEMA/ORNL polygon to the address point remains a 2012 NGA Unverified residential candidate about 29.9 m away. The newer 2023/2024 imagery partly obscures this area with tree canopy, so the match remains unproven.
- **Decision:** neither model's polygons are approved for the world dataset. The image models have not solved this gap. Retain the aerial chip as a manual QA source; do not manufacture geometry from low-confidence predictions.

### Next experiment: address-area 2017 leaf-off LiDAR

The existing point inventory and roof-height experiment cover only four downtown/Arch LAZ tiles. Their absence of LAS class-6 building points cannot be generalized to other parts of the city. The full 2017 St. Louis QL2 survey covers approximately 626 square miles and was collected in February 2017, when deciduous canopy is generally leaf-off.

The next step is to query the official 2017 work-unit VPC catalog using the test-address AOI, identify only the intersecting LAZ tile(s), and inspect their original class/return distributions. If coverage exists, derive research-only roof-surface candidates from unclassified first returns above a locally estimated ground surface, using planar consistency, height variation, return structure, and the high-resolution imagery as cross-checks. This is not equivalent to treating LAS class 1 as buildings. No raw point records will be committed or retained in artifacts.

The USGS 3DEPPCC project is an active effort to classify 3DEP point clouds into building and vegetation classes, but a public source repository/checkpoint was not located during this investigation. Keep monitoring for a releasable implementation; meanwhile, use transparent, testable geometric candidate extraction rather than claiming to reproduce that classifier.


The next research run extracts FEMA/ORNL polygons across the same citywide context bounds used by the Microsoft package. This will quantify source complementarity at city scale rather than infer completeness from one address.

## Citywide FEMA-to-Microsoft/OSM comparison (2026-12-29)

The full FEMA/ORNL extraction used the same WGS84 bounding context window as the current Microsoft source package (the city boundary plus its 1.5 km context margin). It is therefore a citywide-context comparison, not an exact municipal-boundary-only count.

- FEMA/ORNL returned 230,661 valid polygon features in this AOI: 212,018 residential, 10,513 commercial, 3,195 industrial, and the remaining occupancy classes.
- Source lineage: 209,792 NGA features are marked Unverified and carry 2012-11-09 imagery; 20,869 are ORNL features, including 14,747 Manual and 6,122 Automated validation methods.
- ORNL residential subset: 13,294 Manual residential records (13,293 with valid geometry; 12,983 from 2024-10-09 imagery and 310 from 2024-04-15) and 4,519 Automated residential records (2017 imagery).
- Comparison used projected EPSG:26915 geometries and a 3 m centroid-neighbourhood candidate screen. The first broad FEMA-vs-Microsoft comparison found 104,175 features with a Microsoft centroid within 3 m; IoU bands were 5,041 at >=0.8, 77,466 at 0.5–0.8, 21,383 at 0.2–0.5, 285 below 0.2, and 126,484 with no Microsoft centroid within 3 m. This includes all FEMA source classes and is a descriptive comparison, not an accuracy verdict.
- Within the ORNL residential subset, 13,294 Manual features (13,293 valid geometries) were compared against Microsoft and OSM building polygons. 5,043 have no Microsoft or OSM building centroid within 3 m. A further 39 have a nearby centroid but low geometry overlap and should remain a separate review set.
- The 4,519 ORNL Automated residential features are older (2017 imagery); 4,159 have no Microsoft or OSM building centroid within 3 m. They are lower priority than the 2024 Manual features.
- ORNL Manual features have no usable HEIGHT values in this release; they are footprint candidates only. Height recovery must be treated separately, ideally using 3DEP point-cloud/DSM analysis or another independently licensed height source.
- The 5,043 Manual candidates are not yet an approved city-only production count: the shared AOI includes a 1.5 km context margin, and the centroid test is not proof of unique building identity. They need city-boundary classification, imagery validation, and geometry QA before runtime integration.

This strongly supports a multi-source approach: use Microsoft as one source, then add only well-validated, source-distinct ORNL Manual residential candidates; keep old NGA Unverified and 2017 Automated features out of the initial production candidate set.

## Overture Maps source-lineage result (2026-12-29)

The latest available Overture building extract for this STL AOI contains 161,145 building features. Its source breakdown is 103,170 Microsoft-derived records and 57,975 OSM-derived records. No independent Esri Community Maps or other new building-footprint source was identified in this extract. Overture remains useful as a normalized schema and for some semantic classifications, but it does not materially fill the Microsoft/OSM residential coverage gap in this snapshot. The Overture output is therefore not being added as another supposedly independent footprint source.

## Candidate package result (2026-12-29)

The reproducible candidate workflow completed successfully against the latest successful main Microsoft/OSM source artifact. It produced a separate research artifact, retained for 30 days:

- 13,294 ORNL Manual residential records eligible; 13,293 had valid geometry. One invalid source polygon was quarantined rather than repaired or silently accepted.
- 5,043 candidate polygons remained after excluding any ORNL Manual residential feature with a Microsoft or explicit OSM building centroid within 3 m.
- 4,859 candidates use 2024-10-09 imagery and 184 use 2024-04-15 imagery.
- Median recorded footprint area is 599.4 sq ft; min 393.6 sq ft; max 29,739.1 sq ft. The source's approximate 450 sq ft inclusion threshold is not a strict lower bound in the returned polygons.
- The package includes source UUID, release, imagery date, validation method, source/license attribution, input SHA-256 hashes, candidate asset SHA-256, and the exact selection policy.
- The artifact is explicitly marked `research-candidates-not-approved-runtime-source`. No candidate has been added to production runtime.

## Pinned aerial-image segmentation feasibility test

A separate research workflow now runs the WHU Building U-Net++ / EfficientNet-B4 model against the MSDIS address-area aerial chip.

- Model repository: `giswqs/whu-building-unetplusplus-efficientnet-b4`.
- Model revision pinned to `09df9efd323bbd3d56b98b4857129eb9b5baa2d3`; model checkpoint license Apache-2.0.
- Training dataset: WHU Building Dataset, CC BY 4.0.
- Inference: direct CPU PyTorch 2.6.0 with `segmentation-models-pytorch==0.5.0`, `timm==1.0.24`, and pinned `huggingface-hub==0.34.4`. The initial GeoAI wrapper was removed after its current dependency set proved incompatible with the pinned CPU PyTorch/Hugging Face stack; direct inference avoids that dependency conflict.
- The 1024×1024 MSDIS 6-inch chip is georeferenced and reprojected to EPSG:26915 at 0.3 m/pixel to match the model's approximate training ground sample distance.
- Sliding-window inference uses 512 px windows, 256 px overlap, CPU device, and a 0.5 building-probability threshold. The output mask is polygonized into WGS84 GeoJSON with area and mean probability attributes.
- The workflow downloads the latest successful address-audit artifact, runs only on the one 200 m test chip, and retains the output for 30 days. It does not change the browser runtime.
- The model's published 0.9054 IoU is a WHU benchmark result, not a Saint Louis accuracy measurement. Predicted roofs can be confused with tree canopy, shadows, roads, and accessory structures. All predictions remain research candidates.

This experiment tests whether a licensed open model can recover roofs missed by Microsoft/OSM/FEMA without requiring paid imagery or paid inference. Citywide use is contingent on local precision/recall checks against manually reviewed blocks and current imagery.
