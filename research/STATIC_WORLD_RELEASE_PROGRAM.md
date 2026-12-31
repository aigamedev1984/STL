# Static World Release and Runtime Independence Programme

**Status:** Stage 0 baseline audit complete; a deterministic static-world candidate is being built from pinned snapshots; local hashed-address search is deployed; permanent release publication and deployment pinning remain open  
**Target repository:** `aigamedev1984/STL`  
**Production objective:** A complete, immutable Saint Louis world dataset that the browser can render and query without contacting external geographic-data providers or generating the city's population at runtime.

## 1. Decision and scope

The production city model must be a prebuilt, versioned static dataset. Source acquisition and geographic processing happen in a separate, controlled bake pipeline. The released browser application consumes only the static world release that is deployed with it.

The runtime must not:
- query OSM, Overture, USGS, municipal GIS, Nominatim, or any other source/provider API;
- download source datasets or ask a provider to generate map features;
- create, infer, or populate citywide geographic features from remote responses;
- depend on temporary GitHub Actions artifacts to discover which version of the city to load;
- silently substitute a smaller downtown preview when a required citywide release is missing or incompatible.

The runtime may:
- request static, versioned tiles and manifests from the same origin as the application;
- decode and validate baked assets, stream nearby tiles, build GPU buffers, and perform local spatial queries;
- run deterministic local gameplay or presentation effects that do not alter the authoritative geographic dataset.

This programme does not prohibit deliberate, manually approved source refreshes. It separates refresh/baking from application deployment and runtime.

## 2. Stage 0 — current-state audit

Audit performed against `main` commit `deb799fee3452f05f467d6fb5d42c3c1a7920164` on 2026-12-31.

### 2.1 Browser runtime

The runtime already uses relative, same-origin paths for its geographic asset requests. The checked-in downtown package under `public/data/` currently contains:

- `map-manifest.json`;
- buildings and roads preview JSON;
- a compressed Float32 terrain grid and its header;
- compressed persistent world identities, semantic graph, and connector geometry.

The citywide loaders use relative paths under `./data/` for terrain, buildings, business semantics, roads, road surfaces, residential estimates, green space, water, and bridge inventory. Tile requests are streamed from the static site rather than queried from geographic providers.

**Address provider removed:** `src/world/addressNavigation.ts` now resolves addresses from a same-origin static index. The index contains only SHA-256 base/unit address keys, OSM feature IDs, geometry roles, boundary relation, and coordinates; raw address strings are not published. The browser normalizes and hashes the submitted query locally, then matches it without sending the query to a provider. No Nominatim endpoint or fallback remains in the runtime. Coverage is limited to addresses mapped in the pinned OSM snapshot; missing or ambiguous matches are reported rather than guessed.

### 2.2 Deployment and data availability

The deployment workflow `.github/workflows/deploy-pages.yml` does not yet build exclusively from a permanent, immutable world release:

- It locates the latest successful `microsoft-residential-context.yml` workflow run and downloads its `stl-microsoft-osm-residential-context` artifact.
- It separately locates and downloads the latest successful `citywide-commercial-business-semantics.yml` artifact.
- It copies the artifact contents into `public/data/citywide-*` before the Vite build.
- The primary citywide source artifact has a finite retention period (90 days in its current producer workflow); the business-semantics artifact currently has 14-day retention.
- Therefore the same application commit is not, by itself, sufficient to reproduce the deployed city package indefinitely. Deployment depends on finding the correct prior workflow runs and unexpired artifacts.

The citywide packages are generated in network-enabled source workflows and passed forward as temporary workflow artifacts. This is a useful separation of source acquisition from browser execution, but it is not yet a durable static-world release process.

### 2.3 Source acquisition

Source acquisition and research workflows remain responsible for contacting public sources and compiling datasets. These workflows are build-time tools and must remain outside the browser runtime. A normal application deployment must not trigger a fresh source query or silently select the latest available source snapshot.

### 2.4 Existing data-format decision

The current runtime already consumes a hybrid static package: JSON manifests and semantic records, gzip-compressed JSON tiles, and a gzip-compressed little-endian Float32 terrain grid. The repository's prior Meshopt packaging benchmark found compressed single/tiled geometry packages larger than JSON after gzip for the tested preview, so JSON remains the canonical format unless a future representative benchmark demonstrates a material improvement. This programme does not authorize an unmeasured format migration.

## 3. Target architecture

### 3.1 Immutable world release

Create a single release-level manifest that identifies one coherent city snapshot. It must include:

- immutable `world_release_id` and world schema version;
- source snapshot identifiers, source dates, retrieval dates, licenses, and attribution;
- bake pipeline commit, tool/dependency versions, and deterministic build parameters;
- project CRS, axis order, units, vertical reference per applicable layer, and origin/anchor status;
- layer inventory, feature counts, coverage bounds, tile dimensions, and tile-index references;
- every asset's relative path, byte count, media/compression type, and SHA-256;
- cross-layer compatibility references (for example, building-semantic index to building geometry index);
- known omissions, quarantines, estimates, confidence limitations, and validation report references.

The manifest is the sole runtime entry point for geographic data. A release must be rejected as a whole if required layers are missing, incompatible, corrupt, or have inconsistent coordinate frames. Optional layers may be absent only when the manifest explicitly marks them optional and the application has a defined behavior for that absence.

### 3.2 Static tile payloads

Keep the existing 500 m spatial tiling and bounded streaming where it is already validated. Keep source/semantic identity separate from render geometry. Use deterministic filenames and content hashes so unchanged tiles can be reused between releases. Do not require raw PBF, GeoParquet, LAZ, source APIs, Python, or geospatial libraries in the browser.

The initial release should reuse validated current payload formats. A later geometry format change must be justified by representative citywide transfer, decode, memory, LOD, and GPU measurements and must preserve engine-neutral semantics and stable feature identities.

### 3.3 Durable publication and deployment

Publish each validated world package as a permanent, immutable versioned dataset artifact associated with this repository (initial candidate: a GitHub Release asset). The application deployment must pin an exact release ID/tag and SHA-256, download only that already-baked package during CI, validate it, and stage its contents into the static Pages output.

This is a build-time retrieval of a previously published static asset, not a live source-provider call or a city-population operation. The browser then requests only same-origin static files. If the pinned package cannot be retrieved or validated, deployment must fail closed and leave the last good production deployment intact.

Do not use expiring Actions artifacts as the production source of truth. They may remain temporary intermediates for candidate builds and QA.

### 3.4 Static address navigation

**Implemented:** `scripts/world/compile_citywide_address_search_index.py` builds a versioned ODbL index from the already-baked OSM feature export. It uses existing SHA-256 base/unit keys and does not add raw address tags to the package. The browser hashes the submitted query with Web Crypto and fetches only the same-origin `data/citywide-address-search/manifest.json` and index asset.

The deployed index contains 14,630 records: 14,101 unique base keys, 103 unit keys, 13,356 building-area records, and 1,274 address-point records. There are 421 duplicated base keys; the resolver spatially clusters nearby building/address-point representations, prefers a building footprint within a cluster, uses unit hashes when present, and reports distant ambiguity rather than choosing arbitrarily. The package validates the OSM snapshot hash, ODbL provenance, SHA-256 checksums, and raw-address exclusion.

The manual-submit interaction and map navigation remain. No remote geocoder fallback exists. Coverage is intentionally limited to address keys present in this OSM snapshot; a missing result is not proof that an address or building does not exist.

### 3.5 Offline and network boundaries

The application may be hosted on GitHub Pages, but its geographic data boundary is same-origin static content. No third-party data host or provider is needed by the running game. A later downloadable local distribution may serve the exact same application and world release from a local static server.

The authoritative city model is immutable during play. Local gameplay may add transient state, but it must not repopulate or rewrite the base city from external information.

## 4. Implementation stages and acceptance gates

### Stage 1 — permanent release packaging

**Implementation in progress:** `scripts/world/package_static_world_release.py` builds a deterministic candidate from the committed downtown preview and pinned citywide artifacts. The candidate workflow performs no source acquisition; it downloads exact prior successful artifacts, revalidates them, compiles safe derived layers, and packages one immutable directory/archive with checksums.

Current candidate layers:
- citywide terrain, Microsoft building footprints, OSM roads, green space, water, and bridge inventory;
- Overture/OSM-only building semantics, recompiled without Assessor parcel-use, parcel geometry, or zoning inputs;
- the existing 3,508-feature residential estimate layer, clearly marked as a non-authoritative gameplay estimate rather than measured geometry;
- the privacy-preserving local address-search index.

The Overture/OSM-only semantic package is deliberately partial: it links 5,571 buildings to categorized place records and classifies 3,700 buildings from explicit OSM tags. It does not contain the Assessor-derived enrichment currently present in production. Assessor use/zoning attributes remain excluded from a new public release until their redistribution basis is resolved. This is a release/coverage gate, not a reason to silently replace the current production layer.

The candidate excludes raw source extracts. It verifies the building/semantic index relationship, Overture Places snapshot hash, OSM manifest and source snapshot hashes, address-index integrity/privacy contract, EPSG:6344 and terrain EPSG:5703 contracts, the common provisional anchor, and each asset checksum. The current candidate remains `deployable: false` until the Assessor enrichment decision and remaining release gates are resolved. Existing OSM road tiles remain included; the separate terrain-conformed road-surface replacement is still withheld pending its quality gate.

The candidate is a temporary CI artifact, not yet a permanent world release. Pages deployment still stages citywide data from expiring Actions artifacts. Production deployment is not yet pinned to an immutable world-release ID.

**Remaining work:**
- Complete and inspect the latest candidate package inventory, size, deterministic archive hash, and layer manifests.
- Resolve Assessor-derived enrichment rights or obtain an explicit decision to ship without that coverage.
- Publish an approved immutable versioned dataset asset and pin its exact ID/digest in application deployment.
- Keep production deployment unchanged until the release gate passes.

**Exit gate:** A clean checkout plus an explicitly pinned world release can reproduce the exact same static `public/data` package without contacting geographic source providers or depending on expiring Actions artifacts.

### Stage 2 — deployment decoupling

- Change Pages deployment to consume only the pinned immutable world release.
- Remove automatic selection of “latest successful” source workflows from production deployment.
- Keep source acquisition/refresh workflows manual or explicitly triggered by source/pipeline changes.
- Require explicit promotion of a new world release ID before production can change geographic content.
- Fail closed on missing/corrupt release assets; never deploy a partial city silently.

**Exit gate:** Repeated app-only deployments use byte-identical world data and do not run source acquisition or geographic population workflows.

### Stage 3 — provider-independent runtime

**Address-search implementation merged and deployed.** The Nominatim request, endpoint override, and remote fallback were removed. Runtime tests cover address normalization, unit hashes, same-origin requests, checksum failures, duplicate/ambiguous addresses, and no-match behavior. Pages build validation staged the 3.66 MB local index successfully; the production deployment completed.

Source-level loader audit: all data loaders imported by src/main.ts were inspected. Their fetch targets are relative same-origin ./data/... assets. A scan of the deployed JavaScript bundle found no Nominatim, HTTPS provider URL, OSM API URL, or ArcGIS endpoint; the only http:// occurrence is the standard XHTML namespace.

Remaining work:
- Complete a repository-wide audit of any non-loader runtime modules and generated assets for provider SDKs or implicit remote fallbacks.
- Add a browser-level network audit that rejects third-party geographic requests.
- Have the user verify representative address lookups in the live browser. Some addresses may be absent from OSM; those must remain honest no-match results.
- Keep runtime tile streaming, checksums, cancellation, bounded concurrency, and graceful handling of corrupt/missing local tiles.

**Exit gate:** Browser verification passes with third-party network access blocked; every geographic request is same-origin and resolves to the pinned release.

### Stage 4 — complete static-world coverage

- Ensure every intended playable area and all required layers are included in the release.
- Verify terrain, buildings, roads, bridges, water, green space, business semantics, residential estimates, landmarks, and address index share the correct world frame and release identity.
- Retain stable IDs and source provenance through the release packaging boundary.
- Add release-level coverage, feature-count, and tile-seam reports.

**Exit gate:** The game can traverse the complete released city using only its packaged static dataset, with no external source calls or runtime city-population generation.

### Stage 5 — release and maintenance

- Record the world release ID in application build metadata and in-game diagnostics.
- Keep prior immutable releases for rollback.
- Refresh data only through a candidate bake, validation, license review, and explicit promotion.
- Document the exact procedure for producing a new world release from pinned source snapshots.

**Exit gate:** Production releases are reproducible, auditable, rollback-capable, and independent of temporary source-build artifacts.

## 5. Non-negotiable safeguards

- No browser runtime geographic provider calls.
- No remote geocoder fallback.
- No runtime citywide population generation from source APIs.
- No implicit use of `latest` source releases or latest workflow artifacts.
- No unvalidated or partially populated world release.
- No invented geometry or heights disguised as observed facts.
- Preserve ODbL and other source license obligations, public attribution, source provenance, stable identities, and coordinate/vertical reference metadata.
- Preserve geographic fidelity and current streaming/performance safeguards.
- Do not commit raw source datasets or large intermediate files to ordinary source history merely to make deployment static; use a durable, immutable dataset release asset where appropriate.
- No paid hosting or paid data dependencies.

## 6. Current blockers and next action

1. The latest candidate is a temporary CI artifact, not a permanent immutable world release. Pages deployment still downloads expiring source/business workflow artifacts.
2. Assessor-derived use/zoning enrichment is excluded from the new public candidate pending a documented redistribution basis. The safe Overture/OSM-only semantic layer is partial; do not silently replace the current production category coverage.
3. The static address index covers only OSM-mapped address keys. User browser verification and a full no-third-party-network audit remain.
4. The project coordinate origin remains provisional; the release must preserve that status and never imply survey-level origin accuracy.
5. Terrain-conformed road surfaces remain a separate quality-gated replacement; current OSM road tiles remain included and active.
6. Residential estimate tiles are included only as non-authoritative gameplay priors with their source limitations preserved.

**Next implementation:** Finish the latest candidate build and inspect its exact inventory/hash; complete the browser address-search verification; then publish an immutable world release and change Pages deployment to pin that exact release ID and digest.
