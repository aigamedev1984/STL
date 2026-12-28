# Architecture Baseline

**Status:** Approved direction; implementation details remain subject to Stage 0/1 validation.

## 1. Product boundaries
The first release is a real-scale Saint Louis city explorer. Its core experience is free exploration by walking, flying, or orbiting; time-of-day changes; and a guided cinematic tour. Future systems may include vehicles, missions, or other gameplay, but those are not part of v1 and must not complicate the initial runtime.

## 2. Target technology
- Browser application: TypeScript, Vite, Three.js, WebGL 2.
- 3D interchange/assets: glTF 2.0 / GLB where appropriate.
- Geospatial preparation: Python-based reproducible pipeline, with geospatial libraries selected after maintenance/license/platform review.
- Tests: unit tests for deterministic/domain logic; browser automation for interaction and loading; data-validation tests for geographic products.
- Production: GitHub Pages. PR previews: Cloudflare Pages, pending a working end-to-end validation.

The exact package versions, test runner, lint stack, and CI action versions are not yet selected. Pin versions and document upgrade policy during Stage 0 implementation.

## 3. Coordinate and scale contract
- One world unit equals one metre.
- Local world origin: ground-level midpoint between the Gateway Arch legs.
- **Approved horizontal project CRS: EPSG:6344 (NAD83(2011) / UTM zone 15N), metre units.** All four original 2017 LAZ headers and the VPC snapshot identify EPSG:6344; checkpoint PRJ metadata agrees. ImageServer sample responses return Esri WKID 102384 (NAD_1983_2011_UTM_Zone_15N), consistent with EPSG:6344. The ImageServer REST service description still advertises WKID 26915 (NAD83 / UTM zone 15N); this is a documented service-metadata discrepancy, not a reason to relabel the source coordinates. Any new source must be transformed explicitly into EPSG:6344 with its datum operation recorded.
- Proposed engine axes: X east, Y up, Z north. Verify handedness and conversion at the geospatial-to-Three.js boundary.
- **2017 lidar vertical reference: EPSG:5703 (NAVD88 height) using GEOID12B.** Preserve the geoid model and units, not just the NAVD88 label. Other sources may use GEOID03, ellipsoidal heights, or another realization; transform explicitly and record the operation. Other sources may use GEOID03, ellipsoidal heights, or another realization; transform explicitly and record the operation.
- Use double precision for geospatial coordinates in preprocessing and tile metadata. Use camera-relative/floating-origin techniques in the runtime to preserve GPU precision over city-scale travel.
- Maintain explicit transforms between source CRS, project CRS, local-origin coordinates, and render coordinates. Never scatter coordinate conversion constants through gameplay code.
- The local Arch origin is a translation in the project coordinate frame, not a substitute for the geodetic CRS.

## 4. Layered architecture
1. **Source data:** immutable or versioned downloads with metadata, license, checksum, retrieval date, and source URL.
2. **Data preparation:** reprojection, cleaning, reconciliation, height derivation, terrain processing, topology/geometry validation, and provenance tracking.
3. **World schema:** engine-neutral types and stable identifiers for terrain, buildings, roads, water, vegetation, landmarks, and metadata.
4. **Bake/publish:** deterministic generation of validated, versioned spatial tiles and manifests.
5. **World runtime:** engine-neutral tile catalog, streaming state, geographic queries, deterministic simulation clock, and domain systems.
6. **Renderer adapter:** Three.js-specific scene objects, materials, lighting, LOD, culling, and GPU lifecycle.
7. **Experience/UI:** controls, quality settings, tours, loading/error states, accessibility, and debug/report tools.

The world schema and domain logic must not import Three.js. Renderer code consumes world data; it does not define geographic truth.

## 5. Geographic content model
- Buildings: stable ID, footprint, height, height source/method, confidence, roof/type attributes where available, provenance.
- Roads: stable ID, centerline, class, width/source or estimate, connectivity and intersection metadata.
- Terrain: elevation samples/mesh, source quality, vertical reference, tile bounds, no-data mask.
- Water: shoreline and surface level with source/date metadata; river surface behavior must be handled separately from terrain.
- Vegetation: observed inventories/canopy where available, separated from estimated procedural vegetation.
- Landmarks: surveyed or authoritative dimensions where available, source references, and hand-authored/procedural asset metadata.
- Tours: data-driven route/stops, camera intent, narration/caption metadata; no hard-coded route logic in the renderer.

Missing values remain missing or explicitly estimated. A source confidence field must not imply more accuracy than the source supports.

## 6. Streaming and tile format
The tile format is deliberately undecided. Stage 1 must compare:
- OGC 3D Tiles with glTF content and appropriate hierarchy/metadata.
- A custom, small, documented format tailored to the initial content and browser runtime.

Evaluate loading latency, transfer size, request count, parse/decode time, memory, draw calls, LOD behavior, authoring complexity, interoperability, tool maturity, and long-term maintenance. A hybrid may be justified only if its boundaries are clear and benchmarked.

Tile dimensions are also open. Test at least 256 m and 512 m footprints and hierarchical subdivision where dense blocks require finer granularity. Compare dense downtown with less dense riverfront/park content. Do not force one tile size if evidence supports content-specific hierarchy.

All tiles need explicit bounds, stable IDs, schema/version identifiers, dependencies, and integrity metadata. Runtime must handle absent, corrupt, stale, and incompatible tiles gracefully.

## 7. Runtime and performance
- Fixed-timestep domain simulation; render loop is presentation-only.
- Async tile loading with cancellation, prioritization, bounded concurrency, and predictable eviction.
- Explicit ownership and disposal for geometries, materials, textures, render targets, and other GPU resources.
- Shared materials and instancing/batching where suitable; LOD and culling based on measured visual/performance tradeoffs.
- Quality tiers (Low/Medium/High) are first-class configuration, not ad hoc runtime switches.
- Floating origin/camera-relative rendering for precision.
- Debug telemetry should include FPS/frame time, active/queued tiles, estimated CPU/GPU resource counts, draw calls, triangles, quality tier, and camera position.
- Report tools should copy a compact diagnostic bundle: build/version, browser, quality, camera/location, FPS/frame time, and recent loading errors.

## 8. Deployment and data hosting
- GitHub Pages is the intended production host, but its storage/bandwidth constraints must be monitored.
- Cloudflare Pages is the proposed PR-preview host; validate file-count/asset-size limits and account setup.
- Do not assume browser fetches from GitHub Release assets will work reliably; verify CORS, caching, range requests, and content types before using any external data host.
- Keep source datasets and large intermediate products outside normal application source history. Publish baked, versioned data separately when repository/site limits require it.
- Deployment must be reproducible from a clean checkout and documented data artifacts.

## 9. Security, reliability, and quality gates
- Least-privilege CI permissions; pin third-party actions to reviewed immutable references.
- Never expose deployment secrets to untrusted pull-request code.
- Validate source archives, file sizes, schemas, coordinate bounds, geometry validity, and tile references before publishing.
- Test offline/slow network behavior, corrupt/missing tiles, repeated streaming/eviction, long sessions, refresh, browser differences, and quality switching.
- Browser automation is useful for deterministic behavior, but screenshot/performance results from virtualized CI are not a substitute for real hardware.
- Every release records source versions, build inputs, data checksums, dependency versions, and known limitations.


## 10. Engine-neutral world dataset contract
- The versioned world dataset contract is independent of Three.js and browser runtime.
- Internal geometry positions use local metre tuples in [east, north, up] order. The renderer adapter is responsible for axis/handedness conversion.
- Horizontal project CRS remains EPSG:6344. Vertical reference is per-source and must not be assumed globally.
- The Gateway Arch ground-level midpoint remains the approved origin anchor, but its exact projected coordinates/elevation are unresolved. Do not invent them; datasets must declare origin status as unresolved until evidence is available.
- Every feature has a stable ID, kind, 3D geometry, and provenance records. Building heights are explicit measured/source-tagged/estimated/unknown values with method, confidence, review state, and method version where applicable.
- Initial validator is standard-library-only and enforces structural/domain invariants. Topology, source transformation, tile ownership, and runtime streaming remain subsequent contracts.


## 11. Coordinate transformation boundary
- All source-to-project horizontal conversions are explicit, reproducible preprocessing operations into EPSG:6344; source CRS, target CRS, axis policy, selected operation, reported operation accuracy, and library version are retained in the output report.
- Geographic inputs use longitude/latitude order at the API boundary (`always_xy`); projected inputs use their CRS-defined easting/northing units. Output project coordinates are metres.
- Local coordinates are derived only from a resolved, evidence-backed Gateway Arch origin in EPSG:6344. The transform refuses unresolved origins, missing source CRS, non-finite values, ballpark-only operations, and mismatched vertical references.
- Vertical values are not transformed by the initial horizontal converter. Source and origin vertical CRS identifiers must match exactly; otherwise processing stops until an explicit, independently validated vertical operation is implemented.
- The converter is a Python preprocessing tool and is not imported by the browser runtime.


## 12. Deterministic tile ownership
- Use a globally aligned EPSG:6344 metre grid with explicit tile size and half-open bounds [minE,minN,maxE,maxN). Tile indices use mathematical floor, including negative coordinates.
- Each source feature has exactly one canonical owner selected from a versioned deterministic representative-point method. Cross-tile geometry fragments may be referenced in neighboring payloads, but never acquire a second owner.
- The manifest binds a pinned source snapshot, canonical sorted feature-ID-set hash, deterministic tile IDs/bounds, payload paths/checksums, and exact owner membership. Tile size and payload format remain benchmark decisions.


## 13. Geometry coordinate transformation
- Source geometries are transformed in preprocessing using vectorized pyproj operations; supported 3D geometry nesting is preserved and all output positions remain local [east,north,up] metres.
- The resolved origin must declare horizontal EPSG:6344, an explicit vertical CRS, finite coordinates, and evidence references. Both the schema validator and transformation API enforce these gates.
- Vertical values are only offset after exact source/origin vertical CRS equality. No implicit geoid/datum transformation is performed.


## 14. Reproducible bake and release identity
- Every bake records a canonical build-input object and SHA-256 build ID covering pipeline/schema versions, all source snapshots and licenses, world dataset hash, coordinate operations, resolved origin evidence, tile-manifest hash, and explicit bake settings.
- Outputs are listed with deterministic relative paths, byte counts, and SHA-256 checksums. CI can verify output files without trusting filenames or metadata alone.
- Production bake validation is blocked until the approved Gateway Arch origin is resolved from independent evidence. Research benchmarks remain separately labelled and cannot be promoted by changing a status field.


## 15. Deterministic owner-tile geometry bake
- A research-only Shapely/GEOS preprocessing tool computes polygon point-on-surface, line length-midpoint, and point representative ownership anchors in local coordinates, restores the project EPSG:6344 origin, and assigns exactly one global-grid owner tile per feature.
- Tile payloads preserve full feature geometry and provenance, sorted feature IDs, canonical JSON serialization, and SHA-256 checksums. The existing tile manifest validator verifies output payloads.
- The first bake intentionally does not clip geometry at tile boundaries. This is a deterministic ownership baseline, not a production streaming package. Seam clipping, non-owning fragments, LOD, and OGC 3D Tiles remain separate stages.

## 16. Reproducible bake integration
- The geometry baker requires explicit source snapshot/license/checksum and coordinate-operation/version records; it does not infer provenance.
- It emits and validates a content-addressed STLBakeManifest against actual tile payload and tile-manifest bytes before reporting a build ID.
- Changes to source snapshots, origin evidence, operations, settings, or outputs are detectable through build identity and checksums.

## 17. Geometry clipping boundary
- Geometry clipping is isolated from feature ownership. The research primitive clips valid 3D geometries to tile rectangles and preserves interpolated Z values; it does not change canonical feature ownership.
- Fragment partition QA checks source coverage and rejects positive-dimensional overlaps. Boundary-only contacts are not emitted as fragments.
- The primitive is not yet wired into tile payloads. Runtime fragment references, neighbor indexing, and final seam contract remain gated until integration and adversarial tests pass.

## 18. Tile fragment payload contract
- Payload v1.1 separates one canonical owner metadata record from geometry fragments emitted into every intersected tile.
- Fragment IDs are deterministic (`feature_id@tile_id`); each fragment references the canonical owner tile.
- Fragment-only tiles may have zero owned metadata features. Point features remain in their half-open owner tile; line/polygon seam contacts are permitted only at zero-measure boundaries.
- Contract validator checks source ID equality, single ownership, fragment identity, 3D validity, owner-fragment presence, and complete/non-overlapping 2D reconstruction against the source dataset.
- **Integration gate:** the current baker still emits v1.0 complete geometries in owner tiles. Do not mix v1.1 payloads until the baker, tile manifest, bake manifest, and integration tests are updated together.

## 19. Integrated fragment tile baking
- The world tile baker emits payload schema 1.1.0: owner-only non-geometric metadata plus deterministic per-tile geometry fragments.
- Fragment IDs are `feature_id@tile_id`; each fragment references the canonical owner tile. Fragment-only tiles are supported.
- Candidate ranges use half-open bounds; MultiPoint components are grouped by their individual deterministic tile to avoid duplicated seam points.
- The baker validates payload hashes, exactly-one metadata ownership, owner-fragment presence, 3D geometry, and source-backed coverage/no-overlap before producing a bake manifest.
- Features exceeding 10,000 candidate tiles fail closed for manual review.

## 20. Deterministic geometry LOD preparation
- LOD simplification operates on complete source features before tile clipping. Neighboring fragments must never be simplified independently.
- Initial research levels: 0 m, 0.5 m, 2 m, and 8 m horizontal tolerances.
- Each candidate must preserve geometry type, validity, and 3D coordinates and satisfy its 2D Hausdorff error budget.
- LOD output is not yet integrated into tile payloads or selected by camera distance. Defaults require visual and performance calibration.

## 21. LOD-aware tile fragments
- Each geometry fragment contains the base geometry plus all declared LOD geometries.
- Simplification occurs once per whole source feature before clipping; tile fragments inherit identical seam coordinates from that shared result.
- Validation independently regenerates LOD source geometries and checks full partition coverage and non-overlap for each LOD.
- LOD levels remain provisional research settings and are not yet selected dynamically by camera distance.

## 22. Deterministic tile spatial lookup
- Build a stable coordinate-keyed tile index and eight-way neighbor graph from the tile manifest.
- Point lookup follows the grid's minimum-inclusive/maximum-exclusive boundary rule.
- AABB queries return sorted intersecting baked tile IDs; absent cells remain absent rather than being fabricated.
- The index primitive is engine-neutral and not yet emitted as a separate bake artifact or integrated with runtime streaming.

## 23. Bake artifact inventory and payload measurements
- The deterministic bake emits the tile manifest, spatial index, tile payloads, and reproducibility manifest as checksum-verified outputs.
- The spatial index is a derived artifact whose digest and schema are recorded in the reproducibility manifest.
- Per-tile raw and deterministic gzip sizes are reported. LOD geometry byte sums are diagnostic canonical-JSON measurements and must not be presented as independently compressed resource sizes.
- Resource splitting is deferred until browser request overhead, cache reuse, decompression, and GPU upload costs can be benchmarked together.

## 24. Tile residency planning
- A runtime-neutral planner derives a bounded desired tile set from player/focus position and tile AABB distance.
- Optional importance weights break otherwise equivalent priority choices; pinned tiles are mandatory and count against the configured tile-count budget.
- Planner output is deterministic and separates desired, load, and eviction IDs.
- The planner does not perform I/O or claim byte-accurate memory management. Runtime scheduling, cancellation, visibility, cache recency, and GPU lifecycle remain separate systems.


### Byte-budgeted resource cache planning
A pure cache policy complements tile residency selection. It plans by estimated resident resource bytes rather than tile count alone, accounts for caller-reported in-flight reservations, protects pinned resources, and retains existing resources by deterministic last-used sequence. The policy does not own browser memory, network requests, decoded objects, or GPU allocations; a future runtime adapter must supply measured costs and execute its plan.


### Deterministic asynchronous request scheduling
A pure request planner now defines bounded concurrency, desired-order prioritization, cancellation candidates for obsolete work, deterministic request identities, retry deadlines, capped exponential backoff, and exact-identity stale-response rejection. It does not execute requests or aborts. A future browser adapter must own network operations, persistence, payload validation, and GPU lifecycle.


### Independently addressable geometry LOD resources
Tile payload schema 1.2.0 contains canonical feature metadata and base geometry fragments. Each tile references separate checksummed LOD resources, one per declared LOD, with source snapshot identity and deterministic fragment ordering. The bake validator verifies all resource bytes and reconstructs source-derived whole-feature partitions at every LOD. Runtime fetching and camera-distance selection remain separate implementation work.


### Screen-space tile LOD selection
A pure LOD selector estimates projected geometric error from horizontal Hausdorff tolerance, viewport height, vertical field of view, and conservative camera distance. It selects the coarsest LOD within a caller-supplied pixel-error budget and uses hysteresis to reduce threshold oscillation. The selector does not request or transition resources; runtime integration and visual calibration remain open.


### LOD package byte comparison
The baker reconstructs the former monolithic tile payload from the same in-memory geometry and compares it with the v1.2 base-plus-selected-LOD package and the complete split package. It reports raw and deterministic gzip deltas per LOD. This establishes a reproducible packaging baseline, not a browser/network performance benchmark.


## CityWorks building source gate
The CityWorks CITYWORKS/CW_PRINT BUILDINGS polygon layer is a research candidate only. It advertises building height, eave height, roof form, base elevation, and roof direction fields, but does not document their units, vertical reference, measurement method, or accuracy. The City Mapping and Graphics terms prohibit redistribution without written City permission. Do not retrieve feature records for project retention, derive game assets, or publish them until written permission explicitly covers research retention, derivatives, and public browser-game distribution. Check whether the similarly attributed Assessor Buildings layer shares the same underlying source before treating either as independent evidence. See research/CITY_BUILDING_LAYER_VALIDATION.md.
