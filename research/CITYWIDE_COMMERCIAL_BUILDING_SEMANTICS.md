# Citywide commercial and business-building semantics

**Status:** PR #295 has passed full citywide source export, spatial association, semantic-package validation, runtime build, and regression tests. Merge and production deployment are the remaining steps.  
**Area:** 2026 U.S. Census St. Louis city (GEOID 29510) plus a 1,500 m context margin.  
**Goal:** Assign useful, evidence-backed game categories and optional tenant/business identities to every commercial/non-residential building that can be supported by public data, while retaining explicit unknown states for the remainder.

## Executive decision

Use a layered evidence model. The project must not infer a business from a building's shape, size, roof, façade, or a broad commercial land-use polygon. A building is assigned a detailed business type only when a mapped business/place record or explicit OSM feature is spatially associated with that footprint. Buildings without that evidence keep a generic use class or unknown.

The preferred citywide point-of-interest source is **Overture Maps Places**, pinned to release 2026-12-16.0 for the first research build. It supplies place names, detailed category taxonomy, addresses, operating status, existence confidence, brand, and per-property source provenance. The new taxonomy has roughly 2,300 categories and supports a hierarchy from broad categories to specific types. Overture documents global coverage but also warns about duplicates, junk records, and incomplete properties; confidence is an existence signal, not a calibrated probability or category-accuracy score.

The City of St. Louis business-license data is a useful independent cross-check, not the sole source. A public October 2025 SLDC snapshot has 6,239 records, while a recent third-party city-data analysis counted 20,968 Overture Places records in St. Louis. That analysis found only 3,106/6,238 geocoded licenses (49.8%) matched an Overture place using a 50 m/name-token heuristic. The match is approximate, and the license snapshot is not a complete or current business register. The official City's current business-license search covers only current-year Graduated Business Licenses and explicitly excludes other license types. Do not assume a missing license means a business does not exist.

## Source hierarchy

1. **Overture Places** — primary detailed business/POI source. Keep ID, name, brand, basic category, full taxonomy hierarchy/alternates, addresses for matching, operating status, confidence, and source provenance. Omit phone numbers, emails, social profiles, and other contact details from the game data.
2. **OpenStreetMap POIs and building tags** — independent source for shop=*, amenity=*, office=*, craft=*, tourism=*, building=*, and building:use=*. OSM shop values describe the type of retail/service location; restaurants and other food/drink venues commonly use amenity=*. Preserve original tags and OSM IDs; keep ODbL attribution and derivative-database obligations.
3. **Commercial occupancy permits and building permits** — potentially valuable independent evidence because the City exposes fields such as NewUse, NewUseGroup1–3, OldUse, OccupantName, address, unit, parcel, and issue/completion/cancellation dates. These can distinguish a permitted occupancy/use from a current business listing, and the dates matter because an old permit is not proof of current operation. The data is published by the Building Commissioner and updated daily/live depending on the distribution. Keep it research-only until the exact distribution terms permit persistent derived runtime use; exclude owner/contact information.
4. **City business licenses** — potentially useful to validate trade names and fill category gaps. The official license search says current-year GBL records only; the October 2025 public snapshot is a historical annual snapshot. The City public-dataset terms provide access without charge but disclaim accuracy; separate City GIS terms prohibit redistribution of GIS information without written permission. Therefore this source is research-only until its exact data distribution terms and reuse rights are confirmed. Do not place its business names, license records, or derived records into the runtime package at this stage.
5. **Assessor land-use and zoning records** — separate parcel-level evidence. Assessor land-use codes describe recorded property use; zoning codes describe the district designation and broad permitted-use context. Neither proves the current tenant or exact activity in a particular building on a multi-building parcel.
6. **Building form / strategic land use** — broad context only. It can support generic use where explicit mapped evidence exists, but never a named tenant or detailed business type by itself.

Google Maps is not an extraction source for this project. Google explicitly prohibits scraping, bulk exporting, indexing, storing, or redistributing business names/addresses and also prohibits using Places coordinates for point-in-polygon analysis or creating derivative content. It would also introduce a paid API dependency and conflict with the no-cost static-data architecture.

## First citywide preview-build coverage

The validated citywide build processes 27,405 accepted Overture place records against 113,594 building footprints across 693 semantic tiles. It assigns 13,672 places directly to building footprints; 5,669 buildings have at least one place record, of which 5,571 have a categorized place. Independent OSM tags classify 3,700 buildings. The new parcel-polygon association links 110,581 buildings to 126,809 unique parcel polygons (134,297 source polygon features, including 7,488 additional features sharing parcel HANDLEs). Another 208 buildings have no parcel polygon match and 2,805 remain explicitly ambiguous or partially covered. Assessor use is available for 110,632 buildings; 9,482 have an Assessor business/use category. Zoning is available for 110,825 buildings: 8,818 have commercial zoning, 2,045 industrial zoning, 99,252 residential zoning, 1,864 unrestricted zoning, 1,223 mixed zoning categories, 1,375 multiple districts, and 66 special-district zoning. The 15,346 OSM point features include 14,601 address points. These figures are from the successful full-city validation artifact, not extrapolations.

The first runtime taxonomy includes professional services, food and drink, retail, automotive, healthcare, education, industrial/logistics, lodging, civic/government, religious, recreation, and mixed-use. It does not pretend that every footprint is a commercial property: most city building footprints are residential, ancillary, or otherwise not individually classifiable as an active business.

### Current parcel polygon spatial association

The address-only parcel join was the main coverage bottleneck: the compiler could only attach Assessor use and zoning when an OSM building/address point or an Overture place supplied a matching normalized address. The City also publishes current parcel polygons keyed by HANDLE through its public Assessor ArcGIS layer. The layer exposes HANDLE, AsrLandUse1/2, Zoning, AsrClassCode, residential/commercial building counts, and other parcel fields. The City's public dataset catalog lists the Current Parcels distribution as updated 2026-08-27. The build queries the full layer in 2,000-feature pages, requests only HANDLE plus polygon geometry, and explicitly transforms the layer's Web Mercator coordinates to EPSG:6344 using ArcGIS geographic transformation WKID 108354 (0.1 m stated accuracy). Each response's CRS is validated before its geometry is accepted. Raw site addresses, owner names, and all other parcel attributes are neither requested nor retained.

Automatic building-to-parcel association is fail-closed:
- A single parcel is accepted only when it covers at least 85% of the building footprint.
- A building spanning multiple lots is associated with multiple parcels only when each contributes at least 15% of footprint area and their union covers at least 85%.
- Overlapping parcel polygons, partial coverage, and ambiguous candidates are not guessed; they remain explicitly unmatched/review states.
- Parcel use/zoning attributes are then joined by exact HANDLE. Existing exact normalized-address associations remain as an independent source and fallback.
- Parcel zoning remains regulatory context, not proof of the current occupant or exact activity. The runtime keeps actual use, tenant/place category, and zoning in separate fields.

This is a research/build-time data join. Parcel polygon geometry is not shipped to the browser. The semantic output remains a compact, separately versioned 500m tile layer attached to stable building IDs.
Runtime semantics are separate from geometry and are streamed only for the nearby 500m building tiles already selected by the building renderer. The runtime validates the semantic manifest, tile index, per-tile compressed/decompressed hashes, projected anchor, and exact building-tile-index hash. A mismatch disables semantic enrichment rather than attaching stale categories to a different building snapshot. Game systems can query the currently resident building record by its stable Microsoft footprint ID; semantic data is removed when its tile unloads.
## Zoning evidence and interpretation

The City publishes a current Land Records DBF with parcel zoning fields and current parcel polygons keyed by HANDLE. The pipeline reads ZONING1, ZONING2, and ZONING3 from the tabular Land Records DBF and spatially associates the parcel handle to building footprints using the current parcel polygons. The public dataset catalog lists the Land Records DBF, current parcel shapefile, and zoning data as updated 2026-08-27. The general public-dataset terms provide free access, disclaim accuracy/completeness warranties, and apply to derived data. No separate SPDX license is declared; the output retains City attribution and terms URL.

Primary district codes are normalized to the City's official A–L descriptions:

| Code | Official district | Game zoning context |
|---|---|---|
| A | Single-Family Dwelling | Residential zoning |
| B | Two-Family Dwelling | Residential zoning |
| C, D, E | Multiple-Family Dwelling | Residential zoning |
| F | Neighborhood Commercial | Commercial zoning |
| G | Local Commercial and Office | Commercial zoning |
| H | Area Commercial | Commercial zoning |
| I | Central Business | Commercial zoning |
| J | Industrial | Industrial zoning |
| K | Unrestricted | Unrestricted zoning |
| L | Jefferson Memorial | Special-district zoning |
| X | Not Zoned (not a primary district) | Not-zoned parcel |

The City also identifies the explicit `X` code as Not Zoned; it is preserved separately from the twelve A–L primary districts. The City also identifies three kinds of overlay districts: Community Unit Plans (CUP), Special Use Districts (SUD), and Form-Based Districts (FBD). The Assessor DBF's three zoning fields are preserved as separate records; they are not assumed to encode every overlay or conditional-use decision. Overlay boundaries and detailed permitted-use rules remain a separate future data task.

These district families are not exclusive statements of current occupancy. The City's zoning FAQ says residential uses are allowed in commercial districts, with district-specific rules and exceptions; a zoning label therefore describes regulatory context, not what is currently operating in a building. The runtime stores exact district codes and does not infer a tenant or business type from zoning alone.

Zoning is deliberately **not** used to name a tenant or overwrite actual-use evidence. A building in an F/G/H/I zone with no tenant evidence remains `unknown` or `generic_non_residential` for current use, with `commercial_zoning` attached separately. A shop mapped inside a J industrial zone remains a mapped shop, with the industrial zoning conflict visible. This handles nonconforming uses, mixed parcels, stale assessment records, and legal exceptions without silently rewriting observed occupancy. Multiple zoning codes remain multiple districts; conflicting zone classes are marked `mixed_zoning`.

The primary association is geometric: the building footprint must be substantially covered by one parcel or a high-coverage union of adjoining parcels. The resulting parcel HANDLE links to the Assessor land-use and zoning records. One parcel may contain multiple buildings, and a building may span multiple parcels; the association therefore retains coverage, method, and confidence and does not imply that every building on a parcel has identical occupancy.

## Building association policy

A place point and a building footprint are different entities. One building may contain many businesses, and one business may occupy multiple buildings. Do not force a one-to-one join.

- **Direct containment:** a place point falls inside exactly one building footprint. This is the strongest spatial association.
- **Address-supported association:** normalized street address and unit/suite information agree, and the place point is within a small, documented distance of the building. Prefer exact address evidence over distance alone.
- **Unique-nearest fallback:** a place point lies just outside footprints because of geocoding/entrance offsets. Accept only within a conservative threshold, with a clear distance margin over the next candidate; record this as lower confidence.
- **Ambiguous:** overlapping footprints, tied candidates, multiple buildings at a shared parcel, or unresolved address/unit conflict. Retain the POI unassigned for review rather than guessing.
- **Multi-tenant:** allow multiple distinct places in one building. Keep their GERS IDs and categories independently. Do not deduplicate different businesses merely because they share a building or address.
- **Mixed use:** a building with both residential and business records is mixed_use; do not erase residential status or choose one tenant as the whole-building use.
- **POI outside a footprint:** keep it as an unassigned place. Do not attach it to the nearest building across a road, rail corridor, courtyard, or parcel boundary without additional evidence.

Each assignment must preserve the POI ID, building feature ID, association method, distance, address evidence, category source, source license, operating status, and confidence fields.

## Stable game taxonomy

Keep the raw source taxonomy and add a project-owned stable category, so source taxonomy changes do not break gameplay. Initial top-level categories:

- Food retail: supermarket/grocery, convenience store, specialty food, liquor store (business type only; no alcohol content is generated).
- Food and drink: restaurant, fast food, café, bakery, bar/pub.
- General retail: department/general store, clothing, books/stationery, electronics, home/furniture, hardware, sporting goods, gifts, auto parts.
- Health: pharmacy, clinic, dentist, veterinary, hospital, medical office.
- Personal services: hair/beauty, laundry/dry cleaning, fitness, repair, personal care.
- Professional services: financial/bank, legal, accounting, real estate, insurance, travel, other office.
- Automotive: gas station, vehicle sales, repair/service, car wash, parking.
- Lodging and visitor services: hotel, motel, lodging, visitor attraction.
- Entertainment and culture: cinema, music venue, museum, gallery, event venue.
- Education and community: school, college, childcare, library, community service, religious use.
- Industrial and logistics: factory, workshop, storage, warehouse, distribution.
- Generic commercial / generic industrial / civic / ancillary / vacant-or-closed / unknown.

The game category is a roll-up for mechanics, not a replacement for source taxonomy. Multiple tenant categories remain attached to a mixed-use building. Vacancy is only assigned where a reliable explicit vacancy/closure source supports it; absence of a POI does not mean vacant.

## First citywide data audit (December 31, 2026)

The pinned Overture Places release 2026-12-16.0 returned 36,377 records for the St. Louis city boundary plus a 1,500 m context margin. After exact boundary filtering and per-source license validation, 27,405 records were retained; 8,972 fell outside the city/context polygon. The retained snapshot contains 248 distinct basic categories: 18,968 places marked open, 582 permanently closed, and 7,855 with unknown operating status. All 27,405 retained records have a name, a category field (663 are explicitly unknown), an address, and a confidence value. Overture confidence is an existence signal, not a calibrated measure of category correctness.

The initial point-in-footprint audit used the exact EPSG:6344 preview-frame transformation recorded in the building tile index. It compared the Overture point against 113,594 city-interior/crossing Microsoft building footprints. Exactly one containing footprint was required for automatic association:

- 13,672 place points were directly contained by a unique building footprint.
- Those direct associations touch 5,369 distinct buildings.
- 2,165 buildings contain more than one Overture place point; the compiler therefore preserves multiple occupants.
- No point in this first sample was contained by multiple building polygons.
- 13,733 place points had no containing city building. Of those, 6,327 had a nearest footprint within 15 m. These remain review candidates and are not automatically assigned because distance alone can cross streets, courtyards, and parcel boundaries.

The same building snapshot has 649 explicitly non-residential semantic matches, 2,564 residential matches, 9,920 unclassified matches, 99,776 unknown matches, and 685 ancillary matches. The current OSM-to-building semantic join exposes 715 buildings with explicit shop/amenity/tourism tags. The compiler can map 3,700 buildings from all explicit OSM tags, including residential, civic, industrial, and ancillary building types. The full first-pass output assigns a non-unknown primary game category to 8,835 buildings: 2,514 residential, 1,650 mixed-use, and the remainder across retail, food, professional services, health, education, industrial, civic, religious, and other categories. Of those, 5,274 buildings have at least one directly contained place with a mapped game category. This confirms that Overture Places materially improves detailed business coverage, while also showing why no single point dataset can safely classify every footprint.

## Assessor parcel-use enrichment

A second source supplies property-use classifications at the parcel address level: the City of St. Louis Assessor's Parcel Joining Data and its 922-entry Assessor Land Use vocabulary. The exporter downloads the tabular CSV and vocabulary directly from the City's public dataset distribution, retains only parcel identifiers, address hashes, Assessor use codes/descriptions, and class codes in the temporary build workspace, and discards raw site addresses, owner names, owner addresses, and contact fields. The hashed join table is not included in the published business-semantic artifact. The City dataset terms are recorded in each output manifest; the dataset is tabular only, and no City parcel geometry is redistributed.

OSM building address components and OSM address-point components are normalized and SHA-256 hashed during the OSM source export. Raw addr:* values are not added to the exported OSM tags. These deterministic hashes are join keys, not anonymization; they are retained only in the short-lived source research artifact and removed from the final building-semantic output. The compiler also loads OSM business POI points (shop, amenity, office, craft, tourism, and related tags) and associates them only when the point falls inside exactly one building footprint. It joins OSM building/address-point hashes to parcel address hashes and uses the address on a directly contained Overture place as a second join path. Unit-specific addresses must match the same unit; if a parcel dataset has unit-level rows and the building address does not match one of them, the compiler does not guess. If multiple building footprints share the same OSM building address hash, that parcel join is quarantined. Parcel-level classifications are retained as evidence with their own association confidence and never overwrite a more detailed Overture tenant category silently.

Assessor use codes are mapped from the City's published descriptions into the same stable game categories. This adds building-level property-use evidence for buildings that have no mapped Overture tenant, while retaining the exact Assessor code and description for audit. Multiple distinct use categories on one matched parcel are classified as mixed-use. The Assessor data is a property-use classification, not a current business directory: it can identify uses such as restaurant, retail, office, industrial, lodging, school, church, and apartment, but it does not establish the current occupant or whether a business is open.

## Compiler and automatic association policy

The first compiler writes a separate semantic tile package keyed to the existing 500 m Microsoft building tile IDs. It does not alter geometry or rendering. Each building receives its stable game category, all associated place records, OSM building tags where a mutual high-IoU match exists, source IDs, source licenses, operating status, and separate association confidence. The validated output assigns 100,060 footprints to residential, 10,829 to a non-residential or mixed-use game category, 38 to ancillary, 2,645 to unknown, and 22 to vacant/unknown. The 10,829 non-residential/mixed-use classifications include 3,712 mixed-use, 2,771 retail, 1,285 industrial/logistics, 973 professional services, 456 food and drink, 364 religious, 337 automotive, 196 education, 164 civic/government, 119 healthcare, 107 entertainment/culture, 78 personal services, 36 lodging, 33 recreation, 14 parking, 173 transportation, and 11 generic commercial/non-residential buildings. The primary category is evidence-based and retains the underlying place, Assessor, OSM, and zoning evidence separately.

Automatic matching is intentionally strict: one Overture place point must be covered by exactly one city building footprint. A nearby point is recorded with its nearest candidate and distance for review, never assigned solely by nearest distance. Buildings can contain multiple businesses; multiple distinct game categories produce a mixed-use building category. A residential building with an independently mapped business occupant is also marked mixed-use. Source disagreement is flagged instead of silently overwritten.

The first game-category rollups are: food and drink, retail, professional services, personal services, healthcare, automotive, industrial/logistics, lodging, education, civic/government, religious, entertainment/culture, recreation, transportation, parking, residential, mixed-use, generic commercial/non-residential, ancillary, and unknown. The exact Overture basic category and full taxonomy hierarchy remain attached for detailed gameplay. OSM tags are used only where explicit and source-matched; a generic building=yes is not treated as proof of commercial use.

This is a citywide coverage baseline, not a claim that every business occupant is known. The next refinement is targeted QA of mixed-use buildings, multi-parcel parcels, and the 2,805 ambiguous/partial parcel associations, followed by additional independently licensed business-place evidence where it can be linked without guessing. OSM office and craft tags are retained as explicit semantic evidence. City occupancy permits and business-license records remain research-only until their reuse terms are independently clear.

## Confidence and coverage reporting

- **High:** a place point is contained by exactly one building footprint, or a parcel covers at least 85% of the footprint (including an accepted multi-parcel union with each contributing parcel covering at least 15%).
- **Medium:** exact normalized address/unit association without sufficient geometric corroboration.
- **Low / review:** partial/overlapping parcel coverage, ambiguous address, multiple candidate buildings, or weak source confidence. Do not automatically assign a named business to a building.
- **Generic only:** explicit building/use tag but no business-specific POI.
- **Unknown:** no adequate evidence.

Report, citywide and per category:
- non-residential building count;
- buildings with detailed POI assignment;
- buildings with generic-only classification;
- unknown/unmatched buildings;
- unassigned POIs;
- multi-tenant and mixed-use buildings;
- closed/temporary-status places;
- association method and confidence distribution;
- duplicate, ambiguous, and out-of-footprint candidates.

Coverage must be measured against all non-residential buildings, not just POI counts. The objective is to maximize reliable coverage without manufacturing detail.

## Licensing and privacy controls

- Overture Places is multi-license. The exporter retains each source provider and its per-source license. It uses the published sources[].license value when present, otherwise only the official attribution table for named providers; accepted licenses are CDLA-Permissive-2.0, Apache-2.0 (Foursquare), and CC0-1.0 (AllThePlaces). Unknown or undeclared source labels are quarantined rather than assigned a guessed license. This is especially important for Overture-generated source labels that are not separately enumerated in the attribution table. Preserve required attribution/notices, including the Foursquare NOTICE when those records are present.
- OSM-derived semantics remain ODbL-1.0 and are kept separate from Microsoft building geometry.
- City business-license data remains research-only pending exact redistribution permission.
- Google Maps business names, addresses, coordinates, and review content are not scraped or stored.
- Do not ingest contact names, private emails, phone numbers, or owner mailing addresses into the game.
- No live third-party APIs in the browser. All runtime data must be static, versioned, checksummed, and spatially tiled.

## Implementation sequence

1. Export and audit the pinned Overture Places snapshot with per-record license filtering and source provenance.
2. Expand the OSM POI semantic export to include office, craft, company, and the relevant business tags, while keeping contact fields excluded.
3. Build a citywide place-to-footprint association compiler with exact containment, address-supported joins, conservative nearest fallback, and explicit ambiguity quarantine.
4. Map source taxonomy to the stable game taxonomy; preserve all tenant records and multi-use relationships.
5. Audit category coverage, false matches, duplicate places, and unassigned places across downtown, commercial corridors, industrial areas, neighborhood strips, and mixed-use blocks.
6. Compile compact, independently streamed semantic sidecars keyed to existing building IDs and 500 m tiles.
7. Integrate labels/interactions into the runtime only after source and association QA passes.

## References

- Overture Places guide: https://docs.overturemaps.org/guides/places/
- Overture Place schema: https://docs.overturemaps.org/schema/reference/places/place/
- Overture attribution/licensing: https://docs.overturemaps.org/attribution/
- OSM shops and amenity tagging: https://wiki.openstreetmap.org/wiki/Shops
- OSM building attributes: https://wiki.openstreetmap.org/wiki/Building_attributes
- City commercial occupancy permits dataset: https://www.stlouis-mo.gov/data/datasets/dataset.cfm?id=110
- City occupancy permits dataset: https://www.stlouis-mo.gov/data/datasets/dataset.cfm?id=6
- City business license search: https://www.stlouis-mo.gov/government/departments/license/business-license-search.cfm
- City public dataset terms: https://dynamic.stlouis-mo.gov/opendata/terms.cfm
- City GIS terms: https://www.stlouis-mo.gov/government/departments/planning/mapping-graphics/terms.cfm
- St. Louis business-license / Overture Places coverage comparison: https://research.taylorgeospatial.org/314maps/questions/business-licenses-versus-overture-ground-truth/
