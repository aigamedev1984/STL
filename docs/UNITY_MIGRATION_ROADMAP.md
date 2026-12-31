# Unity migration roadmap

**Status:** Approved migration roadmap; Phase 0 inventory recorded in [docs/PHASE_0_UNITY_MIGRATION_INVENTORY.md](PHASE_0_UNITY_MIGRATION_INVENTORY.md)  
**Product direction:** Downloadable Windows PC, open-world survival RPG set in a recognizable Saint Louis  
**Migration principle:** Preserve the engine-independent geographic investment; replace the Three.js presentation/runtime with Unity-native systems in validated stages.  
**Scope note:** The first production geography target is the existing City of St. Louis coverage. Expansion into the wider metropolitan area is a separate scope decision and must not be assumed by the importer or runtime.

## Phase 0 inventory

The current repository audit, package baseline, known gaps, risks, and recommended Phase 1 requirements are recorded in [Phase 0 — Unity Migration Inventory and Baseline](PHASE_0_UNITY_MIGRATION_INVENTORY.md). The inventory distinguishes candidate/status evidence from independently verified package contents. Phase 0 remains open for the specific evidence gaps listed in that document; do not treat the candidate archive as a deployable release or as Unity-import verified.

## 1. Product and technical direction

STL is no longer being planned as a browser city explorer. The target experience is a Skyrim-like survival game in which the player traverses Saint Louis on foot, enters buildings, searches for resources, encounters NPCs, and interacts with a persistent world.

Unity becomes the proposed production engine. The existing Three.js application is retained temporarily as a reference viewer and geographic QA tool; it is not the target gameplay runtime.

The migration must not turn into a rewrite of the geographic data pipeline. Keep source acquisition, normalization, coordinate operations, feature identity, validation, deterministic baking, and engine-neutral world packages outside Unity. Unity consumes those packages through a versioned importer/runtime adapter.

## 2. Non-negotiable preservation rules

1. **Geographic truth stays engine-neutral.** EPSG:6344 remains the approved horizontal project CRS; preserve the existing vertical-reference and origin-evidence rules. Do not introduce coordinate constants in gameplay scripts.
2. **Preserve scale and axes deliberately.** The project contract is metres. The existing engine-neutral geometry uses local `[east, north, up]` tuples. Unity's coordinate mapping must be explicit, tested, and documented; do not assume that Three.js axis conventions transfer unchanged.
3. **Preserve persistent identity.** Keep stable `stl:<entity-type>:<UUIDv5>` identities and source aliases. Gameplay state and saves reference persistent IDs, never tile IDs, mesh indices, array offsets, or generated GameObject instance IDs.
4. **Preserve provenance and uncertainty.** Measured, source-tagged, estimated, and unknown attributes remain distinguishable. The Unity importer must not silently promote estimated building heights or inferred classifications into authoritative facts.
5. **Preserve reproducibility.** Every importable world package has a schema version, release identity, manifest, input lineage, and verified checksums.
6. **Do not silently reduce coverage.** Compare imported feature counts, spatial coverage, bounds, tile ownership, and category totals against the source package.
7. **No runtime geographic provider dependency.** The production game consumes local/versioned world assets. Source downloads and compilation occur in explicit offline/CI build workflows.
8. **No premature gameplay coupling.** The world importer produces geography and metadata; loot, NPCs, quests, and interiors are separate gameplay layers linked by persistent identities.

## 3. Target architecture

```text
Public / licensed source snapshots
              |
              v
Existing Python geospatial preparation pipeline
              |
              v
Engine-neutral world schema + deterministic tile bake
              |
              v
Versioned, checksummed STL world package
              |
              v
Unity Editor importer and validation tools
              |
              v
Unity runtime world catalog / tile streamer
              |
       +------+------+
       |             |
       v             v
World rendering   Gameplay simulation
terrain/roads     player/NPCs/loot
buildings/props   interiors/survival
       |             |
       +------+------+
              v
     Persistent save-state layer
     keyed by stable world identities
```

### Repository organization (target)

Keep the existing repository and Python pipeline. Add a Unity project and Unity-specific code without moving or rewriting the source-data tooling.

Suggested organization:

- `UnityProject/`: Unity project, editor importer, runtime C# assemblies, scenes, prefabs, settings, and tests.
- `scripts/world/`: existing Python preparation, compilation, validation, and release tooling.
- `world-data/` or the established release-artifact location: versioned engine-neutral world packages; large generated packages should use the existing artifact/release strategy rather than inflate ordinary source history.
- `docs/`: contracts, migration decisions, import reports, performance budgets, and acceptance evidence.
- `tests/world/`: existing Python data-contract tests.
- Unity EditMode/PlayMode tests: importer, runtime streaming, coordinate mapping, persistence, and gameplay integration tests.

This is a target layout, not permission to relocate existing files before their dependencies and release workflow are audited.

## 4. Migration phases and acceptance gates

### Phase 0 — Freeze scope and establish the migration baseline

**Purpose:** prevent further investment in the wrong runtime while preserving the working reference.

Work:
- Declare Unity as the proposed production engine and Windows PC as the initial target.
- Keep the Three.js build available for geographic comparison; limit new work there to correctness fixes and QA tooling unless explicitly needed for migration.
- Inventory the repository by responsibility: engine-neutral data/contracts, Python build tools, Three.js renderer/runtime, browser UI, deployment, tests, and generated assets.
- Record the exact source release(s), schema versions, checksums, feature counts, geographic bounds, and current known quality limitations that form the migration baseline.
- Resolve Unity version, render pipeline, input approach, package policy, and minimum hardware target before project-wide implementation.
- Decide the first playable district and confirm whether initial release geography is City of St. Louis only. Do not treat the address-search subsystem as a gameplay requirement.

**Exit gate:**
- A reviewed migration inventory exists.
- A pinned baseline world package can be reproduced and validated.
- Unity version/render pipeline and Windows hardware targets are documented.
- No source-data or identity contract is weakened to make import easier.

### Phase 1 — Prove the engine-neutral package contract

**Purpose:** make sure the existing world package is a durable interchange format, not a hidden Three.js serialization.

Work:
- Audit the current tile payloads, manifest, geometry encoding, fragment references, LOD metadata, semantic sidecars, and identity registry.
- Identify Three.js-only assumptions, implicit axis conventions, material fields, renderer-specific LOD state, and unsupported geometry types.
- Define a versioned Unity consumption profile for the existing engine-neutral schema. Prefer consuming current payloads directly; add a deterministic conversion/bake step only where measurements show it is necessary.
- Specify handling for terrain grids, polygon/line/point features, holes, multipolygons, Z values, NoData, feature attributes, provenance, and cross-tile fragments.
- Define stable package APIs for tile lookup, neighbor/dependency resolution, and feature-to-persistent-identity binding.
- Add fixture packages covering dense downtown, residential blocks, parks, riverfront, tile boundaries, negative local coordinates, missing elevation, and unusual geometry.

**Exit gate:**
- The package schema and Unity consumption profile are documented and versioned.
- An independent validator can inspect every required feature and dependency without importing Three.js.
- Test fixtures prove geometry, coordinates, IDs, and provenance survive serialization.
- Unsupported cases fail explicitly rather than disappearing silently.

### Phase 2 — Unity project foundation and coordinate proof

**Purpose:** establish a maintainable Unity project before importing the city.

Work:
- Create the Unity project in `UnityProject/` using the selected supported Unity LTS release.
- Establish assembly definitions and clear boundaries: Core/WorldData, WorldRuntime, Rendering, Gameplay, Editor, and Tests.
- Set up source control hygiene for Unity-generated folders, asset metadata, large assets, and deterministic editor tooling.
- Implement a single authoritative coordinate adapter from local `[east,north,up]` metres into Unity world coordinates.
- Test axis orientation, handedness, vertical direction, metre scale, origin translation, floating-origin strategy, and large-distance precision.
- Implement a minimal debug scene with coordinate axes, known control points, terrain sample markers, and feature-ID inspection.
- Add automated EditMode tests for coordinate transforms and package parsing.

**Exit gate:**
- Known control points align within the documented tolerances.
- A one-metre source displacement renders as one metre in Unity.
- East/north/up directions and vertical references are visibly and automatically verified.
- Large-coordinate camera movement does not produce unacceptable precision drift.
- A clean checkout opens and builds in the pinned Unity version.

### Phase 3 — Build the Unity world importer

**Purpose:** automatically convert the existing city package into Unity-ready runtime assets.

Work:
- Create an Editor importer that reads the versioned world manifest and selected tile payloads.
- Import or generate terrain, building, road, water, bridge, vegetation, and landmark geometry.
- Preserve feature IDs, persistent identity bindings, source tags, height methods, confidence/review state, and attribution metadata.
- Handle tile fragments and canonical ownership without duplicate geometry or gaps.
- Generate shared materials and mesh assets; batch/instance repeated geometry where appropriate.
- Generate collider data separately from visual meshes. Use simplified collision proxies rather than automatically colliding every render triangle.
- Generate import reports with input/output checksums, feature counts by type, rejected features, warnings, bounds, mesh counts, vertex/index counts, and memory estimates.
- Make imports deterministic and incremental: unchanged package/tile checksums should not trigger unnecessary rebuilds.
- Add a clean reimport test to prove that generated assets can be recreated from the package.

**Exit gate:**
- One representative district imports without manual placement or per-building hand editing.
- Imported feature counts and bounds reconcile with the source manifest.
- No unexplained feature loss, duplicate ownership, tile seam gaps, or coordinate offsets.
- Reimporting identical inputs produces equivalent output and a useful audit report.

### Phase 4 — First Unity geographic vertical slice

**Purpose:** prove that Saint Louis is convincing and performant in the new engine before implementing broad gameplay.

Work:
- Select a contiguous, visually varied district containing streets, buildings, intersections, and at least one meaningful landmark.
- Import terrain, roads, buildings, water/green-space context where present, and the selected landmark.
- Implement a basic third-person controller, camera, collision, and terrain/road traversal.
- Add a developer overlay for tile state, feature identity, coordinate readout, frame time, memory, draw calls, triangles, and active colliders.
- Compare fixed camera locations against the Three.js reference and source QA views.
- Test walking across tile boundaries, fast traversal, repeated tile load/unload, missing/corrupt tiles, and long sessions.
- Establish measured performance budgets on the agreed minimum Windows hardware.

**Exit gate:**
- Player can traverse the complete test district without falling through geometry or encountering tile seams.
- Buildings, roads, terrain, and landmark positions match the reference within documented tolerances.
- Streaming and eviction remain stable during repeated boundary crossings and long sessions.
- Agreed frame-time, memory, and load-latency budgets are met on target hardware.
- The vertical slice is visually reviewed and accepted before citywide import is scaled up.

### Phase 5 — Citywide world streaming and visual production

**Purpose:** expand from the vertical slice to the full initial Saint Louis geography.

Work:
- Connect the Unity runtime to the complete world tile catalog and versioned package release.
- Implement prioritized asynchronous loading, cancellation, bounded concurrency, dependency loading, cache budgets, eviction, and recovery.
- Implement distance/importance-based LOD and geometry simplification; retain stable identity across all LOD representations.
- Add quality tiers and scalability settings.
- Improve materials, lighting, sky, weather-ready environmental hooks, surface variation, and city-specific visual character.
- Improve building silhouettes and archetype variety while keeping the source footprint and identity as the geographic anchor.
- Add meaningful road surfaces, sidewalks, intersections, water/shoreline treatment, parks, tree/canopy coverage, and landmark assets as supported by data and QA.
- Run coverage audits across downtown, residential, commercial, industrial, parks, riverfront, and city-edge areas.
- Keep visual estimates and procedural additions distinguishable from source-verified geometry in data and tooling.

**Exit gate:**
- The full agreed initial geography is traversable and streams without major holes.
- Coverage and category totals reconcile with the pinned release.
- Dense and sparse areas both meet performance budgets.
- Repeated streaming, reload, and long-session tests show no unbounded memory/resource growth.
- Representative geographic QA locations are accepted.

### Phase 6 — Enterable buildings and interior framework

**Purpose:** make the city playable at building scale, not just externally explorable.

Work:
- Define building interaction and entrance data contracts linked to persistent building IDs.
- Create an interior archetype system (for example residential, retail, office, industrial, civic, and service) that can support procedural and authored interiors.
- Separate exterior source geometry from gameplay interior geometry. Do not assume every footprint has a verified entrance or known floor plan.
- Build reusable modular interior kits, room graphs, door/portal transitions, stair/elevator primitives, and occlusion boundaries.
- Implement interior loading/unloading, exterior visibility management, lighting/audio transitions, and save-state persistence.
- Add an authoring/override layer for hand-reviewed entrances and special buildings without modifying canonical source geometry.
- Start with a small set of representative buildings and prove the complete enter-search-exit loop.

**Exit gate:**
- The player can enter, navigate, search, and leave selected buildings reliably.
- Interior/exterior transitions do not duplicate the player, lose world state, or create visibility leaks.
- Loot and interaction points remain associated with stable building/interior IDs across reloads.
- Unknown entrances and layouts are not fabricated as source facts; generated content is explicitly marked procedural.

### Phase 7 — Core survival gameplay framework

**Purpose:** build reusable gameplay systems on top of the stable city.

Work:
- Implement player state, health, stamina, hunger/thirst or other selected survival needs, inventory, equipment, resources, crafting, and interaction interfaces.
- Define item/resource data as data-driven definitions rather than hard-coded building-specific logic.
- Create deterministic loot placement and respawn policies tied to persistent building identities and interior locations.
- Implement time-of-day and weather simulation as authoritative simulation systems, not renderer-only effects.
- Implement save/load with versioned schemas, persistent IDs, migration support, and corruption recovery.
- Add difficulty/configuration and accessibility settings.
- Add automated gameplay tests for inventory, item transfer, crafting, resource depletion, death/recovery, save/load, and world persistence.

**Exit gate:**
- A player can complete a repeatable survival loop: explore, enter, scavenge, manage needs, craft/use resources, save, quit, reload, and continue.
- Persistent world changes survive application restarts.
- Save data contains stable IDs and gameplay state, not transient Unity object references.
- Simulation behavior remains deterministic where required and is independent of frame rate.

### Phase 8 — NPCs, AI, encounters, and combat

**Purpose:** populate the world with persistent, interactive inhabitants and threats.

Work:
- Define NPC identity, faction/role, needs, schedules, dialogue state, inventory, relationships, and persistence contracts.
- Implement navigation surfaces/graphs that account for sidewalks, roads, blocked passages, building entrances, stairs, and interiors.
- Add perception, decision-making, movement, interaction, combat, fleeing, and group behavior in separable systems.
- Use authored and procedural spawn zones with density caps and performance budgets.
- Keep NPC simulation distance-aware: full simulation near the player, simplified/offscreen updates at distance, and persistent state for unloaded areas.
- Add encounter design, combat feedback, balancing tools, and debug visualization.
- Validate pathing and behavior across exterior/interior transitions and streaming boundaries.

**Exit gate:**
- NPCs can navigate, interact, react to the player, and retain required state across unload/reload and save/load.
- AI remains within CPU/memory budgets at representative population densities.
- Navigation failures are observable and recoverable rather than silently teleporting or freezing NPCs.

### Phase 9 — Production hardening and release

**Purpose:** turn the vertical slice into a maintainable PC game release.

Work:
- Establish installer/build pipeline, versioning, crash diagnostics, logs, settings, input rebinding, accessibility, and update strategy.
- Run performance, memory, save-corruption, long-session, and hardware compatibility tests.
- Validate data/source licenses and redistribution conditions for every shipped dataset and asset.
- Complete visual, audio, interaction, gameplay, and geographic QA.
- Add automated clean-machine build verification and release artifact checksums.
- Document modding/extension boundaries if mod support is a future goal; do not let speculative modding delay core stability.
- Retire the Three.js runtime only after Unity reproduces all required reference/QA capabilities and the production acceptance gate passes.

**Exit gate:**
- Reproducible Windows build from a clean checkout/build environment.
- No critical data loss, streaming, save, or progression defects.
- Agreed minimum hardware meets performance budgets.
- License/provenance and release manifests are complete.
- Production build passes the final geographic and gameplay acceptance suite.

## 5. Workstream ownership and dependency order

The workstreams should proceed in this order, with limited parallelism:

1. **World data and contracts:** continue independently; avoid address-search work unless it serves a real gameplay feature.
2. **Unity foundation/importer:** begin after Phase 0–1 decisions; it is the critical path.
3. **World streaming/rendering:** build on the importer and vertical slice.
4. **Interior framework:** begin once stable building identity and exterior streaming are available.
5. **Survival systems:** can prototype with placeholder content in parallel after the Unity project foundation, but integrate only against stable world identity and save contracts.
6. **NPCs and combat:** begin after player movement, navigation, interior transitions, and persistence are reliable.
7. **Production content and optimization:** continuous, with explicit acceptance gates at each phase.

Avoid building a full NPC/quest system while the city importer, world streaming, and building-interior contracts are still unstable.

## 6. Explicitly not part of the migration

- Porting the address-search UI or geocoder as a core game feature.
- Recreating the Python geospatial pipeline in C#.
- Hand-building every city building or manually placing the city.
- Treating all building footprints as enterable buildings with known floor plans.
- Treating every source height/classification as authoritative.
- Requiring the full metropolitan area before the City of St. Louis vertical slice is proven.
- Rewriting stable identity, provenance, or coordinate contracts for convenience.
- Porting browser UI, GitHub Pages deployment, or browser-specific controls into the PC game.
- Adding multiplayer, vehicles, quests, or other major systems before their place in the product scope is deliberately decided.

## 7. Immediate next actions

The first implementation sequence should be:

1. Complete the repository migration inventory and freeze a reproducible world-package baseline.
2. Audit the current world package format against the Unity consumption requirements.
3. Select the Unity LTS release, render pipeline, input approach, and minimum Windows hardware target.
4. Create the Unity project skeleton and coordinate-proof test scene.
5. Implement the first importer for terrain, buildings, and roads using one contiguous downtown test area.
6. Validate feature counts, coordinates, visual alignment, and performance before expanding importer coverage.

No broad rewrite of the current Three.js runtime should be undertaken while these steps are in progress. The existing browser build remains a reference until the Unity vertical slice passes its acceptance gate.
