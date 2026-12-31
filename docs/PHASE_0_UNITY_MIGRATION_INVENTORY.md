# Phase 0 — Unity Migration Inventory and Baseline

**Audit date:** 2026-12-31  
**Audited branch:** `main`  
**Repository source-audit commit:** `bfd158b71d4b2198cba14f778d64d6220ea6504d`  
**Follow-up artifact-audit commit:** `e149caae12ca41e06683952a1fc6af3de6e7b543`  
**Initial documentation branch:** `docs/phase-0-unity-migration-inventory` (PR #307, merged)  
**Follow-up audit branch:** `docs/phase-0-candidate-artifact-audit` (PR #308)  
**Authoritative plan:** [Unity migration roadmap](UNITY_MIGRATION_ROADMAP.md)  
**Status:** Repository and principal pipeline contracts inspected; candidate baseline identified; Unity import not yet demonstrated.

## 1. Executive summary

The repository already contains a substantial engine-independent geographic preparation system. The strongest reusable investment is the Python pipeline: source normalization and coordinate operations, feature validation, persistent identity generation, semantic relationships, deterministic spatial tiling, fragment/LOD generation, package validation, and candidate release assembly. The Three.js application is useful as a visual reference and geographic QA surface, but it is not the production runtime selected by the migration roadmap.

**The migration should preserve the Python pipeline and its data contracts.** Unity should consume a versioned package through a dedicated importer and one coordinate adapter. No evidence reviewed in this audit justifies replacing the source preparation pipeline or changing the canonical coordinate convention.

The best currently identifiable baseline is static-world candidate run **53013555800**, release ID `stl-world-2026-12-31-snapshot-a`. The recorded candidate manifest SHA-256 is `524dd4613b66cf9aeda7bab77f5e820036843d6fce12fdc7e89b5187980ad743`. Its deterministic archive is **89,766,152 bytes**, SHA-256 `c640e0cd5a6719bf18e85b1c772eeb9c95ab7be5c2bb7ccaa5cda1e81a198472`; it inventories **5,557 assets** and **101,650,418 uncompressed bytes**. The enclosing Actions artifact ZIP has a different digest: `999e81153ec40f1d81c7c38ac5265f2d933d05ff2fd88e5ece96414cd152cbd5`. The outer GitHub Actions artifact was downloaded and inspected. Its size is **179,048,447 bytes** and its SHA-256 is `999e81153ec40f1d81c7c38ac5265f2d933d05ff2fd88e5ece96414cd152cbd5`. It contains the 89,766,152-byte inner release archive. The inner archive's SHA-256 matches the recorded `c640e0cd5a6719bf18e85b1c772eeb9c95ab7be5c2bb7ccaa5cda1e81a198472`; the release manifest SHA-256 matches `524dd4613b66cf9aeda7bab77f5e820036843d6fce12fdc7e89b5187980ad743`. All **5,557 manifest assets** were independently checked: every path exists, every byte count matches, and every SHA-256 matches. The checksum list also matches all assets and the release manifest. No asset was missing or mismatched.

The release manifest records the exact source artifacts: citywide geometry workflow run `52967941266`, source head `616a7662344f000aa693e9996b0558f44542d429`; business-semantics workflow run `52992509787`, source head `7f649b4e53065d946eeae7d259484e10e585fb80`. It records application commit `46cac91fac623ef876addc4790b9a07b273d926d`, packager SHA-256 `a792b4035d3e5fb2835e0a9ab0aa7d74c2eda82bed2e6b8541a1a40b3c72d4a7`, and Python `3.12.16`.

This candidate is **not an approved production release and has not been imported into Unity**. Its manifest deliberately says `deployable: false`. Its internal asset integrity is independently verified, but the archive has not yet been independently rebuilt from the two exact source artifacts and compared byte-for-byte; its frame label and terrain header predate the adopted game datum and explicit raster-registration contract. It remains a candidate rather than a permanent immutable release.

### Readiness snapshot

| Area | Finding |
|---|---|
| Engine-neutral world schema | Implemented and validated by Python code/tests |
| Coordinate convention | EPSG:6344 metre axes documented; HAER site-level game datum adopted; candidate metadata requires regeneration |
| Persistent identity | Downtown preview has an 8,605-entry registry/resolver; a reproducible 277,365-entry citywide registry now exists as a separate build product but is not embedded in the candidate release; gameplay save integration does not exist |
| Tile ownership and geometry fragments | Generic deterministic baker/validators exist; candidate per-layer indexes and provisional frame are verified, but they are a separate package family and Unity reconciliation is not demonstrated |
| LOD | Generic normalized bake supports four declared levels and independent resources; current citywide candidate layer packages do not declare LOD resources |
| Runtime streaming | Existing Three.js citywide streaming/cache/scheduler work exists; Unity equivalent is not implemented |
| Candidate world package | All 5,557 asset hashes/byte counts verified; independent rebuild not repeated; temporary and not deployable |
| Unity importer/runtime | Not demonstrated |
| Unity vertical slice | Not demonstrated |
| Full-city package parity in Unity | Not demonstrated |

## 2. Repository and architecture baseline

The repository is `aigamedev1984/STL`, default branch `main`, public visibility, with the audit commit shown above. The repository grants the connected GitHub integration read/write/admin permissions. PR #306 is merged and establishes the Unity migration direction and staged acceptance gates.

Current responsibilities are separated as follows:

1. **Source and research workflows** acquire licensed public snapshots and retain source lineage. They are build-time operations, not normal game runtime dependencies.
2. **Python preparation pipeline** normalizes, projects, validates, classifies, assigns persistent IDs, bakes tiles/LODs, and packages derived geographic assets.
3. **Engine-neutral data contracts** define normalized features, tile manifests/payloads, bake manifests, persistent identity registries, semantic graphs, and static release manifests.
4. **Three.js reference application** loads local prepared assets, displays terrain/buildings/roads and selected semantic overlays, and provides geographic QA/telemetry.
5. **GitHub Actions** runs source acquisition, validation, candidate packaging, browser build/tests, and Pages deployment.
6. **Unity production application** is the approved target but is not yet evidenced as an implemented importer or playable runtime in the inspected files.

The existing citywide Three.js implementation and static-world release work are distinct from the engine-neutral contracts. Do not treat a successful browser render as proof that Unity can parse or reproduce the same package.

## 3. Geographic source inventory

The current candidate release manifest and its per-layer manifests identify the following inputs and derived layers. Counts below are **verified manifest values from the downloaded candidate archive**; they are not a fresh reprocessing or recount of the original source datasets.

| Source or layer | Recorded current state | Provenance, licensing, and limitations |
|---|---|---|
| Microsoft Global ML building footprints | **152,283 footprints** across **1,025 occupied 500 m tiles** | Source release 2026-11-12; CDLA-Permissive-2.0. 151,470 heights are imagery-ML estimates and 813 are unknown. The heights are not surveyed. 133,172 footprints are in residential-landuse context, which is not proof of residential occupancy. |
| Overture buildings/places | Pinned Overture release 2026-12-16.0 used by the downtown preview and semantic processing | ODbL-1.0 for the Overture-derived layers documented in the package. Overture Places and building indices are snapshot-bound; semantic coverage is partial. |
| OpenStreetMap roads and other mapped features | **69,320 road ways**, **1,027 road tiles**, **86,877 road fragments**, and **86,087 junction records** | ODbL-1.0. Road tile summaries include 59,009 ways inside the City boundary, 435 crossing it, and 9,876 context ways. Preserve attribution/source IDs. Road/connector data is not a complete pedestrian or vehicle routing graph. |
| Green-space tiles | **17,722 source features**, 917 occupied 500 m tiles, 21,527 tile fragments | OSM/ODbL-1.0. Categories include agriculture, cemetery, garden, grassland, nature reserve, park, recreation, scrub, wetland, and woodland. |
| Water tiles | **1,090 source features**, 532 occupied 500 m tiles, 1,741 tile fragments | OSM/ODbL-1.0. Includes mapped rivers, streams, lakes, ponds, basins, canals, drainage, and other water features. |
| Citywide terrain | **768 × 1,536 Float32 samples**; 4,718,592 raw bytes, 4,068,558 gzip bytes, and 2 NoData cells | USGS 3DEP; EPSG:6344 horizontal and EPSG:5703/NAVD88 vertical. The 1,500 m context buffer has projected bounds 731,860.029–747,643.878 m east and 4,266,910.155–4,296,995.070 m north. The provisional simulation anchor remains unresolved. |
| Downtown terrain reference | 2017 USGS/MSDIS bare-earth DEM, 1 m source resampled to approximately 4 m; 512 × 544 samples in the committed downtown preview | EPSG:6344 horizontal and EPSG:5703 vertical. It is a historical bare-earth surface, not current surface/building-height data. |
| Residential estimates | **3,508 estimates** across 152 1,000 m tiles | Non-authoritative gameplay/rendering priors: 974 ORNL Manual 2024 and 2,534 legacy NGA Unverified 2012 records (ODbL-1.0). Do not promote to verified buildings or measured heights. |
| Business semantics | **113,594 city building records**, **27,405 place records**, 693 tiles | Partial Overture/OSM-only layer: 5,571 buildings have categorized places and 3,700 are classifiable from explicit OSM tags. No Assessor-use or zoning records are included; redistribution review remains open. |
| Bridge inventory | **1,244 candidate records**: 963 explicit OSM bridge ways and 281 inferred water-crossing candidates; 781 renderable ways | ODbL-1.0. Inferred records represent road centerline portions crossing mapped water, not verified bridge structures. 463 duplicate/non-operational ways are suppressed. |
| Static address index | **14,630 records**: 14,101 unique base keys and 103 unit keys | Hashed address keys and OSM feature IDs/geometry roles/coordinates only; raw address strings are not published. Address navigation is not a gameplay requirement and must not drive Unity migration architecture. |
| Gateway Arch landmark | Downtown reference includes a parametric design-reference mesh | A recognizable visual QA aid, not a surveyed as-built model or an origin control. |

### Source scope

The production geography target remains the **City of St. Louis**. The terrain AOI manifest records a projected city area of **171.487643 km²** with a **1,500 m context margin**; its rectangular context bounds are 731,860.029–747,643.878 m east and 4,266,910.155–4,296,995.070 m north in EPSG:6344. The OSM road manifest separately classifies 59,009 ways inside the City boundary, 435 crossing the boundary, and 9,876 context ways. Context features are not permission to expand the playable geography to the metropolitan area.

The candidate's layer indices use 500 m cells in a **temporary local preview frame** centred on the HAER Gateway Arch site-level locator `[745068.2996751404, 4278870.558401982]` EPSG:6344. This locator is now adopted as the stable gameplay coordinate datum; it is not survey control or a claim about the exact surveyed Arch midpoint. The candidate frame identifier still says temporary and must be regenerated/relabelled under the final package contract. The building tile index covers local bounds from −13,500 to +2,500 m east and −12,000 to +18,500 m north; the road index covers −15,000 to +2,000 m east and −12,000 to +21,000 m north. These are layer/tile coverage extents, not a replacement for the exact City polygon boundary.

### Deliberately withheld or unresolved layers

- Assessor-derived parcel-use, parcel geometry, and zoning enrichment: withheld pending a documented redistribution basis.
- Terrain-conformed road-surface replacement: withheld pending its coverage, vertical, bridge/tunnel, seam, performance, and runtime quality gates. Existing OSM road tiles remain in the candidate.
- Gameplay coordinate datum: adopted as the HAER Gateway Arch site-level locator. The point is a stable simulation origin, not survey control; the coordinate operation accuracy and vertical reference must remain explicit.
- Residential estimates and imagery-derived building heights: retain their estimate/uncertainty status.
- A complete routable street/pedestrian graph: not present; directionality, legal access, turn restrictions, pedestrian connectivity, and grade-separated crossings remain unvalidated.

## 4. Data formats, schemas, and package contracts

### 4.1 Engine-neutral normalized world dataset

- Root type: `STLWorldDataset`.
- Schema: `1.0.0`.
- Geometry is represented in local 3D coordinates, with the coordinate reference explicitly recording EPSG:6344, metres, and axis order `[east, north, up]`.
- Supported feature kinds in the validator: building, road, terrain, water, vegetation, and landmark.
- Geometry types include point, multipoint, line, multiline, polygon, and multipolygon.
- Feature provenance is mandatory. Height method, confidence, and review state are enumerated; unknown and estimated states are first-class values.
- The dataset contract permits an unresolved local origin for source/normalized data, but production tile baking requires a resolved origin record identifying the HAER site-level locator, ‘site_level_locator’ precision class, ‘survey_control=false’, EPSG:6344 projected coordinates, EPSG:5703 vertical reference, source evidence, exact coordinate-operation description, transform-grid manifest SHA-256, pyproj version, and known transform accuracy no worse than 5 m.

### 4.2 Deterministic tile bake

The inspected baker is `scripts/world/bake_world_tiles.py` (pipeline version `stl-json-owner-baker-0.3.0`).

- Tile manifest type/schema: `STLTileManifest` / `1.0.0`.
- World schema: `1.0.0`.
- Grid ID: `epsg6344-global-v1`.
- Grid origin: project `[0, 0]`; boundaries are minimum-inclusive and maximum-exclusive.
- Tile size is an explicit positive metre-valued bake parameter. The current citywide runtime package is documented as 500 m tiles; the generic baker does not hard-code that size.
- Each source feature has a deterministic owner tile and a stable feature-catalog entry. Cross-tile geometry is represented by tile fragments while ownership remains singular.
- Whole-feature LOD geometry is generated before clipping into tiles, preventing adjacent fragments from independently simplifying their shared seam.
- Base tile payload type/schema: `STLTilePayload` / `1.2.0`.
- LOD resources use `STLTileLODResource` / `1.0.0`, independently checksummed and referenced by the tile payload.
- A separate tile spatial index is emitted with schema `1.0.0`.
- Tile manifests include source feature counts and an order-independent SHA-256 over the feature ID set; payload paths and payload hashes are validated.

Default LOD tolerances are:
- `lod0`: 0.0 m
- `lod1`: 0.1 m
- `lod2`: 0.25 m
- `lod3`: 0.5 m

The LOD generator requires valid 3D geometry, preserves geometry type and Z values, and enforces a 2D Hausdorff error bound. These are geometric simplification tolerances, not claims of source positional accuracy.

**Package-family distinction:** the current candidate's 500 m building, road, green-space, and water layers use separate layer-specific indexes/manifests (each schema 1.0.0). They are not the generic `STLTileManifest` / `STLTilePayload` output described above. The candidate's citywide layer manifests contain no LOD fields or separate LOD-resource references. Do not claim that the candidate already ships the generic baker's four LOD resources; this is a real package-contract gap for the Unity migration.

### 4.3 Bake reproducibility manifest

- Type/schema: `STLBakeManifest` / `1.0.0`.
- Records pipeline version, world schema version, canonical input dataset hash, resolved origin, source snapshot hashes, coordinate operation details, tile-manifest and spatial-index references, and output file hashes/byte counts.
- The validator can verify output files against recorded hashes.
- The bake-manifest validator requires a resolved, evidence-backed gameplay datum and matching vertical reference. It does not require a surveyed Arch midpoint or survey-control monument.

### 4.4 Identity and semantic sidecars

- Persistent identity registry: `STLWorldIdentityRegistry` / schema `1.2.0`.
- Semantic graph: `STLWorldSemanticGraph` / schema `1.1.0`.
- Downtown preview manifest: `STLMapAssetManifest` / schema `1.0.0`.
- The downtown package uses JSON for semantic/feature records, gzip-compressed JSON for identity/semantic/connector sidecars, and a gzip-compressed little-endian Float32 terrain grid with a separate header.
- The citywide candidate is a versioned static release with a release-level manifest, asset inventory, byte counts, and SHA-256 checksums. Its component layer manifests are currently schema `1.0.0`.

### 4.5 Geometry format decision

The committed runtime geometry benchmark compares the 3,423-feature downtown sample (437 buildings and 2,986 roads). JSON building+road data is 6,266,795 raw bytes / 1,047,722 gzip bytes. A single GLB plus the complete semantic sidecar is 6,662,931 raw / 1,529,511 gzip; a 76-tile GLB package plus sidecar is 6,663,915 raw / 1,671,057 gzip. Meshopt POSITION compression did not reverse the gzip result.

**Current decision: retain JSON and existing semantic sidecars.** Do not migrate to GLB/3D Tiles for Unity merely because Unity can import them. Phase 1 may define a Unity consumption profile or a deterministic Unity-side conversion only after representative measurements prove a benefit and all metadata/identity/provenance survives. The existing benchmark does not measure parse/decode time, GPU upload, memory, draw calls, or frame time, and its tiled GLB test is not proof of cross-tile seam correctness.

## 5. Coordinate-system and vertical-reference findings

### Verified contract

- Horizontal project CRS: EPSG:6344 — NAD83(2011) / UTM Zone 15N.
- Horizontal units: metres.
- Engine-neutral coordinate order: `[east, north, up]`.
- The PyProj transformation code uses `always_xy=True`, a project area of interest, and rejects ballpark transformations.
- Geographic source input is interpreted as longitude, latitude; projected input as easting, northing.
- Local coordinates are calculated by subtracting the documented projected origin from transformed east/north and subtracting the origin elevation from source Z.
- The current transform code performs **no vertical datum transformation**. It requires source and origin vertical CRS identifiers to match exactly.
- Citywide terrain manifests declare EPSG:5703; the project records NAVD88/GEOID12B evidence for the relevant 2017 LiDAR source.

### Adopted gameplay origin and vertical datum

The intended gameplay origin is the **Gateway Arch site-level locator** documented by Library of Congress HAER MO-40 (`38.624523, -90.184914`). It is a stable named game datum, not a surveyed Arch midpoint or survey-control monument. The candidate transformation places it at approximately `[745068.2996751404, 4278870.558401982]` in EPSG:6344 with a reported coordinate-operation accuracy of 2 m; the locator itself remains site-level rather than survey-grade. The terrain anchor elevation is a relative vertical normalization sample in EPSG:5703, not a surveyed Arch elevation. This is proportionate for a playable city map: preserve consistent topology, scale, and visual alignment, and do not spend time acquiring survey control solely to define the game origin. The source pipeline still rejects unresolved coordinates, unknown transforms, and mismatched vertical references.

**Unity requirement:** keep source package coordinates unchanged. Implement one authoritative conversion adapter from package-local `[east, north, up]` metres to Unity coordinates. The adapter must explicitly document and test axis mapping, handedness, vertical direction, origin translation, scale, precision, and tile adjacency. Do not distribute axis swaps or offsets across importer/render/gameplay scripts.

## 6. Persistent feature identity

The identity contract is implemented in `scripts/world/semantic_identity.py` and documented in `docs/PERSISTENT_WORLD_IDENTITY.md`.

- Format: `stl:<entity-type>:<UUIDv5>`.
- UUIDv5 namespace is fixed in the identity builder.
- Stable identity key is entity type plus canonical source tuple (provider, dataset, source ID).
- Geometry, coordinates, tile IDs, LOD, mesh indices, and runtime instance IDs do not participate.
- Known source aliases are retained; source-ID changes preserve identity only through an explicit alias or reviewed migration.
- Ambiguous alias ownership, type changes, and merge/split collisions fail closed.
- Missing features during partial refresh do not automatically retire identities.
- Merge/split lifecycle transitions require explicit successor identity IDs.
- Feature bindings connect current normalized feature IDs to persistent IDs for package-local joins.

The downtown registry currently records 8,605 identities (437 buildings, 2,986 roads, 5,182 connectors). Its separate semantic graph records 10,280 evidence-backed `road_uses_connector` edges. These connector nodes are not automatically physical intersections and do not establish a routable graph. These identity and semantic assets belong to the **downtown preview**, not the complete citywide dataset.

The candidate archive contains the downtown `world-identities`, semantic-graph, and connector sidecars, but it does **not** contain a citywide `STLWorldIdentityRegistry` covering all 152,283 Microsoft building footprints and 69,320 OSM road ways. Citywide building records currently use Microsoft source-feature IDs such as `microsoft:global:2026-11-12:<source-hash>`; these are source identifiers, not `stl:<entity-type>:<UUIDv5>` persistent gameplay identities. Citywide semantic sidecars are snapshot-bound to their source feature/index IDs; they do not replace the persistent identity contract.

The browser runtime has a validated feature-to-identity resolver for the downtown preview and a lazy semantic/topology index. **Gameplay save data does not yet consume persistent IDs**, and the citywide package still needs a persistent identity build/reconciliation step before loot, interiors, NPCs, quests, or saves can safely bind to citywide buildings/roads.

## 7. Provenance, uncertainty, and source rights

The normalized dataset requires provenance records per feature. Source attribution, dataset name, source ID, license, optional property-level JSON Pointer, confidence, and update time can be retained. Height attributes distinguish methods such as LiDAR measured, authoritative source, OSM/Overture tag, imagery ML estimate, floor-count estimate, contextual estimate, and unknown. Confidence and review states are separate.

Preserve these distinctions throughout import:
- source-verified geometry/attributes;
- source-tagged but not independently validated values;
- model-derived or contextual estimates;
- unknown values;
- quarantined/rejected records;
- author-created or procedural game content.

A Unity import report must not collapse these categories into one generic building/height field. Assessor-derived semantic data must not enter a public package until redistribution rights are resolved. The package should carry source attribution/license and lineage to every imported layer/feature where the schema permits it.

## 8. Tile ownership, fragments, LOD, and runtime streaming

The engine-neutral baker assigns one owner tile to each feature using a deterministic representative anchor. The manifest uses a global EPSG:6344 grid and half-open tile bounds. Full feature geometry is clipped into the tiles it intersects, with a single canonical owner and references/metadata that permit the importer to reconstruct identity and coverage. Fragment validation checks ownership metadata, duplicate/missing references, source-derived coverage/partition, LOD resources, and hashes.

The candidate's citywide building, road, green-space, and water packages each use 500 m tiles, but they are **separate per-layer tile indexes in a provisional local preview frame**. The road index identifies grid `epsg6344-preview-anchor-500m-v1`; this is not the engine-neutral baker's `epsg6344-global-v1` grid with project origin `[0,0]`. The normalized baker and candidate runtime package therefore share the EPSG:6344 metre convention but are not interchangeable tile schemas or coordinate frames.

The current 500 m citywide runtime packages and Three.js work also include tile catalog/indexing, residency policy, LOD selection, bounded resource cache, request scheduling, and browser streaming. These systems are documented as existing browser capabilities; they are not automatically suitable Unity code. Unity should reuse their policies and data contracts where appropriate, but implement Unity-native asynchronous IO, cancellation, resource lifetime, mesh creation, and memory budgeting.

Important distinction: the generic normalized baker's LOD is geometry simplification metadata/resources. The current candidate citywide layer manifests do not declare those LOD resources. The browser's runtime LOD selection/cache policies do not prove that a multiresolution tile payload is present. None of this is evidence that a Unity renderer, GPU mesh residency, collider strategy, or distance/importance policy has been validated.

## 9. Build, candidate, and deployment workflows

### Current candidate build

- Candidate workflow: `.github/workflows/build-static-world-candidate.yml`.
- Candidate workflow run: **53013555800**, successful.
- Recorded release ID: `stl-world-2026-12-31-snapshot-a`.
- Candidate run's test job and package job both completed successfully. The package job downloaded exact prior artifacts, revalidated baked packages, compiled Overture/OSM-only semantics, validated residential estimates, compiled the local address index, revalidated downtown preview assets, built the deterministic candidate, and retained the candidate artifact.
- The workflow is designed not to reacquire geographic source data during candidate packaging.
- The release manifest confirms geometry run `52967941266` at head `616a7662344f000aa693e9996b0558f44542d429` and business-semantics run `52992509787` at head `7f649b4e53065d946eeae7d259484e10e585fb80`.
- The manifest records application commit `46cac91fac623ef876addc4790b9a07b273d926d`, packager SHA-256 `a792b4035d3e5fb2835e0a9ab0aa7d74c2eda82bed2e6b8541a1a40b3c72d4a7`, and Python `3.12.16`.
- The candidate's archive and manifest hashes are recorded in the Executive Summary. PR #305 corrected the archive digest, distinguishing the inner release archive from the outer Actions artifact ZIP.

### Current production deployment

The Pages workflow remains a browser-reference deployment, not a Unity build. The static-world release programme records that the Pages workflow still stages citywide layers from expiring workflow artifacts rather than pinning a permanent immutable release asset. The latest candidate is therefore not the current production package. The production static hashed-address index has been merged and deployed, but browser-level address and third-party-network verification remain outstanding.

### Reproducibility assessment

The candidate workflow is reproducible from the pinned source artifacts and the committed residential-estimate input, according to the current status and release-programme records. The package script produces a release manifest and deterministic archive, records source run IDs/SHAs and pipeline metadata, inventories each file with size/hash, and verifies cross-layer snapshot/anchor compatibility.

**Verified in this follow-up audit:** the outer artifact and inner release archive were downloaded; the inner archive and release-manifest digests match; all 5,557 asset sizes and SHA-256 values match the release manifest; and the source workflow run IDs/head SHAs are confirmed from the manifest. **Still not established:** an independent rebuild from those exact source artifacts and a byte-for-byte comparison; permanent immutable publication; or deployability. The candidate remains temporary and non-deployable because release gates remain open.

## 10. Test and validation coverage

Representative test files inspected:

- `tests/world/test_world_dataset.py`
- `tests/world/test_coordinate_transform.py`
- `tests/world/test_tile_manifest.py`
- `tests/world/test_bake_manifest.py`
- `tests/world/test_semantic_identity.py`
- `tests/world/test_semantic_graph.py`
- `tests/world/test_geometry_lod.py`
- `tests/world/test_static_world_release.py`

Relevant validators inspected:

- `validate_world_dataset.py`
- `coordinate_transform.py` (operation selection/reporting and vertical-match enforcement)
- `validate_tile_manifest.py`
- `validate_bake_manifest.py`
- `validate_tile_fragments.py`
- `geometry_clipping.py` and `geometry_lod.py`
- `tile_spatial_index.py`
- `semantic_identity.py` and `semantic_graph.py`
- `validate_map_assets.py`
- `package_static_world_release.py`
- citywide layer-specific validators called by candidate/deployment workflows.

The test fixtures cover schema rejection, provenance, coordinate axis policy, local ENU subtraction, deterministic transforms, unresolved-origin rules, tile indexing/boundaries, feature hashes, ownership, persistent-ID determinism/alias continuity, partial refresh behavior, semantic graph constraints, LOD determinism/error bounds, and static release integrity/withheld-layer gates.

**Execution evidence:** GitHub Actions candidate run 53013555800 completed its `test` job successfully, including `python -m unittest tests.world.test_static_world_release -v`; the `package` job also succeeded. The workflow steps for input validation, layer compilation, package construction, and artifact retention all completed successfully. This is CI evidence for that workflow and those tests, not a claim that every repository test suite was run in this audit. No local test suite was executed through the GitHub connector.

## 11. Current readiness and migration risks

### Ready to preserve

- Engine-neutral schema and data validator.
- Explicit EPSG:6344 / metre / ENU contract and evidence-gated coordinate transform code.
- Persistent identity registry builder/validator and source alias rules.
- Semantic graph schema and evidence-bearing edge validator.
- Deterministic owner-tile baker, tile manifest, fragments, independent LOD resources, and spatial index.
- Existing JSON/gzip package strategy and benchmark evidence.
- Candidate release packager, checksum inventory, and source-workflow lineage.

### Not yet ready / not demonstrated

- The adopted HAER site-level game datum, recorded transform accuracy, and complete vertical-reference reconciliation.
- A permanent immutable candidate release with deployment pinning.
- Direct import of the current package into Unity.
- A Unity coordinate adapter tested against known control points.
- Unity tile streaming, LOD rendering, cache eviction, cancellation/recovery, and cross-tile seam validation.
- Unity collider generation and collision-performance budgets.
- Full citywide imported feature-count/bounds/category reconciliation.
- A complete routable road/pedestrian graph.
- Gameplay persistence consuming stable world identity IDs.
- Verified source redistribution rights for Assessor-derived enrichment.
- A measured Windows minimum/recommended hardware target.

### Principal technical risks

1. **Origin and vertical alignment:** the adopted site-level game datum must not be misrepresented as survey control; the current vertical transform is intentionally absent and requires exact CRS match.
2. **Package contract ambiguity:** multiple packages coexist (downtown preview, citywide tiled layers, candidate static release, and normalized tile-bake schema). Phase 1 must identify one import profile and explicitly map each package family/schema rather than assuming they are interchangeable.
3. **Data completeness and hidden context:** candidate source counts and buffered context can be mistaken for City-only counts. Import reports must reconcile exact spatial coverage and separate context-only features.
4. **Identity drift:** feature IDs and persistent IDs are distinct; source aliases/migrations must survive refreshes. Unity GameObject IDs and mesh indices must never enter saves.
5. **Fragment/LOD correctness:** features span tiles; ownership, fragments, and independent LOD resources must preserve continuous geometry without duplicate/missing features or seams.
6. **Renderer coupling:** the existing browser renderer has its own data assumptions. Unity must consume the neutral contracts, not browser objects or renderer-specific caches.
7. **Provenance collapse:** estimated heights, estimates, source tags, and unknowns can be accidentally promoted during import.
8. **Release reproducibility and legal status:** temporary Actions artifacts expire; the candidate is not deployable; Assessor rights and road-surface quality gates remain open.
9. **Large-world precision and memory:** Unity floats and mesh/collider memory require explicit origin strategy, bounded streaming, and measured target-hardware budgets.
10. **License/cost drift:** all packages, datasets, and editor versions must be checked at use/release time; no paid dependency or asset may be introduced without approval.

## 12. Recommended baseline package for the first Unity proof

Do not start by importing the entire city. Use a small, contiguous, representative downtown fixture cut from one exact candidate release.

**Recommended fixture:** a contiguous **5 × 5 group of adjacent 500 m cells** centred on the Gateway Arch site-level preview anchor (tile indices −2 through +2 on each axis), with a one-tile dependency halo only where fragment/neighbor resolution requires it. A 3 × 3 test around the anchor contains only 68 building tile records; the 5 × 5 selection is a more useful first dense-city sample. Include the matching terrain window, road/building/green-space/water/bridge layers, tile and spatial manifests, semantic sidecars, provenance, and every payload referenced by those manifests. Use the generated citywide persistent identity registry and select its exact feature bindings for this fixture; do not mint fixture-only IDs or reuse the downtown preview's 8,605-entry registry as if it covered citywide features. Include the downtown preview assets as a visual comparison/reference, not as a replacement for the citywide tile payloads. The current citywide candidate manifests do not declare independent LOD resources; treat that as an explicit gap to resolve in the Unity consumption profile rather than inventing or silently assuming LOD assets.

The selected 5 × 5 cells currently contain the following tile-local records in the candidate manifests (these are fixture counts, not citywide totals):
- Buildings: 318 building tile records in 22 of the 25 cells.
- Roads: 5,004 tile-level source-way references and 5,040 road fragments in 20 cells.
- Green space: 1,919 tile-local geometry records in 14 cells.
- Water: 42 tile-local geometry records in 17 cells.

Why this is the smallest useful proof:
- It provides a denser building sample than the 3 × 3 alternative while exercising roads, tile boundaries, terrain, riverfront/water, green-space context, and the Gateway Arch landmark.
- Twenty-five adjacent 500 m cells provide multiple shared boundaries and enough variety to test ownership, fragments, and streaming without loading the entire City; they also provide a representative geometry sample for subsequent LOD implementation.
- The one-tile halo prevents a fixture from silently truncating features or dependencies that cross the selected boundary.
- The exact tile indices, geographic bounds, feature counts, and bytes must be selected from the candidate manifests, not guessed from the provisional origin or a screenshot.

The Unity import proof must produce a machine-readable report reconciling source and imported feature counts by layer/type, persistent IDs, tile ownership, bounds, rejected records, checksums, and the presence or absence of declared LOD resources. It must then visually compare fixed camera positions against the existing Three.js reference. The candidate's frame metadata remains provisional until it is regenerated with the adopted game-datum identifier and explicit terrain sample semantics; the proof can test relative package consistency and visual alignment without claiming survey-level accuracy.

## 13. Phase 1 requirements

Phase 1 should establish and version a Unity consumption profile for the existing packages. At minimum:

1. Identify the authoritative package family for Unity input and document how downtown preview, citywide tile layers, and normalized bake output relate.
2. Pin package/schema versions and explicitly define required versus optional layers.
3. Define geometry handling for points, lines, polygons, holes, multipolygons, Z, NoData, fragments, and cross-tile ownership.
4. Define coordinate/vertical/origin fields and fail-closed behavior for unsupported or unresolved values.
5. Define persistent identity, source alias, provenance, uncertainty, and semantic sidecar mappings; build and validate citywide identities because the current candidate's registry only covers the downtown preview.
6. Specify deterministic tile lookup, neighbor/dependency resolution, LOD resource lookup, and content-hash verification.
7. Define a fixture manifest and exact downtown fixture selection from the candidate's actual manifests.
8. Build an independent package validator/fixture test that does not depend on Three.js, including reconciliation of citywide source feature IDs to the generated persistent identity registry.
9. Define Unity import reports and source/import reconciliation requirements before writing the production importer.
10. Preserve current package data and source pipeline; no broad rewrite or premature binary-format conversion.

## 14. Unity toolchain and no-cost policy assessment

The current official Unity release information identifies **Unity 6.7 LTS (Editor 6000.7)** as the latest LTS family, with two years of regular bug-fix and critical platform updates. Patch `6000.7.1f1` was released 2026-12-17. The official release notes should be checked again immediately before project bootstrap, and the exact Editor patch plus package lock must be committed.

**Recommended starting toolchain for Phase 2 (subject to a clean-project smoke test):**
- Editor: Unity 6.7 LTS, pin exact patch `6000.7.1f1`.
- Render pipeline: Universal Render Pipeline (URP), to retain performance headroom for dense city geometry and broad Windows hardware while still supporting high-quality materials, lighting, and post-processing.
- Input: Unity's supported Input System included with the 6.7 Editor; do not add a third-party input dependency.
- Platform: Windows x64 PC.
- Packages: built-in/official packages only when required; pin versions, avoid cloud services, avoid paid Asset Store assets, and do not add packages merely for convenience.
- Scripting: do not opt into experimental CoreCLR player support for the first vertical slice; use the supported production backend and revisit only after a documented compatibility/performance review.
- Hardware (provisional engineering budgets; not yet benchmarked): **minimum** 6-core desktop CPU, 16 GB RAM, SSD, DirectX 12 GPU in the GTX 1660 6 GB class, targeting 1080p/30 fps on low-to-medium settings; **recommended** 8-core CPU, 32 GB RAM, SSD, RTX 3060 12 GB class or equivalent, targeting 1080p/60 fps on medium-to-high settings. These are planning floors, not performance guarantees. Measure the Phase 4 slice on the minimum profile and revise only from benchmark evidence.

Unity Personal is advertised as free for eligible individuals/small organizations. The current official threshold is total finances no greater than US$200,000 over the most recent 12 months; eligibility is the licensee's responsibility and must be verified before relying on Personal. Do not assume that free eligibility applies without checking the current terms. No paid license, service, hosting, or asset is authorized.

Official references reviewed:
- [Unity 6.7 LTS announcement and support period](https://unity.com/blog/unity-6.7-lts-is-now-available)
- [Unity 6000.7.1f1 release notes](https://unity.com/releases/editor/whats-new/6000.7.1f1)
- [Unity Personal](https://activation.unity3d.com/products/unity-personal)
- [Unity license compliance and financial thresholds](https://unity.com/pages/license-compliance)

## 15. Phase 0 completion assessment

**Substantially complete as an inventory and baseline assessment, but not all Phase 0 exit conditions are met.**

Completed in this audit:
- Current main branch and migration roadmap reviewed.
- Principal documentation and source preparation/packaging scripts inspected.
- World schema, coordinate transform, tile manifest/baker, bake manifest, identity, semantic graph, and representative validators/tests inspected.
- Candidate release archive downloaded; all 5,557 asset hashes/byte counts independently verified; exact source workflow IDs/head commits, layer inventories, and candidate CI job results identified.
- Existing browser/runtime capabilities separated from Unity capabilities.
- Major data, licensing, origin, packaging, identity, LOD, streaming, and performance risks documented.
- A practical representative package strategy and Phase 1 requirements established.
- Recommended no-cost Unity toolchain and provisional minimum/recommended hardware budgets recorded; Unity Personal eligibility and actual target-hardware benchmarking remain unverified.

Still outstanding before Phase 0 can be called fully closed:
- Independently rebuild the candidate from geometry run 52967941266 (head `616a7662344f000aa693e9996b0558f44542d429`) and business-semantics run 52992509787 (head `7f649b4e53065d946eeae7d259484e10e585fb80`), then compare the release manifest and archive byte-for-byte. The current artifact's internal hashes and source lineage are verified, but a fresh rebuild has not been run.
- Integrate the generated citywide persistent identity registry into the unified release envelope, retain its source aliases, and reconcile it against the citywide feature catalog; the candidate's embedded identity registry still only covers the downtown preview.
- The game coordinate datum is selected as the HAER site-level locator; no surveyed-midpoint or control-monument acquisition is required. Package regeneration, transform-accuracy recording, vertical-reference consistency and visual QA remain release gates.
- Confirm Unity Personal eligibility before relying on the free license.
- Benchmark the provisional minimum/recommended hardware budgets in the Phase 4 vertical slice and revise from measured results.
- Verify the selected Unity Editor patch and URP/Input package set in a clean Windows project before Phase 2 implementation.

No production code, source dataset, browser runtime, deployment, or canonical data was changed as part of this inventory. Phase 1 should not begin by rewriting the pipeline; it should close the package-contract ambiguities and baseline evidence gaps above.
