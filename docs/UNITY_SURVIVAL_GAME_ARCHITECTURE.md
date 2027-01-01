# Unity Survival Game Architecture — Foundation and Contracts

**Status:** Proposed production architecture; establishes constraints for Phase 1 package work and Phase 2 Unity bootstrap.  
**Product:** Single-player-first, downloadable Windows PC open-world survival RPG set in Saint Louis, Missouri.  
**Objective:** Build a durable game platform whose systems can expand independently without turning the map, player, or a central manager into a dependency hub.

## 1. Architectural decision

STL is a world platform plus independently deployable game capabilities, not a monolithic Unity scene. The city map is a foundational world-data and world-presentation capability. It is not the owner of survival rules, inventory, NPCs, quests, construction, persistence, or progression.

Use a modular, layered, data-driven architecture with explicit composition roots:

- Pure C# domain and application logic owns rules, state transitions, validation, and use cases.
- Engine-facing adapters connect those contracts to Unity, rendering, physics, input, audio, navigation, and platform APIs.
- Content definitions are authored as data and compiled/validated into immutable runtime definitions.
- Runtime state is owned by the system responsible for that state and serialized through versioned persistence contracts.
- Modules communicate through narrow interfaces and typed messages/events. They do not reach into one another's private implementation.
- The world package remains engine-neutral. Unity-specific import/runtime formats are adapters, not the canonical geographic source.

Do not start with a giant GameManager, WorldManager, PlayerManager, or universal service locator. Do not create a separate abstraction for every trivial method either. Boundaries should follow real ownership, change cadence, testability, and resource lifecycle.

## 2. Quality attributes and non-negotiable rules

1. **Independent change:** a new gameplay feature should normally add a module or extend a published contract, not require rewriting unrelated systems.
2. **One owner per state:** every mutable fact has one authoritative owner. Other modules query a read model or receive events; they do not keep competing copies.
3. **Stable identity:** persistent entities use domain IDs, never Unity instance IDs, scene paths, tile IDs, mesh indices, array offsets, or runtime object references.
4. **Explicit dependencies:** dependencies point inward toward stable contracts. No circular assembly references.
5. **No hidden scene coupling:** domain/application code cannot find objects by scene name, tag, hierarchy path, or FindObjectOfType.
6. **Data is not behavior:** ScriptableObjects and JSON define content/configuration; they do not become mutable save-game state or contain complex gameplay orchestration.
7. **Determinism where required:** world generation, loot rolls, crafting outcomes, and simulation steps use explicit seeded/random-stream inputs and stable ordering. Never rely on UnityEngine.Random global state for persistent outcomes.
8. **Frame-rate independence:** survival, time, resource depletion, and world simulation use an explicit simulation clock/tick policy, not per-frame delta accumulation scattered across components.
9. **Lifecycle ownership:** asynchronous work, cancellation, pooling, subscriptions, and loaded assets have explicit owners and teardown rules.
10. **Fail visibly:** invalid schemas, missing identities, corrupt tiles, unsupported geometry, and broken dependencies produce actionable diagnostics. Never silently drop world or gameplay state.
11. **Test without the scene:** domain and application rules must run in ordinary .NET tests without rendering, physics, or a running Unity scene.
12. **No paid runtime dependency:** prefer Unity-supported built-in/official capabilities and authored project code; third-party dependencies require explicit review and approval.

## 3. Layered architecture

    Unity Player / Editor
             |
    Composition Roots + Adapters
    Input | UI | Audio | Physics | Rendering | Files
             |
    Application Use Cases
    Commands | Queries | Coordinators | Workflow Ports
             |
    Domain Modules
    Player | Survival | Inventory | Items | Crafting | World
    Buildings | Interiors | Construction | NPC | AI | Quests
    Economy | Factions | Events | Time | Weather | Progression
             |
    Contracts / Shared Kernel (small)
    IDs | Units | Results | Clocks | Event envelopes
             |
    Infrastructure implementations
    Save files | Content catalog | Tile store | Asset cache
    Navigation backend | Telemetry | Platform integration

The dependency direction and state ownership are the contract. Infrastructure implements ports defined by application/domain-facing assemblies. Presentation depends on application interfaces, never the reverse. Read the diagram as a responsibility map, not as a dependency arrow: adapters and infrastructure depend on inward-facing application/domain contracts; domain code never references infrastructure or Unity assemblies.

**Domain:** Pure rules and entities/value objects for one capability. No UnityEngine references, file I/O, network calls, scene objects, or UI. Owns invariants and state transitions.

**Application:** Coordinates use cases across domain modules. Defines ports for external capabilities (clock, persistence, content lookup, world queries). Applies range/availability checks and orchestrates transactions. Does not own rendering or physics implementation.

**Infrastructure:** Implements persistence, package readers, caches, asset loading, platform services, and other ports. Handles retries, cancellation, corruption detection, checksums, and resource lifetime. Does not decide gameplay meaning.

**Presentation / Unity adapters:** MonoBehaviours are thin composition/presentation adapters: read input, call application use cases, render view models, and forward Unity callbacks. Unity physics and navigation are accessed behind adapters where application code needs them. Scenes and prefabs are composition and presentation assets, not hidden databases of gameplay truth.

## 4. Module boundaries and ownership

These are logical bounded contexts. Implement them incrementally; do not create empty systems merely to satisfy a diagram.

| Module | Owns | Must not own |
|---|---|---|
| Core.Contracts | Stable IDs, units, result/error types, time abstractions, event envelopes | Gameplay rules or Unity objects |
| WorldData | Engine-neutral package DTOs, manifests, provenance, geometry metadata | GameObject lifetime or player state |
| WorldRuntime | Tile catalog, streaming state, spatial queries, loaded feature handles | Loot, NPC schedules, quest progress |
| WorldPresentation | Consumes versioned renderer-independent appearance profiles/catalogs; builds terrain/road/building/vegetation meshes, materials and visual LOD | Canonical feature identity, building enterability or survival rules |
| Player | Player identity, movement intent/state, player interaction intent and player-owned state boundaries | Item definitions or world streaming |
| Interaction | Target acquisition, interaction range/visibility checks, interaction request/result contracts and orchestration | The target module's item, door, container, building or NPC state and behavior |
| Survival | Health, stamina, hunger, thirst, temperature/exposure, conditions, recovery rules | UI widgets or player animation |
| ItemsInventory | Item definitions, stacks, containers, equipment slots, transfers | Crafting recipes or world rendering 
| PlacesBusinessSemantics | Source-derived places/POIs, business categories, operating-status hints and evidence-bearing place-to-building associations | Building identity, authoritative shop availability or business simulation rules |
| Crafting | Recipes, requirements, stations, output transactions | Inventory storage implementation |
| ResourcesLoot | Resource nodes, scavenging/search outcomes, loot tables, respawn policies | Building mesh generation |
| BuildingsInteriors | Building gameplay profiles (including enterability), entrances, interior instances, room/portal topology, enter/exit workflows | Visual archetype/material selection or source footprint geometry mutation |
| Construction | Build definitions, placement validation, ownership, structural state, persistence | Terrain/road canonical source data |
| TimeWeather | Authoritative world clock, calendar, weather state and transition rules | Sky shader implementation |
| NPCSimulation | NPC identity, needs, schedules, relationships, goals and persistence | Tile renderer or UI |
| Navigation | Traversal graph/nav data, query and path request contracts | NPC decision-making |
| AICombat | Perception, behavior, encounters, combat rules and tactics | Input devices or animation controllers |
| QuestsDialogue | Objectives, dialogue, branching state, quest progression | Direct inventory or NPC internals |
| EconomyFactions | Trade, prices, ownership, faction reputation/relations | UI shop screens |
| WorldEvents | Timed/triggered events, event scheduling and outcome coordination | A universal event bus as a substitute for domain ownership |
| SavePersistence | Save orchestration, snapshots, migrations, integrity and recovery | Owning gameplay state or arbitrary object graphs |
| UIAudioPresentation | HUD, menus, accessibility, feedback, audio presentation | Authoritative gameplay state |

### Module interaction rules

- A module may depend on another module's published contract only when justified and one-way.
- Cross-module writes occur through explicit application commands/use cases, not direct mutation of another module's entity.
- Interaction mediates a request to a target capability; the target capability owns its own authorization rules and state transition. Player input does not directly mutate an interactable.
- Cross-module reads use query interfaces/read models, not internal repositories.
- Events communicate facts that have already happened (ItemTransferred, BuildingEntered, PlayerConditionChanged). Commands request an action; an event is not a command.
- Events are typed and versioned where persisted/replayed. Avoid stringly typed event names.
- No module may subscribe to every event and infer all game state. Each subscription has a named purpose and lifecycle owner.
- Do not introduce a global event bus until concrete integration requires one. Local in-process dispatch is sufficient initially.
- Avoid synchronous dependency chains through many modules. Use application orchestration or a durable workflow when a feature spans many capabilities.

## 5. Unity assembly and source layout

Keep Unity-specific code separate from pure .NET code. Use assembly definition files (.asmdef) to enforce compile-time boundaries and reduce recompilation. Use a small number of cohesive assemblies at first; split when ownership/dependency/test boundaries justify it.

Suggested source layout (adapt names to Unity Assets conventions; keep generated/imported assets out of hand-authored source):

    UnityProject/
      Assets/_Project/
        Runtime/
          Core/Contracts/
          World/
            Data/
            Streaming/
            Spatial/
            Presentation/
          Gameplay/
            Player/ Interaction/ Survival/ Items/ Inventory/ Crafting/
            Resources/ Buildings/ Construction/ TimeWeather/
            NPC/ Navigation/ AICombat/ Quests/ Economy/ WorldEvents/
          Persistence/
          Presentation/UI/ Audio/ Input/ Camera/
        Adapters/Unity/Physics/ Rendering/ Navigation/ AssetLoading/ Platform/
        Composition/Bootstrap/ SceneComposition/
        Editor/WorldImport/ Validation/ ContentAuthoring/ Diagnostics/
        Tests/EditMode/ PlayMode/ Integration/
        Content/Definitions/ Catalogs/
        Scenes/ Prefabs/ Art/ Audio/ Settings/
      Packages/
      ProjectSettings/

The pure domain/application source belongs in assemblies that reference no UnityEngine. A practical initial assembly plan:

- STL.Core.Contracts: minimal shared primitives and interfaces.
- STL.World.Contracts: world/package and spatial query contracts.
- STL.World.Application: world catalog/streaming use cases.
- STL.World.Unity: Unity rendering/physics/asset adapters.
- STL.Gameplay.Contracts: only cross-capability public contracts; keep it deliberately small.
- STL.Gameplay.<Capability>: cohesive gameplay assemblies as implementation begins (initially Player, Interaction, Survival, ItemsInventory, Buildings, Persistence).
- STL.Bootstrap: composition roots and scene wiring.
- STL.Editor.WorldImport: Editor-only importer and validators.
- STL.Tests.*: tests referencing only the assemblies under test.

Avoid a single STL.Gameplay assembly that becomes a dumping ground. Conversely, do not split every class into its own assembly. The asmdef dependency graph must be acyclic and checked in CI.

## 6. Shared schema and identity contracts

### 6.1 ID types

Use distinct strongly typed IDs, serialized as stable strings at file/save boundaries:

- WorldFeatureId: persistent identity for source-derived geography (building, road, water, park, landmark).
- GameplayEntityId: persistent identity for game-created or simulated entities (player, NPC, container, resource node, placed construction).
- BuildingId: semantic alias/wrapper over a WorldFeatureId when the feature is a building; do not mint a second unrelated ID for the same source building.
- InteriorId: stable identity for an authored/generated interior instance, linked to its parent BuildingId.
- ItemDefinitionId: content identity for an item type, not an individual item instance.
- ItemInstanceId: persistent identity for a unique item instance only when unique state matters; ordinary stack counts need not allocate one ID per unit.
- PlaceId: persistent identity for a source-derived semantic place/POI (Overture Place or OSM POI), separate from the physical building it may be associated with.
- LocationId: stable authored/gameplay location identity, optionally linked to one or more world feature or Place IDs.
- TileKey: spatial/cache address only; never persistent gameplay identity.
- ContentId: stable content definition identity plus explicit content version.

IDs are opaque outside their owning module. Never parse meaning out of a UUID or depend on its textual prefix in gameplay rules. Keep source aliases and provenance in registries, not consumer-specific hardcoded maps.

### 6.2 Spatial and measurement types

- Canonical geographic project units remain metres; source convention is local [east, north, up].
- Only the World coordinate adapter converts into Unity axes/handedness/origin.
- Use named types such as WorldPosition, WorldDirection, WorldBounds, Meters, MetersPerSecond, and WorldTileKey; avoid ambiguous bare Vector3 values in public contracts.
- Runtime spatial contracts must identify coordinate frame and origin/version. A position without a frame is invalid at package boundaries.
- Unity floating-origin shifts are presentation/runtime transforms; they must never rewrite canonical saved coordinates or persistent world identities.
- Large-world positions use double precision or integer/local-origin representations in the data/runtime boundary; convert to float Unity coordinates only inside a bounded local origin window.

### 6.3 Example engine-neutral world feature record

This is a conceptual logical record, not a declaration that the current candidate archive already has this exact JSON schema:

    {
      "schemaVersion": "1.0.0",
      "worldFeatureId": "stl:building:...",
      "sourceAliases": [
        { "provider": "microsoft-global-ml", "datasetVersion": "2026-11-12", "sourceId": "..." }
      ],
      "featureType": "building",
      "geometryRef": { "tileKey": "...", "payloadId": "...", "geometryType": "multipolygon" },
      "properties": {
        "height": { "value": 12.4, "unit": "m", "method": "imagery_ml", "confidence": "estimated" },
        "classification": { "value": "residential_context", "authority": "derived", "confidence": "context_only" }
      },
      "provenanceRef": "...",
      "validity": { "status": "accepted", "reviewState": "unreviewed" }
    }

The key separation is identity, source alias, geometry reference, typed attributes, provenance, and uncertainty. Exact wire fields and encoding belong in the Phase 1 package contract.

### 6.4 Gameplay entity and component state

Represent durable gameplay state as explicit versioned records. Do not serialize a Unity object graph or arbitrary component hierarchy.

Example logical envelope:

    {
      "schemaVersion": 1,
      "entityId": "game:npc:...",
      "entityType": "npc",
      "definitionId": "npc.civilian.resident",
      "worldAnchor": {
        "kind": "building_interior",
        "buildingId": "stl:building:...",
        "interiorId": "game:interior:...",
        "localPositionMeters": [2.0, 0.0, -1.5]
      },
      "components": {
        "needs": { "health": 100, "hunger": 24, "stamina": 80 },
        "inventoryRef": "game:container:..."
      },
      "revision": 14
    }

Actual component schemas are owned/versioned by their modules. A generic envelope does not mean every entity should have a universal component bag at runtime. Use explicit types and serializers; schema evolution is intentional.

## 7. World model: separate geography, gameplay overlays, and presentation

Three distinct layers must never be conflated:

1. **Canonical geography:** source-derived terrain, roads, footprints, water, parks, bridge candidates, and provenance. Immutable per released world version.
2. **Gameplay world overlay:** entrances, enterability, interior templates, resource nodes, loot/container state, NPC homes, quest hooks, construction, damage, ownership, and other authored/generated game facts. Versioned and linked to canonical world IDs.
3. **Presentation:** meshes, materials, colliders, render LODs, decals, lighting, particles, audio zones, and Unity objects. Rebuildable from geography + overlays + content.

A building can have an accurate exterior footprint but unknown entrance or floor plan. Enterability is an overlay fact with provenance/authoring status, not something inferred merely because a footprint exists. Procedural interiors must be marked generated and retain deterministic seeds/content versions.

### Building and interior contract

A building record should link:
- BuildingId (same persistent world feature identity);
- exterior geometry reference and source/provenance;
- optional height/levels with evidence and confidence;
- one or more EntranceId records with exterior position, approach/door transform, accessibility and confidence/status;
- InteriorId and interior generation/authoring definition where available;
- semantic tags and gameplay classification with authority/status;
- interaction/search/loot policy references as gameplay overlay data.

An entrance, room, door, container, or resource node is a gameplay entity/overlay with its own stable ID and parent relationship. Never store save state against mesh indices or current tile residency.

## 8. World streaming and simulation scale

World streaming and gameplay simulation are separate services with different residency policies.

**World streaming owns:** tile catalog and package version validation; spatial lookup and dependency/neighbor resolution; asynchronous load requests, cancellation and priority; bounded IO/decode/build queues; cache budgets and eviction; resource ownership and unload; tile lifecycle diagnostics and recovery.

**World presentation owns:** visual mesh creation, shared materials, batching/instancing; render LOD and visibility; separate simplified collider generation; renderer and GPU resource lifecycle.

**Gameplay simulation owns:** authoritative state for persistent entities whether loaded or not; simulation activation tiers (near/full, regional/reduced, distant/persistent summary); time advancement and deterministic catch-up rules; spawn/despawn decisions and entity state snapshots.

A tile unloading must not delete an NPC, loot container, quest state, or player construction. Loaded Unity objects are temporary views/proxies of durable domain state. Tile residency is not entity existence.

Use independent budgets for IO, decompression, mesh generation, main-thread application, GPU memory, CPU memory, colliders, active NPCs, and simulation work. A single max-loaded-tiles setting is not a complete performance strategy.

Before the first production importer or vertical-slice performance claim, record numerical budgets against an agreed minimum Windows PC: frame-time/FPS, CPU and GPU memory, package and tile load latency, concurrent tile work, draw calls, triangles, collider count, and near/regional/distant simulation cost. Do not invent targets in this architecture document; Phase 0 must select the hardware baseline and Phase 2/4 must measure and approve the budgets.

For distant simulation, explicitly define what advances and at what cadence. Do not simulate every NPC every frame across the entire city. Do not allow unloaded areas to freeze time if their persistent systems are meant to advance.

### Package and content trust boundary

World packages, save files, and authored content are data inputs, not executable extensions. Never execute code, load assemblies, or permit package-provided scripts/shaders as part of world import. Validate manifests and checksums before parsing; reject path traversal, absolute paths, symlinks, duplicate paths, unsupported encodings, invalid geometry, and inconsistent references. Enforce configurable compressed/uncompressed byte, entry-count, geometry-count, nesting-depth, and allocation limits before allocating large buffers. Checksums detect corruption but do not prove publisher authenticity; production distribution must also establish a trusted release source/signature or equivalent authenticated release process. Fail with actionable diagnostics rather than partially importing a package.

### Local package import and generated-content cache

The world package is installed locally and is immutable during a running session. The Unity Editor importer/runtime must:

1. Validate the ZIP central directory before extraction: canonical relative paths, no duplicate or case-colliding entries, no symlinks or encrypted entries, only approved compression methods, bounded per-entry and aggregate uncompressed sizes, bounded compression ratios, and exact inventory agreement with the package manifest.
2. Stream each entry to a staging directory while checking actual byte counts, CRC, and SHA-256. Never trust central-directory size declarations alone. Reject the entire import on any discrepancy.
3. Validate the engine-neutral package and all source component schemas before generating Unity assets.
4. Generate an immutable local cache keyed by the package `build_id`, importer/schema version, Unity editor/runtime version, target platform, render-pipeline version, and import settings. Build in a temporary cache location, validate outputs, then atomically promote it; never mutate a cache currently in use.
5. Keep authored Unity assets (prefabs, materials, audio, animation, UI) separate from generated geographic data. The package contains data, not executable extensions.
6. Stream world tiles from local storage through bounded asynchronous IO/decode/build queues. Use component tile indexes and explicit dependencies; prioritize visible/nearby content, prefetch in the direction of travel, apply hysteresis to avoid load/unload thrashing, and unload only when no active consumer retains the tile.
7. Keep the source package and generated cache independently removable/rebuildable. A cache miss or importer upgrade must never modify player saves or canonical source data.

Do not make Addressables or a remote content host a prerequisite for geographic streaming. This project has a no-cost deployment constraint and a locally installed base world. Start with a purpose-built local tile cache/streamer. Addressables may be evaluated later for authored Unity assets or optional content updates, with groups based on assets that are loaded and unloaded together; remote hosting is not assumed. Avoid placing the entire city in `Resources`.

The build ID must be a content identity, not merely a source-run label: it is the SHA-256 of the RFC 8785 JSON Canonicalization Scheme (JCS) serialization of the package manifest with the `build_id` field omitted, including component descriptors, runtime asset hashes, coordinate contract, provenance, and audit bindings. Python and Unity/C# must use the same JCS rules; any content or contract change must therefore produce a different build ID.

## 9. Time, deterministic simulation, and gameplay transactions

Create one authoritative WorldClock contract with explicit simulation time, pause/speed policy, save/restore, and fixed-step/tick scheduling. Presentation may interpolate clock state; it does not own it.

Survival and other time-based systems are invoked by the simulation scheduler at defined cadence. A need drain is expressed in simulation units (for example per game-minute), not per rendered frame.

Use seeded, named random streams scoped by feature/system/entity/event. A loot result should be reproducible from its stable context and saved state, not change because an unrelated system consumed a global random value.

Cross-module actions that mutate several owners must use explicit application workflows and validation. Example: crafting validates recipe and station, reserves/consumes inventory through the inventory application contract, then commits outputs; failure must not consume inputs. Similar transaction rules apply to trade, loot transfer, construction placement, and quest rewards.

## 10. Persistence and save-game architecture

Persistence is a cross-cutting infrastructure capability, but it does not own game state. Each module owns its versioned snapshot DTO and restore validation.

- Save files contain a top-level envelope: format version, game build/content version, world package ID/hash, save ID, timestamp, player reference, module snapshot index, checksums, and migration history.
- World-package compatibility is explicit: a save records the exact release/hash it was created against. A newer package may load that save only when a compatibility declaration and tested identity/content migration path exist. Missing or retired world identities must be resolved through reviewed migration data or surfaced for recovery; never retarget them by nearest geometry.
- Module snapshots are independently versioned and keyed by stable module ID.
- Persistent entity records use stable domain IDs and canonical/world-relative anchors.
- Save format must not contain Unity instance IDs, transient scene references, mesh/vertex indices, tile residency flags as world truth, or absolute machine paths.
- Use atomic write (temporary file + flush + replace), integrity checks, backup/rollback, and corruption diagnostics.
- Migrations are ordered, deterministic, testable transformations from old schema to new schema. Never silently discard unknown required state.
- Content definitions are referenced by stable IDs and content version. Define behavior when content is missing or renamed.
- Support checkpoints/transaction boundaries for high-value state changes; do not save every frame.
- Keep autosave scheduling separate from module state ownership.

Example top-level envelope:

    {
      "saveFormatVersion": 1,
      "gameBuild": "0.1.0",
      "worldPackage": { "releaseId": "stl-world-...", "manifestSha256": "..." },
      "contentCatalogVersion": "catalog-1",
      "saveId": "game:save:...",
      "savedAtUtc": "...",
      "moduleSnapshots": [
        { "moduleId": "player", "schemaVersion": 1, "snapshotRef": "snapshots/player.bin", "sha256": "..." },
        { "moduleId": "survival", "schemaVersion": 1, "snapshotRef": "snapshots/survival.bin", "sha256": "..." }
      ]
    }

## 11. Content authoring and schema evolution

Use ScriptableObjects for Unity editor authoring of item definitions, recipes, building archetypes, interior templates, NPC archetypes, loot tables, weather profiles, construction pieces, and tuning profiles. At build/import time validate and compile these into immutable runtime data/catalogs with stable IDs.

- Definition IDs are stable and independent of asset filenames or GUIDs.
- Renaming an asset does not change its content ID.
- Runtime code consumes interfaces/DTOs, not arbitrary ScriptableObject references throughout the domain.
- Mutable play state is stored in domain state and save DTOs, never written back into shared definition assets.
- Validate references, duplicate IDs, missing localization/audio/icon assets, impossible ranges, and incompatible schema versions in Editor and CI.
- Use explicit schema migrations for definition changes; do not silently reinterpret saved values.
- Keep balancing values in data where possible, but keep invariants and algorithms in tested code.

## 12. Extensibility without premature overengineering

The game is single-player-first. Do not build multiplayer, deterministic lockstep, distributed services, microservices, or a generalized mod SDK as part of the first slice. However, keep authoritative state transitions in application/domain services; make state-changing use cases explicit; keep IDs, commands, events, and snapshots serializable/versionable; keep platform input, rendering, physics, and file access behind adapters. Do not assume a network is always available or required. Record multiplayer/modding as future options, not present dependencies.

Prefer proven Unity GameObject/MonoBehaviour presentation and standard C# domain logic for the first vertical slice. Adopt Unity DOTS/ECS only for measured high-count workloads where profiling proves it beneficial and its complexity is justified. Do not mix ECS and GameObject ownership casually.

## 13. Quality gates and engineering workflow

Every new module/feature must supply:
- purpose, state owner, public contracts, and dependency direction;
- schema/version and migration implications where state persists;
- unit tests for domain rules and failure paths;
- integration tests for cross-module workflows;
- PlayMode tests only where Unity lifecycle/render/physics behavior is relevant;
- diagnostics and recovery behavior;
- performance/memory budget where it adds ongoing cost;
- documentation of authored content and provenance where applicable.

CI should progressively enforce clean Unity batch-mode compile/import with pinned editor/package versions; asmdef dependency graph and forbidden-reference checks; EditMode and domain unit tests; package schema and fixture validation; deterministic import/output checks where expected; save migration and round-trip tests; PlayMode smoke tests; and build artifact/license/provenance checks.

No new cyclic dependency; no persistent state tied to Unity objects; no direct module-internal writes; no unbounded per-frame work; no silent schema fallback; no global singleton without an explicit decision record.

### External engineering references

These are implementation references, not blanket instructions to adopt every Unity subsystem:

- [Unity: Scaling Workflows for Medium To Large Projects](https://unity.com/blog/scaling-workflows-lessons-from-medium-to-large-projects) — focused building blocks, loose coupling, assembly definitions, dependency-cycle prevention, and automated asset standards.
- [Unity: ScriptableObjects best practices](https://unity.com/how-to/get-started-with-scriptableobjects-demo) — modular authored data, custom Editor tooling, and the distinction between reusable definitions and mutable save-game state.
- [Unity: Addressables planning and best practices](https://unity.com/blog/engine-platform/addressables-planning-and-best-practices) — group content around what loads/unloads together and balance bundle size against catalog overhead. This informs future authored-content delivery but does not justify a paid or remote service dependency for the local world package.
- [Unity: Runtime asset management](https://docs.unity.com/en-us/engine/6000.6/manual/assets-and-media/assets-managing-runtime/introduction) — select direct references, content directories, AssetBundles, or Addressables according to actual content lifetime and update needs.
- [RFC 8785: JSON Canonicalization Scheme](https://www.rfc-editor.org/rfc/rfc8785.html) — portable canonical serialization for content hashes; the Unity importer can reproduce the package build ID without depending on Python's JSON formatting.
- [OWASP: Path Traversal Prevention](https://cheatsheetseries.owasp.org/cheatsheets/Path_Traversal_Prevention_Cheat_Sheet.html) — archive path validation, symlink rejection, Windows path edge cases, and extraction containment.

## 14. Decisions and implementation order

| Decision | Current direction | Revisit when |
|---|---|---|
| Runtime model | Modular pure-C# domain/application + Unity adapters | Profiling or a concrete system justifies another model |
| Presentation | GameObjects/MonoBehaviours; URP is provisional pending the Phase 0 render-pipeline decision | Measured rendering/instance scale requires alternatives |
| Large-world position | Canonical metre coordinates + bounded local Unity origin | Coordinate proof determines exact origin strategy |
| World package | Engine-neutral, versioned, content-hashed | Phase 1 compatibility tests expose a real gap |
| Persistence | Module-owned snapshots + central save orchestration | Actual save volume/performance warrants format change |
| Messaging | Typed in-process commands/queries/events | Concrete async/replay/network requirement |
| AI simulation | Tiered simulation and explicit navigation contracts | Population benchmarks determine implementation |
| Multiplayer | Not in initial scope | Product decision and separate network architecture review |
| ECS/DOTS | Not default | Profiling demonstrates need |

Implementation order:
1. Approve and version the contracts and dependency rules in this document.
2. Map existing Python/world package fields to the engine-neutral world DTO and identify missing identity/LOD/coordinate data.
3. Define the world package consumption profile and machine-readable validation reports.
4. Create the Unity project with asmdefs, CI, test assemblies, coordinate adapter and diagnostics.
5. Prove world tile import/streaming against the downtown fixture.
6. Add the first vertical slice gameplay modules (Player, Interaction, Survival, Items/Inventory, SavePersistence) against stable contracts.
7. Add buildings/interiors, resources/loot, construction, time/weather, NPCs, quests and other capabilities as separately gated modules.

**Phase 1 must not implement the map importer before the module boundaries, world identity rules, coordinate contract, streaming/persistence boundaries, and fixture schema are documented and validated.** This is architecture-first, not a demand to build all gameplay systems before the first map appears.
