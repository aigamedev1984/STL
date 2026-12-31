# Static World Release and Runtime Independence Programme

**Status:** Stage 0 baseline audit complete; Stage 1 candidate packager and pinned-snapshot workflow implemented; candidate CI validation pending  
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

**Remaining external runtime dependency:** `src/world/addressNavigation.ts` defines the Nominatim endpoint `https://nominatim.openstreetmap.org/search`. A submitted address invokes `fetch` against that endpoint from `src/main.ts`. It is explicit submit-only lookup (not autocomplete), but it still requires a provider connection and is incompatible with a strict provider-independent runtime.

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

Replace the Nominatim runtime request with a locally baked address-search index. Build it from source records already approved for the world release (for example, OSM address nodes/ways and other redistribution-approved address evidence). The index must retain source provenance, normalization rules, stable feature/building/road links, and confidence/ambiguity status.

The local resolver must never fabricate a match. If an address is absent or ambiguous in the baked index, report that honestly. Do not fall back to a remote geocoder. Preserve the existing manual-submit interaction and map navigation behavior where the static index has adequate evidence.

### 3.5 Offline and network boundaries

The application may be hosted on GitHub Pages, but its geographic data boundary is same-origin static content. No third-party data host or provider is needed by the running game. A later downloadable local distribution may serve the exact same application and world release from a local static server.

The authoritative city model is immutable during play. Local gameplay may add transient state, but it must not repopulate or rewrite the base city from external information.

## 4. Implementation stages and acceptance gates

### Stage 1 — permanent release packaging

**Implementation in progress:** `scripts/world/package_static_world_release.py` now builds a deterministic candidate from the committed downtown preview plus the exact six citywide core packages (terrain, buildings, roads, green space, water, bridges). The candidate workflow downloads explicitly pinned successful workflow artifacts and does not run source acquisition. It validates source-snapshot consistency, the shared projected anchor, EPSG:6344/EPSG:5703 contracts, the business-to-building index relationship, and checksums/provenance before packaging.

The candidate is intentionally marked `deployable: false`. It excludes raw source extracts and withholds layers that have not passed publication gates:

- Business semantics: the current package contains Assessor-derived parcel-use/zoning associations and records City dataset terms without a clear redistribution license. Under `DATA_GOVERNANCE.md`, this remains quarantined from a new public release pending a documented rights decision. A future Overture/OSM-only semantic package can be compiled separately.
- Residential estimates: the committed source manifest explicitly states `automatic_runtime_approval: false` and `research_only_not_measured_or_runtime_approved`.
- Terrain-conformed road surfaces: the complete production coverage/rendering acceptance gate is not yet passed.
- Address search: runtime still calls Nominatim; a local baked index is not yet available.

The candidate is retained as a temporary CI artifact for validation only. It is not a permanent world release and is not used by production deployment.

**Remaining work:**
- Complete candidate CI and inspect the resulting package inventory, size, deterministic archive hash, and layer manifests.
- Resolve or permanently exclude the withheld layers without silently reducing the current production experience.
- Publish an approved immutable versioned dataset asset and pin its exact ID/digest in application deployment.
- Keep production deployment unchanged until a complete, approved candidate passes the release gate.

**Exit gate:** A clean checkout plus an explicitly pinned world release can reproduce the exact same static `public/data` package without contacting geographic source providers or depending on expiring Actions artifacts.

### Stage 2 — deployment decoupling

- Change Pages deployment to consume only the pinned immutable world release.
- Remove automatic selection of “latest successful” source workflows from production deployment.
- Keep source acquisition/refresh workflows manual or explicitly triggered by source/pipeline changes.
- Require explicit promotion of a new world release ID before production can change geographic content.
- Fail closed on missing/corrupt release assets; never deploy a partial city silently.

**Exit gate:** Repeated app-only deployments use byte-identical world data and do not run source acquisition or geographic population workflows.

### Stage 3 — provider-independent runtime

- Replace Nominatim with the static address index.
- Audit every runtime module for cross-origin URLs, provider SDKs, source API calls, and implicit remote fallbacks.
- Add automated tests that reject any runtime geographic request not resolved against the same-origin static world package.
- Keep runtime tile streaming, checksums, cancellation, bounded concurrency, and graceful handling of corrupt/missing local tiles.

**Exit gate:** Runtime browser tests pass with third-party network access blocked; every geographic request is same-origin and resolves to the pinned release.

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

1. The candidate packager is implemented, but its CI build and full package validation are pending.
2. The candidate is not yet a permanent release asset; Pages deployment still assembles citywide data from expiring workflow artifacts.
3. The business-semantic layer is withheld from a new public release until Assessor-derived parcel attributes have a documented redistribution basis or are replaced with a separately approved Overture/OSM-only layer.
4. Residential estimates remain explicitly research-only and are not included in the candidate.
5. Nominatim address lookup must be replaced with a baked local index before the runtime can pass a strict no-provider-call test.
6. The current project coordinate origin remains provisional; static packaging must preserve that status.
7. Terrain-conformed road surfaces remain subject to their own coverage/conformance gates.

**Next implementation:** Complete CI validation of the pinned static-world candidate, inspect its exact file inventory/size/hash, then implement the durable immutable release publication and deployment pinning only after all withheld-layer gates are resolved.
