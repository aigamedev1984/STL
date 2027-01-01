# Unity World Package Consumption Profile — Version 1

**Status:** Phase 1 world-package contract and gameplay-overlay reference validator implemented; no Unity importer is claimed to exist.  
**Depends on:** [Unity Survival Game Architecture](UNITY_SURVIVAL_GAME_ARCHITECTURE.md), the engine-neutral world schemas in scripts/world, and the Phase 0 inventory.  
**Purpose:** specify how the future Unity runtime consumes Saint Louis geography without coupling gameplay to package internals or weakening geographic identity/provenance.

## 1. Executive decisions

1. **The Python pipeline remains authoritative for geographic preparation.** Unity does not reacquire public datasets, perform source normalization, assign geographic identities, or silently repair source geometry at runtime.
2. **The current citywide static-world candidate is not directly importable as the final production world package.** The canonical `STLWorldPackageManifest` schema 1.0.0 now integrates the citywide identity registry and references the real layer-specific packages. However, the current layer packages still use separate 500 m indexes and do not provide the normalized owner-tile/independent-LOD contract. The first fresh post-pipeline-fix candidate must be independently inspected before it can be accepted.
3. **The normalized owner-tile contract is the engine-neutral reference format.** It defines a global EPSG:6344 metre grid, canonical feature ownership, cross-tile fragments, independently checksummed LOD resources, and a spatial index. It is a contract reference, not proof that a production citywide package already exists in this exact form.
4. **A new release-level world-package manifest must bind the existing layer contracts together.** It should reference existing versioned manifests and sidecars rather than duplicate their data or force a speculative monolithic binary format.
5. **Persistent identity is mandatory before gameplay persistence is bound to citywide features.** Citywide source feature IDs are package-local identifiers. The citywide identity registry must be generated/reconciled from source provenance and include explicit feature bindings.
6. **Production coordinates use a stable gameplay datum, not survey control.** Adopt the Library of Congress HAER Gateway Arch site-level locator as the named game coordinate origin. Record its source, EPSG:6344 transform operation and operation accuracy, and EPSG:5703 vertical reference. It is not a surveyed Arch midpoint and must never be described as survey control. The same consistent frame is sufficient for city-scale navigation and visual alignment; landmark placement is verified visually rather than by demanding survey-grade control.
7. **Geography, gameplay overlays, and Unity presentation remain separate packages/layers.** The address-search index is not a gameplay dependency and is excluded from the Unity world contract.

## 2. Existing source contracts (verified in repository)

The following schemas are implemented by Python validators/builders and are the baseline to preserve:

| Contract | Current version | Responsibility |
|---|---:|---|
| STLWorldDataset | 1.1.0 (legacy 1.0.0 accepted) | Normalized source features, geometry, provenance, CRS and local-origin state |
| STLTileManifest | 1.0.0 | Global tile grid, canonical owner catalog, per-tile payload refs/checksums |
| STLTilePayload | 1.2.0 | Owner metadata, base geometry fragments, LOD declarations and LOD resource descriptors |
| STLTileLODResource | 1.0.0 | Independently checksummed fragment geometry for one tile and one LOD |
| STLTileSpatialIndex | 1.0.0 | Tile coordinates, bounds, deterministic neighbor list |
| STLBakeManifest | 1.0.0 | Canonical input/build metadata, source snapshots, coordinate operations, output checksums |
| STLWorldIdentityRegistry | 1.3.0 | Persistent IDs for physical features and semantic places, source aliases, lifecycle/successors and package-local feature bindings |
| STLWorldSemanticGraph | 1.1.0 | Evidence-bearing semantic/topology relationships; not a complete navigation graph |

STLWorldDataset schema 1.1.0 replaces the former survey-midpoint wording with the adopted HAER site-level game datum. The validator continues to accept schema 1.0.0 using its original anchor contract; new datasets must use schema 1.1.0 and explicitly declare that the locator is not survey control.

Authoritative implementations:
- scripts/world/validate_world_dataset.py
- scripts/world/bake_world_tiles.py
- scripts/world/validate_tile_manifest.py
- scripts/world/validate_tile_fragments.py
- scripts/world/validate_bake_manifest.py
- scripts/world/tile_spatial_index.py
- scripts/world/semantic_identity.py
- docs/PERSISTENT_WORLD_IDENTITY.md

### 2.1 Normalized dataset contract

STLWorldDataset schema 1.0.0 requires:
- horizontal CRS EPSG:6344;
- linear unit metre;
- axis order [east, north, up];
- explicit Gateway Arch site-level locator game-datum record (not a surveyed midpoint);
- origin state unresolved or resolved;
- stable package-local feature ID and supported feature kind;
- 3D GeoJSON-style geometry (Point, MultiPoint, LineString, MultiLineString, Polygon, MultiPolygon);
- at least one provenance source record with provider, dataset, source ID and license;
- typed/validated height method, confidence and review state where applicable.

An unresolved origin is valid normalized source data, but it is not valid input to a production tile bake. A resolved origin must record the HAER locator source, anchor precision class `site_level_locator`, `survey_control=false`, projected EPSG:6344 coordinates, EPSG:5703 elevation reference, evidence references, and a known coordinate-operation accuracy no worse than 5 m, the exact operation description, transform-grid manifest SHA-256, and pyproj version. This is a stable gameplay datum, not a claim that the locator is the Arch's surveyed midpoint. The Unity importer must preserve the distinction between the origin datum and local landmark geometry.

### 2.2 Generic owner-tile contract

The deterministic baker uses grid ID epsg6344-global-v1, project grid origin [0,0], and half-open tile bounds (minimum inclusive, maximum exclusive). Tile size is a positive manifest parameter; do not hardcode 500 m in the Unity parser.

The manifest contains:
- source snapshot ID/release, feature count and order-independent feature-ID-set SHA-256;
- grid ID, origin, tile size and boundary rule;
- feature catalog with package-local feature ID, feature kind, deterministic ownership anchor/method/version and owner tile ID;
- sorted tile records with integer coordinates, exact project-space bounds, relative payload path, SHA-256, canonical owner feature IDs and fragment feature IDs.

The tile payload contains:
- schema 1.2.0 and tile ID;
- horizontal/vertical coordinate reference, [east,north,up] axis order and metre unit;
- geometry policy and LOD-level declarations;
- owner feature metadata without duplicated source geometry;
- base geometry fragments with stable fragment IDs and canonical owner references;
- one independently checksummed LOD resource descriptor per declared LOD.

The current default geometry LOD declarations are lod0=0.0 m, lod1=0.1 m, lod2=0.25 m, lod3=0.5 m. These are geometric simplification error bounds, not distance thresholds or claims about source positional accuracy. The importer must validate that each resource belongs to the same tile/snapshot/feature and preserve the source feature identity across all LODs.

### 2.3 Identity contract

The persistent identity registry uses stl:<entity-type>:<UUIDv5>. Its UUID namespace and source tuple rules are implemented in semantic_identity.py. Geometry, position, tile ID, LOD, mesh index and runtime instance ID are not identity inputs.

The registry's feature_bindings map current normalized feature IDs to persistent identity IDs. This mapping is a package-local join; gameplay saves store persistent identity IDs only. Source aliases, lifecycle status, merge/split successors and license lineage must remain available.

The existing downtown registry does not cover all citywide features. The citywide registry is a required data-build deliverable, not an importer-side ID-generation workaround. Registry schema 1.3.0 adds a distinct place entity type for source-derived semantic places/POIs, separate from physical building identities. Existing 1.1.0 and 1.2.0 UUIDv5 identities are preserved during migration. Schema 1.3.0 now reserves persistent place identities separately from physical building identities. Citywide Microsoft building source IDs are stable provider/source IDs but are not the persistent stl UUIDv5 identities. The candidate package build includes separate building, road, green-space, water, bridge, and terrain layer manifests; the candidate release packager does not currently assemble them into the generic STLTileManifest/STLTilePayload contract.

### 2.4 Independently inspected citywide candidate artifact

The retained candidate archive was downloaded and its inner release archive independently opened. The outer GitHub Actions artifact is 179,048,447 bytes (SHA-256 `999e81153ec40f1d81c7c38ac5265f2d933d05ff2fd88e5ece96414cd152cbd5`). The inner release archive is 89,766,152 bytes (SHA-256 `c640e0cd5a6719bf18e85b1c772eeb9c95ab7be5c2bb7ccaa5cda1e81a198472`). Its world-release.json identifies STLStaticWorldRelease schema 1.0.0, release stl-world-2026-12-31-snapshot-a, status candidate_incomplete, deployable false, and 5,557 assets. All 5,557 release-manifest paths, byte counts and SHA-256 values were independently checked with zero mismatches; all 5,559 SHA256SUMS entries also matched.

| Candidate layer | Manifest type | Source features/ways | Occupied tiles | Geometry fragments |
|---|---|---:|---:|---:|
| Buildings | STLPreviewBuildingTileIndex 1.0.0 | 152,283 | 1,025 | Tile-clipped footprint records |
| Roads | STLPreviewRoadTileIndex 1.0.0 | 69,320 source ways | 1,027 | 86,877 |
| Green space | STLCitywideGreenSpaceTileIndex 1.0.0 | 17,722 | 917 | 21,527 |
| Water | STLCitywideWaterTileIndex 1.0.0 | 1,090 | 532 | 1,741 |
| Bridges | STLCitywideBridgeInventory 1.0.0 | 1,244 candidates | Inventory, not a separate geometry tile set | 781 renderable ways |
| Terrain | STLCitywideTerrainGrid 1.0.0 | Raster | One citywide grid | 768 × 1,536 samples |

The candidate release manifest also lists a citywide business-semantics index and 3,508 non-authoritative residential height estimates. The address-search index is present for browser use but is explicitly excluded from the Unity game package contract.

The citywide business semantic index records 113,594 city building records and 27,405 Overture Places. Its tile records also contain 1,127 OSM POI records, giving 28,532 unique source place IDs across the two provider families. It reports 5,571 buildings with categorized places and 3,700 classifiable from explicit OSM tags. It does not contain Assessor use or zoning enrichment. These are partial gameplay-relevant semantic hints, not a complete building occupancy or use census. Place IDs are not building IDs; place-to-building associations carry a method/confidence and are not proof of ownership, occupancy, verified entrances or current operating status.\n\nA further audit of the 113,594 building-semantic records found **13,818 records with an osm_source_feature_id and OSM tags**. The compiler obtains these from an upstream osm_building_semantic_match record, but the emitted citywide semantic record does not retain the match method/confidence or a uniqueness proof. These are valuable cross-source association candidates, not yet safe persistent-identity aliases. Do not merge them into Microsoft building identities until the upstream match provenance, uniqueness, and relationship semantics are exposed and validated. This is a possible route to preserving continuity with the 437 downtown OSM/Overture building identities, but it is not assumed.

Road tile fragments carry a source way ID and canonical source-way reference. The same source way may have many tile fragments, but gameplay identity belongs to the source road entity, not each fragment. Green-space and water tile payloads carry source feature IDs plus clipped fragment IDs. Bridge candidates are a separate semantic/inventory layer: inferred water crossings are candidates, not verified bridge structures.

### 2.5 Semantic place identity and association

The candidate's business-semantics layer includes Overture Place UUIDs and OSM POI node IDs. The persistent identity registry is extended to schema 1.3.0 with a distinct place entity type:
- Overture Places use provider Overture Maps Foundation, dataset places, the Overture place_id, and the applicable Overture dataset license.
- OSM POIs use provider OpenStreetMap, dataset upstream:place, and the OSM node source ID/license.
- Do not merge place IDs into building IDs by name, address or proximity.
- Preserve explicit association method/confidence between a place and a building identity.
- Preserve all source-provider/license provenance in the semantic sidecar; the identity alias is not a substitute for provenance.

Place IDs remain stable across tile movement and semantic reclassification. Existing 1.1.0/1.2.0 UUIDv5 identities must survive registry migration unchanged. The candidate archive still contains only the downtown 1.2.0 registry; a citywide 1.3.0 registry has not yet been generated.

### 2.6 Citywide terrain header and unresolved raster details

The actual terrain header records:
- dimensions 768 columns × 1,536 rows;
- spacing_east 20.55188671875006 m and spacing_north 19.586533203125025 m;
- local preview origin_east −13,197.994731781073 m and origin_north +18,114.718331416138 m;
- absolute projected sample origin easting 731,870.3049433593 m and northing 4,296,985.276733398 m;
- horizontal EPSG:6344, vertical EPSG:5703, units metres;
- gzip-compressed little-endian Float32 row-major samples;
- 4,718,592 raw bytes, 4,068,558 compressed bytes, two NaN NoData samples;
- vertical_base relative_to_game_coordinate_datum_elevation and anchor elevation 136.37397346304624 m;
- the HAER site-level game datum is now the adopted coordinate origin; the current candidate's frame ID and terrain header remain provisional until the package is regenerated under the final contract.

The source compiler establishes a north-up raster: row 0 is the northernmost row and row indices increase southward; columns increase west-to-east. The local and absolute origin coordinates refer to the centre of sample [row 0, column 0], not the outer raster corner. The raw array is C-order row-major little-endian Float32. Preview terrain schema 0.2.0 and citywide terrain schema 1.1.0 now declare `grid_registration=pixel_center`, `row_order=north_to_south`, `column_order=west_to_east`, and signed sample steps; both validators enforce these declarations. The existing candidate artifact predates this metadata and must be regenerated before Unity import.

## 3. Package families and current gaps

Do not conflate these three existing product forms:

| Package family | Current purpose | Unity disposition |
|---|---|---|
| Normalized dataset + generic owner-tile bake | Engine-neutral geometry, owner/fragments, LOD, manifest and spatial index | Canonical schema reference; requires resolved origin and complete identities for production |
| Citywide static-world candidate | Current citywide layer-specific 500 m packages and preview/semantic sidecars | Candidate input source only; not final Unity package contract |
| Downtown preview package | Browser reference assets, preview identity/semantic sidecars and terrain | QA/reference fixture; not a citywide production package |

Current candidate citywide packages have separate layer-specific indexes/manifests in a provisional local preview frame. The building compiler projects CRS84 input to EPSG:6344 using a non-ballpark operation and subtracts the temporary HAER Gateway Arch site-level locator; roads use the same shared preview anchor; green-space and water compilers reuse that building compiler's preview anchor and 500 m tile size. The candidate's road index uses epsg6344-preview-anchor-500m-v1, not epsg6344-global-v1. The candidate archive does not yet embed the separate citywide STLWorldIdentityRegistry build product, and its citywide layer manifests do not declare the generic baker's four independent LOD resources.

Do not silently rewrite the candidate coordinates into the generic global grid, fabricate missing LOD descriptors, or treat the downtown identity registry as citywide. Any conversion/rebake must be deterministic, versioned, independently validated, and traceable to exact source snapshots.

## 4. Canonical world package envelope

The canonical engine-neutral release root is `STLWorldPackageManifest`, schema `1.0.0`, written to `world-package.json`. It is a new envelope around the actual component packages; it does not invent a generic citywide tile manifest, spatial index, or LOD resource set that the current data does not provide.

The production packaging CLI performs these steps in order:

1. Builds the legacy static candidate and its `world-release.json` audit inventory.
2. Removes the standalone citywide address-search directory. Address lookup is not a game capability and is not part of the Unity package.
3. Builds the citywide `STLWorldIdentityRegistry` schema `1.3.0`, preserving the existing downtown identities and adding citywide building, road, green-space, water, and place identities.
4. Writes `downtown-detail.json`, a component descriptor for the downtown regional-detail geometry. It uses the unified identity registry and citywide terrain; the embedded preview identity and terrain assets are audit-only.
5. Writes `world-package.json`, refreshes the legacy audit manifest and checksums, validates the package, and deterministically rebuilds the archive.

### 4.1 Package identity and coordinate frame

The envelope binds:

- Stable `package_id`, `world_id`, immutable `release_id`, and a deterministic `build_id` derived from source-artifact lineage and pipeline provenance.
- Coverage scope `stl-city-of-st-louis`, explicitly described as playable source coverage represented by component indexes—not a legal boundary or a metropolitan coverage claim.
- Horizontal CRS EPSG:6344, vertical CRS EPSG:5703, metre units, east/north/up axis order, and a stable frame ID.
- A status-bearing Gateway Arch site-level HAER coordinate datum. The current schema 1.0.0 terrain source is explicitly provisional; schema 1.1.0 may declare the game datum adopted after its source contract is present. The package envelope preserves that status and the source limitations; it never promotes provisional data to adopted.
- Source, projected coordinates, vertical normalization elevation, transform operation, transform-grid SHA-256, pyproj/PROJ versions, and known transform accuracy. The HAER locator is site-level reference information, not survey control.
- The distinction between the coordinate datum and each terrain grid's first sample origin. The citywide terrain schema 1.1.0 validator now enforces pixel-centre registration, row/column orientation, C-order samples, and signed sample steps. The package records this as a validated source-data contract while separately keeping `terrain_downtown_alignment=pending_unity_visual_fixture`; the Unity visual fixture must still verify terrain-to-downtown geometry alignment.

### 4.2 Component contract

Components are declared as an array of independently versioned packages. Each entry carries a stable ID, kind, role, required/optional status, runtime priority, schema version, manifest path, asset paths, dependencies, source provenance, summary, and runtime policy.

The initial component set is:

| Component | Responsibility | Runtime policy |
|---|---|---|
| `terrain` | Citywide terrain grid | Required base terrain; schema 1.1.0 |
| `buildings` | Citywide building footprints | Required base geometry |
| `roads` | Citywide road features | Required base geometry; not assumed to be a fully routable graph |
| `green_space` | Green-space features | Required base geometry |
| `water` | Water features | Required base geometry |
| `bridges` | Bridge inventory | Optional road-linked metadata, not independent verified bridge geometry |
| `business_semantics` | Places and business categories | Optional semantic overlay; no address/contact fields |
| `residential_estimates` | Estimated residential building context | Optional, approximate and non-authoritative |
| `downtown_detail` | Higher-detail downtown buildings, roads, connectors and semantic graph | Optional regional detail override; uses unified identities and citywide terrain |
| `persistent_identities` | Citywide identity registry | Required identity authority; schema 1.3.0 |

The downtown detail component is a regional overlay with higher priority than citywide building/road geometry within its derived feature coverage. Its source manifest remains an audit artifact. The component manifest explicitly ignores the embedded preview identity registry and preview terrain; it resolves feature IDs through `persistent_identities` and uses the citywide `terrain` component.

Each citywide component retains its own tile index, tile scheme, schema, and coverage metadata. There is no single generic global tile manifest in the current candidate. The package envelope does not flatten or rewrite those component-specific contracts.

The `build_id` is the SHA-256 of the complete package manifest serialized with RFC 8785 JSON Canonicalization Scheme (JCS), with only the `build_id` field omitted. This makes the content identity independently reproducible in Python and Unity/C# without relying on language-specific JSON formatting. It changes when any component descriptor, runtime asset checksum, coordinate contract, provenance record, compatibility rule, or audit binding changes; it is not merely a source-workflow label.

### 4.3 Runtime assets, audit artifacts, and exclusions

- `assets` is the exact union of runtime component asset paths, with relative POSIX path, byte count, and SHA-256 for every asset.
- `audit_artifacts` records the legacy `world-release.json`, identity build report, downtown preview source manifest, and superseded preview identity/terrain files. These are not runtime component assets.
- `excluded_runtime_artifacts` explicitly excludes the address-search directory and the superseded preview identity/terrain payloads.
- The legacy release manifest is retained for audit and migration traceability; Unity reads `world-package.json` as the canonical root and must not infer runtime components from the legacy manifest.
- Gameplay overlays are deliberately separate and are not included in this base geography package.
- No executable code, scripts, assemblies, shaders, or runtime network dependency is permitted in package content.

The envelope declares `address_lookup=false`, `gameplay_overlay_included=false`, `executable_content_included=false`, and `multiplayer_included=false`. The retained pre-PR #314 candidate still has `coordinate_frame.origin_status=provisional_game_coordinate_datum`; the new citywide terrain schema 1.1.0 contract adopts the site-level game datum and explicit sample registration. The old candidate must be rebuilt from a fresh successful source run before the new package can be evaluated. The package remains non-deployable until that rebuild and the remaining Phase 1 gates are closed. No address search UI or address lookup system is part of the game.

### 4.4 Compatibility and readiness

- World package schema and persistent identity schema are explicit. The terrain component accepts the existing provisional 1.0.0 contract or the explicit adopted 1.1.0 contract, and the envelope records which one is present.
- Saves must record the exact `release_id` and `build_id`; loading against a different package requires a reviewed, tested identity/content migration.
- Unknown required component schemas are hard errors. A future unknown component is skippable only when it declares `kind=optional_extension`, `required=false`, and `skip_if_unsupported=true`; otherwise it is rejected.
- The current importer status is `not_implemented`. This manifest is a tested data contract, not a claim that a Unity importer already exists.
- The package remains `candidate_incomplete` and `deployable=false` until the outstanding source reconciliation, vertical-datum, visual fixture, and performance gates are closed.

### 4.5 Current executable safety limits

The current validators enforce:

- World package: maximum 10,000 runtime assets, 512 MiB per asset, 2 GiB total runtime assets, 16 MiB package manifest, and 512 MiB identity registry.
- Citywide terrain: maximum 2,048 × 2,048 Float32 samples, 32 MiB compressed payload, 1 MiB header, bounded decompression, integrity checks, and symlink rejection. The canonical package builder and validator invoke this terrain validator directly, so they verify the actual compressed/uncompressed payload and sample statistics rather than trusting header declarations alone.
- Browser preview assets: bounded per-asset and aggregate compressed/decompressed reads, safe flat paths, symlink rejection, and terrain dimension limits.
- Citywide identity build: bounded compressed/decompressed inputs, tile/record/manifest/feature counts, safe paths, and deterministic output.
- All runtime asset references, component dependencies, dependency cycles, checksums, schema versions, identity bindings, coordinate provenance, and address-search exclusions are validated.
- JSON inputs reject duplicate object keys, non-finite numeric constants, and nesting deeper than 64 levels. Package validation rejects symlinks anywhere in the package tree, not only at the final referenced file.

The finalizer also reopens the generated ZIP and verifies exact path inventory before decompressing members, canonical Windows-safe paths, no duplicate/case-colliding entries, no symlinks or encrypted members, approved compression methods, per-entry and aggregate uncompressed limits, compression-ratio bounds, byte counts, CRC/decompression integrity, and SHA-256 equality against the package directory. The Unity importer must independently repeat the same checks at the untrusted package boundary; build-time verification is not a substitute for runtime validation.

Geometry vertex/face complexity, Unity mesh allocation budgets, and runtime GPU/CPU budgets remain separate acceptance gates. These must be measured and enforced by the importer/runtime; the package envelope alone cannot prove them.

## 5. Unity runtime consumption boundary

Unity should consume validated DTOs through a package-reader interface, not read JSON or understand Python build internals from gameplay scripts.

Logical interfaces (names illustrative; exact C# API follows implementation review):

- IWorldPackageReader: opens a package, validates envelope/schema/checksums and returns a validated package descriptor.
- IWorldTileCatalog: resolves world-space bounds/points to tile keys and returns tile/dependency metadata.
- IWorldTileSource: asynchronously reads a tile payload and requested LOD resource with cancellation.
- IWorldFeatureIdentityResolver: resolves package-local feature IDs to persistent WorldFeatureIds and source aliases.
- IWorldSpatialQuery: provides read-only feature/terrain/spatial queries in named world coordinate types.
- IWorldPresentationFactory: converts validated tile geometry/metadata into render/collision resources; it is a Unity adapter, not a domain dependency.
- IWorldOverlayRepository: loads authored gameplay overlays separately from canonical geography.

Contracts must return explicit result/error types. Distinguish missing tile, outside coverage, corrupt payload, unsupported schema, checksum mismatch, missing identity binding, canceled request, resource budget rejection, and transient IO failure. Do not collapse them into null or silently create placeholder geography.

### 5.1 Asynchronous lifecycle

- Tile request identity is package release + tile key + requested representation/LOD.
- Every request has cancellation and an explicit owner (streaming coordinator/request scope).
- A canceled/stale completion must not publish resources into a newer world session.
- Tile load/unload is an explicit state machine: Unloaded → Queued → Reading → Validating → Decoding → Building → Resident → Evicting → Unloaded, with a Failed state carrying diagnostic context and controlled retry.
- Bound concurrent IO, decompression, decode, mesh build and main-thread upload independently.
- Deduplicate in-flight requests for the same tile/representation.
- Keep cache accounting for compressed bytes, decoded geometry, CPU mesh data, GPU resources and collider data separately.
- Eviction releases Unity meshes/material instances/colliders and underlying references deterministically. Shared materials and common assets have reference-counted or centrally owned lifetime.
- Do not let a MonoBehaviour own the entire world cache. A session-scoped streaming service owns tile lifetimes; scene objects are views.
- Tile unload may evict presentation resources but cannot erase persistent gameplay entities, save records, NPC state, loot, or player construction.

### 5.2 LOD and collision

- Preserve all declared source LOD levels and their checksums. Do not infer distance cutoffs from simplification tolerance.
- Unity presentation selects LOD using camera distance, projected size, importance and measured platform budget; those thresholds are runtime presentation policy and can change without rebaking source identity.
- Stable feature identity is invariant across LOD transitions.
- Visual geometry and collision geometry are separate products. Generate simplified colliders only for gameplay-relevant surfaces; do not put every building render triangle into physics.
- Building interiors, entrances, doors, loot and interaction anchors are gameplay overlays and are not created by visual LOD.
- Test seams and topology at every supported LOD; adjacent tile fragments for one feature must not independently simplify and open cracks.

## 6. Gameplay overlay contract

Canonical geography is immutable for a world release. Gameplay overlays are separate, versioned, and keyed by persistent world identity.

Adopt `STLGameplayWorldOverlay` schema 1.0.0 as a separate authored-content package. It is bound to one exact `release_id` and `registry_id`; it must never silently float across a changed geography release. Its stable authored records describe:
- building gameplay profile (enterability policy only; appearance data belongs to a separate appearance catalog);
- entrance (stable EntranceId, parent BuildingId, exterior anchor, orientation, accessibility and validation status);
- interior instance/template (InteriorId, parent BuildingId, generation seed, generator/content version, layout graph reference);
- resource node and searchable container (GameplayEntityId, parent world feature/building/interior/location, resource definition, respawn/persistence policy);
- authored NPC home/work location links;
- construction/ownership/damage records and player-created structures;
- authored gameplay tags/encounter/quest hooks where required.

The overlay manifest has its own schema version, `overlay_id`, content-derived `build_id`, exact target `release_id`, and exact `registry_id`. Schema 1.0.0 stores the small authored records inline; if later versions externalize large content assets, each asset must be referenced with byte count and SHA-256 checksum. Every record has a typed stable `record_id`, record schema version, lifecycle status, authoring/evidence status, and explicit provenance. World-feature references must resolve to the bound identity registry and satisfy entity-type constraints. Parent/child references must resolve within the same overlay; cycles are rejected except where a future record type explicitly defines a graph. Unknown or inferred entrances/interiors must not be labelled source-verified. Procedural interiors retain generator ID/version and seed so regeneration is deterministic.

Separate three kinds of data:
- **Authored definitions:** building gameplay enterability profiles, entrance placement, interior templates, resource definitions/placement, encounter anchors, and authored location records. Building visual appearance profiles are a separate content domain described in [Unity Building Appearance Contract](UNITY_BUILDING_APPEARANCE_CONTRACT.md).
- **Runtime state:** current door/container/resource state, damage, ownership changes, NPC occupancy, and generated interior instances. These are owned by their gameplay modules and are not written back into the immutable overlay.
- **Save state:** only mutable deltas and stable record/world IDs, module schema versions, deterministic generation inputs, and migration metadata. Never persist tile IDs, mesh indices, scene paths, or GameObject instance IDs as identity.

Overlay records are not embedded into source building geometry or tile payloads. Runtime queries join them through persistent IDs. An overlay built for another release/registry is rejected unless an explicit, tested migration maps all referenced identities. Do not make NPC schedules, quest progress, inventory, or player-created construction part of the static geographic overlay merely because they have a world location; their owning gameplay modules persist their own state.

### 6.1 Version 1.0.0 contract implemented in the reference validator

The reference contract is implemented in `scripts/world/gameplay_overlay.py` and covered by `tests/world/test_gameplay_overlay.py`. It currently defines typed records for building gameplay profiles, entrances, interior templates, resource nodes, searchable containers, encounter anchors, and authored locations. Visual archetypes, roof/facade families, and material palettes are deliberately excluded and are governed by the separate [Unity Building Appearance Contract](UNITY_BUILDING_APPEARANCE_CONTRACT.md). It deliberately does not define runtime NPC schedules, quests, inventory, or player-created construction.

- Each independently versioned overlay has a stable lowercase `overlay_key` (for example, `buildings`, `interiors`, or `resource-placement`). Overlay and record UUIDv5 identities are namespaced by this key and the exact release, so independent content domains do not collide or require a monolithic overlay.
- `build_id` is SHA-256 over RFC 8785 canonical JSON. Record IDs are UUIDv5-derived from a stable authoring key, record type, and overlay key; authoring keys are not runtime mutable state.
- Each record binds to an existing persistent world identity, with entity-type compatibility enforced.
- Optional parent links are typed, same-world-identity links and are validated for missing references and cycles.
- Anchors use the package's explicit `[east, north, up]` metre frame; angles are degrees. Booleans, non-finite numbers, and malformed coordinate tuples are rejected.
- Source-verified claims require provenance. Provenance records are validated, deduplicated, and canonically sorted. Authored, inferred, and unknown records remain explicitly distinguished.
- Record arrays are canonically sorted before content hashing; validators reject noncanonical ordering.
- Payload fields are type-specific and reject unknown keys; the overlay is data-only and cannot carry executable content.

This is a deliberately small first schema, not a full content-authoring system. Add new record types through versioned schema evolution and migration tests rather than expanding a catch-all untyped payload.

The renderer-independent building appearance and evidence policy is specified in [Unity Building Appearance Contract](UNITY_BUILDING_APPEARANCE_CONTRACT.md), with a Python reference catalog builder/validator in `scripts/world/building_appearance_catalog.py`. It separates source footprint/height facts, semantic use context, authored appearance profiles, and Unity presentation output. The current browser archetypes remain a visual reference prototype, not the Unity asset/LOD/collision architecture.

## 7. Terrain and vertical data

Terrain must be represented as a distinct geospatial resource family because the current normalized feature schema is vector geometry while the citywide terrain is a Float32 raster with a header and separate manifest.

The current candidate citywide terrain grid is schema 1.0.0 and has width/height 768 × 1,536, east spacing 20.55188671875006 m and north spacing 19.586533203125025 m, local preview origin (−13,197.994731781073 m, +18,114.718331416138 m), absolute EPSG:6344 first-sample origin (731,870.3049433593 m, 4,296,985.276733398 m), and 136.37397346304624 m anchor elevation normalization. The source compiler's row/column and pixel-centre semantics are now established and emitted explicitly by terrain header schema 0.2.0 (and inherited by future citywide builds). The existing candidate artifact was generated before that metadata change (citywide terrain schema 1.0.0), so it must be rebuilt as schema 1.1.0 and revalidated before Unity import. The Unity profile must preserve and independently validate:
- raster dimensions, sample spacing, sample origin/registration, row/column orientation and sample encoding;
- horizontal EPSG:6344 and vertical EPSG:5703/NAVD88 declaration;
- NoData mask/value and interpolation policy;
- exact local-origin offset and coordinate frame;
- source release, acquisition/processing provenance, checksums and byte counts;
- edge sample continuity and alignment with vector tiles.

Do not guess terrain sample spacing or raster registration from image dimensions. Citywide terrain schema 1.1.0 and its validator now enforce pixel-centre registration at sample [row 0, column 0], north-to-south row progression, west-to-east columns, C-order row-major samples, positive eastward sample step, negative northing row step, and matching spacing magnitudes. The package validator independently repeats those header-contract checks. Schema 1.0.0 is accepted only as explicitly provisional legacy input and cannot be promoted to an adopted datum. The retained candidate still predates schema 1.1.0 and must be rebuilt. The renderer may derive Unity Terrain or chunked meshes, but canonical samples remain engine-neutral.

## 8. Import validation and reconciliation report

Every import produces a machine-readable report, independent of Unity scene success. The report must include:

**Package:** release/build IDs, manifest digest, schema versions, source lineage, input checksums, importer version, Unity/editor version and settings.

**Coverage:** geographic boundary and context policy, coordinate frame/origin, projected bounds, terrain bounds, tile count and missing/extra tile cells.

**Features:** per-layer/per-kind source counts, imported counts, unique package feature IDs, unique persistent IDs, unresolved/duplicate bindings, provenance/uncertainty totals, rejected/quarantined records and explicit reasons.

**Geometry:** point/line/polygon/multipolygon counts, ring/hole counts, source vertex totals, fragment totals, fragment-to-owner relationships, bounds, empty/invalid geometry, seam/partition test results and LOD-resource presence/validation.

**Unity output:** generated mesh/asset count, vertices/indices, material count, collider count, estimated/actual CPU/GPU memory, import/decode time, main-thread upload time, and rejected resource count.

**Determinism:** source package digest, output content hashes, repeat-import comparison, and stable mapping from feature ID to presentation asset key.

Any count mismatch, missing persistent identity for gameplay-eligible feature types, unaccounted feature loss, coordinate-frame mismatch, missing dependency or checksum failure blocks production import. A preview-only import may report unresolved fields but must carry an explicit non-production status and cannot be used to validate persistent saves.

## 9. Fixture and test strategy

The first Unity proof should use the previously selected contiguous 5×5 downtown fixture with a one-tile dependency halo. Fixture selection must be recorded in a manifest by exact tile keys and package release ID, not inferred from a screenshot or a provisional coordinate guess.

Required fixture coverage:
- dense building footprints and mixed height confidence;
- roads, intersections/connectors and cross-tile line fragments;
- park/green-space and water boundaries;
- terrain and NoData handling;
- negative local coordinates and exact tile-boundary cases;
- multipolygons, polygon holes and unusual but valid geometry;
- missing/unknown optional metadata and explicit unsupported cases;
- identity alias continuity and missing/ambiguous identity failure;
- every available LOD and missing/corrupt LOD resource cases.

Test layers:
1. Pure .NET schema/DTO tests (no Unity).
2. Python package validators remain authoritative for source package construction.
3. Unity EditMode tests for package parsing, checksum/path validation, coordinate transforms and geometry decoding.
4. Unity integration tests for feature/identity joins, tile dependencies, deterministic import and reimport.
5. Unity PlayMode tests for streaming, cancellation, eviction, seam traversal, collider behavior and memory stability.
6. Visual QA at fixed reference cameras against existing Three.js/source views.

## 10. Compatibility and migration policy

- Existing Python schema versions remain immutable. A breaking field/meaning change increments the relevant major schema version; compatible optional additions use the repository's documented versioning policy.
- Unity importer supports a declared set of exact schema versions. Do not silently coerce unsupported versions.
- A new release envelope may reference multiple nested schema versions, but every version is explicit.
- Conversions are deterministic, versioned tools with source and output hashes, never ad hoc editor-only mutations.
- Identity registry upgrades preserve existing UUIDv5 IDs and explicit alias/successor history.
- World package release ID/hash is stored in every save. When the game updates its world package, migration policy must handle moved/retired/merged/split features and missing content explicitly.
- A save cannot silently bind to a new world release by matching geometry proximity or tile coordinate.

## 11. Phase 1 open evidence and implementation tasks

These are deliberately open until the actual source artifacts and schema code prove them:

1. Rebuild the terrain candidate with explicit schema 0.2.0 sample-centre, north-to-south row, west-to-east column, signed-step and C-order declarations; validate it with the updated compiler tests and map-asset validator.
2. Inspect current candidate layer manifests and payload examples for exact property schemas, feature IDs, fragment representation, layer-specific index rules and coordinate frame metadata.
3. Inspect current citywide identity/semantic sidecar production paths; design and run citywide identity generation/reconciliation from the exact source provenance.
4. Inspect the current world dataset schema's full attribute model and determine how business/place semantics, landuse context, bridge candidates and estimated residential structures map without conflating authority.
5. Define the release-level STLWorldPackageManifest and its validator after the component descriptors are grounded in actual artifacts.
6. Define the gameplay overlay schema separately; do not force entrances/interiors/loot into the geographic schema.
7. Determine whether the generic owner-tile baker can be fed the full intended citywide normalized dataset in the adopted HAER game-datum frame, or whether a deterministic adapter is required. Do not assume either outcome.
8. Build a small independent package fixture and validator report before Unity project bootstrap.
9. Generate a citywide persistent identity registry schema 1.3.0 and reconcile eligible building/road/place/landmark/location features, with explicit handling for non-gameplay terrain/connector types and preserving the downtown 1.2.0 identity history.
10. Keep address search/index out of the Unity game package unless a later gameplay feature demonstrates a real need.

## 12. Phase 1 exit criteria

Phase 1 is complete only when:
- the governing game architecture and this package profile are reviewed and accepted;
- the exact source package families and terrain/vector contracts are documented from real files;
- release-envelope and gameplay-overlay schemas are versioned with validators and fixtures;
- the production coordinate-frame policy is evidence-backed or explicitly blocked without guessing;
- the citywide persistent identity registry is generated, validated and reconciled against source feature catalogs;
- feature/fragment/LOD/provenance/coverage checks pass for the selected fixture;
- an independent report can validate package integrity and reconciliation without Three.js or Unity;
- no importer implementation relies on unverified assumptions or silently discards unsupported content.

Phase 1 does not require all gameplay systems to be implemented. It requires their data, identity, persistence and module boundaries to be safe before the map becomes a production dependency.
