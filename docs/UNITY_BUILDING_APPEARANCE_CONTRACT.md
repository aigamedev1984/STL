# Unity Building Appearance Contract

**Status:** Phase 1 contract and engine-neutral Python reference builder/validator implemented in `scripts/world/building_appearance_catalog.py`, with regression fixtures in `tests/world/test_building_appearance_catalog.py`. Unity presentation/import remains future work.  
**Scope:** believable, recognizable Saint Louis building appearance at playable game scale. This is not a survey reconstruction, address system, or claim that unknown building details are known.  
**Depends on:** [Unity Survival Game Architecture](UNITY_SURVIVAL_GAME_ARCHITECTURE.md), [Unity World Package Consumption Profile](UNITY_WORLD_PACKAGE_CONSUMPTION_PROFILE.md), and [Building Height Recovery Plan](../research/BUILDING_HEIGHT_RECOVERY_PLAN.md).

## 1. Goals and non-goals

The map must read as Saint Louis from street level and from elevated viewpoints. Building appearance should preserve the city's real footprint patterns, block structure, height variation, density, neighborhood character, major civic/industrial forms, and recognizable landmarks.

The system does not attempt to reconstruct every facade or roof from unavailable data. It uses source evidence where defensible and controlled procedural art where it is not. The game must never present procedural guesses as measured geography.

Non-goals:
- address lookup or address-driven runtime behavior;
- exhaustive cadastral/survey accuracy;
- pretending that footprint-only source data proves height, roof type, floor count, occupancy, or enterability;
- coupling building appearance to the source-data compiler or a single Unity scene;
- requiring a unique hand-made mesh for every building.

## 2. Four separate responsibilities

1. **Geographic building record:** stable world identity, footprint geometry, source provenance, and any accepted height/level observations. This remains engine-neutral and immutable for a release.
2. **Semantic building context:** use/category evidence, business/place associations, residential context, and confidence. It does not silently establish exact occupancy or architectural style. Zoning is context, not proof of current use.
3. **Authored appearance profile:** game-facing choices such as massing archetype, roof family, facade family, material palette, frontage rhythm, and curated landmark override. These are versioned content and may be authored or inferred with explicit evidence status.
4. **Unity presentation:** mesh generation, materials, shaders, colliders, LOD, batching, and asset streaming. This is rebuildable output and never owns geographic identity or source truth.

A new visual style must not require rewriting the footprint compiler. A new source height provider must not require changing facade prefabs. A new Unity renderer must not change semantic classification.

## 3. Evidence and height policy

Every displayed vertical dimension must retain a typed basis:

| Height basis | Meaning | Permitted use |
|---|---|---|
| `accepted_measurement` | Independently reviewed measurement with declared reference and datum | Visual geometry; gameplay collision after range/quality checks |
| `validated_source_tag` | Source-tagged value that passed units, topology, and plausibility checks | Visual geometry; gameplay collision after quality checks |
| `unvalidated_source_tag` | Raw source-tagged value whose units/meaning/topology/plausibility are not yet fully reviewed | Optional low-confidence visual hint only; never clearance or navigation truth |
| `imagery_estimate` | Imagery/ML-derived estimate with explicit low confidence | Visual geometry with conservative bounds; not clearance truth |
| `floor_count_estimate` | Credible floor count with locally calibrated floor-to-floor model | Visual geometry with uncertainty; not clearance truth |
| `contextual_massing` | Game-scale fallback selected from broad archetype/footprint context | Visual massing only |
| `unknown` | No defensible height | Footprint/outline or conservative visual massing only |

Keep method, confidence, review state, source reference, vertical datum/reference, and uncertainty interval when available. Do not overwrite source observations with visual fallback values. The browser reference's current 4–24 m archetype ranges are gameplay-scale defaults, not measured heights. Its source-tagged unvalidated heights remain provisional display inputs and must not be promoted to accepted Unity height truth without the review gates above.

The source hierarchy and known limitations are governed by [Building Height Recovery Plan](../research/BUILDING_HEIGHT_RECOVERY_PLAN.md). Microsoft imagery/ML height estimates remain low-confidence until independently validated. The 2017 LiDAR experiment is not approved as production height truth. Unverified assessor data is not a redistributable source.

## 4. Appearance profile

An authored profile is keyed by persistent `world_identity_id`, not a tile, mesh, source row offset, or GameObject. The implemented `STLBuildingAppearanceCatalog` schema 1.0.0 contains a release-bound catalog manifest, controlled content-definition ID lists, and profiles with:

- `profile_id`: stable UUIDv5 authored profile identity, namespaced by catalog key and stable authoring key;
- `world_identity_id`: persistent building identity;
- `schema_version`: explicit profile schema version;
- `appearance_evidence_status` and `appearance_provenance`: evidence for archetype/roof/facade/material choices;
- `archetype_id`: controlled massing catalog reference;
- `height_basis`, `height_evidence_status`, `height_confidence`, `height_provenance`, optional `height_m` and `height_uncertainty_m`; heights are metres above local ground;
- optional `floor_count_estimate`, required whenever the height basis is `floor_count_estimate`;
- `roof_profile_id`: controlled roof-family reference, optional;
- `facade_profile_id`: controlled facade-family reference, optional;
- `material_palette_id`: controlled palette reference, optional;
- `frontage_profile_id`: rhythm/lot treatment reference, optional;
- `landmark_override_id`: curated landmark asset/profile, optional;
- `variant_seed`: deterministic safe 53-bit integer derived from stable identity and appearance schema version, unless deliberately authored;
- no enterability, door state, interior template, loot, or other survival-game state. Those belong to the separately versioned gameplay overlay and their owning gameplay modules.

Profile references resolve through a versioned content catalog. Unknown profile IDs are rejected or quarantined with a report; Unity must not silently choose an unrelated asset. The profile does not contain executable scripts or arbitrary asset paths.

### 4.1 Reference catalog implementation

The reference builder/validator enforces:
- one catalog bound to an exact `release_id` and `registry_id`, with deterministic `catalog_id` and RFC 8785 SHA-256 `build_id`;
- six controlled, sorted definition groups: archetypes, roofs, facades, material palettes, frontage profiles, and landmarks;
- only building identities may receive appearance profiles, with at most one profile per building in a catalog;
- every profile archetype and optional roof/facade/palette/frontage/landmark ID must resolve in its controlled group;
- deterministic variant seeds derived from persistent building identity and appearance schema version, not tile order or load order;
- explicit height reference `above_local_ground` and metre units;
- appearance evidence and height evidence/provenance are separate, so an authored archetype can coexist with a source-verified height without conflating their confidence; source-derived height bases require height provenance, and confidence/evidence combinations are constrained. Import reports expose appearance and height source-verification counts separately;
- unknown height has no numeric value; contextual massing is explicitly authored/inferred and low-confidence;
- uncertainty intervals must contain the displayed height; non-finite, boolean, negative, and implausible values are rejected;
- gameplay fields such as enterability are not accepted in appearance profiles.

The catalog schema currently stores controlled content IDs, not Unity asset paths or binary assets. A future Unity content catalog resolves those IDs to licensed assets. Missing references fail validation rather than silently substituting an unrelated asset.

### 4.1 Controlled massing archetypes

Initial categories are broad and data-driven:
- detached/attached low-rise residential;
- small multifamily and walk-up;
- mid-rise residential;
- high-rise residential;
- mixed-use street frontage;
- low/mid/high commercial office or retail;
- industrial/warehouse/logistics;
- civic/institutional/education/religious;
- utility/transport;
- generic conservative fallback;
- curated landmark.

These are appearance families, not authoritative building-use labels. Semantic evidence selects or weights candidates; it does not guarantee a specific use. Unknown or conflicting semantics fall back to generic massing, not a fabricated category.

### 4.2 Procedural variation

Use footprint dimensions, area, compactness, orientation, frontage, neighboring building scale, and supported height evidence to choose a profile variant. Use a deterministic seed from `WorldFeatureId` + catalog version so a building does not change appearance between loads or machines.

Procedural rules may create facade bays, window rhythms, roof silhouettes, parapets, setbacks, and material variation. They must preserve the canonical footprint boundary and must not move the building or change its geographic identity. Any roof/facade overhang is presentation geometry and must not change the ground footprint or gameplay access boundary.

Do not choose a unique roof/facade solely from broad use categories. Prefer district context and local building form where reliable source/curated evidence exists. Avoid obvious repeated copies by selecting from constrained variants, not by adding random per-frame variation.

### 4.3 Curated landmarks

Major landmarks that materially establish Saint Louis identity may use authored assets and explicit placement overrides. Keep them in a separate landmark content domain with persistent world identity, authored transform, scale review, LOD/collider policy, and visual verification evidence. A landmark override replaces presentation, not the underlying geographic identity or footprint provenance.

## 5. Unity presentation and performance

- Keep profile/catalog DTOs engine-neutral; Unity assets and components live in `STL.WorldPresentation`.
- Build presentation from validated profiles plus canonical footprint/height data. Do not place gameplay rules in mesh generators.
- Separate render mesh, simplified collision mesh, interaction anchors, and interior geometry. Do not use every render triangle as collision.
- Use LOD tiers: close street-level detail, mid-distance modular facade/roof, and far-distance low-cost massing/impostor. LOD changes must not alter identity, collision semantics, or navigation topology.
- Batch by compatible material/archetype and resident tile, or use GPU instancing where appropriate. Do not create one GameObject/renderer/material instance per window or facade detail.
- Keep material variants bounded and shared. Prefer palette/material parameters over unique material instances.
- Preserve the no-cost development constraint: prefer original procedural assets and verified permissive-license resources; do not require paid runtime services, per-building licenses, or paid marketplace dependencies. Record asset provenance/license in the content catalog.
- Generate/cook collision only for gameplay-relevant buildings and surfaces. Decorative facade details must not add colliders.
- Use asynchronous, cancellable tile presentation builds with bounded geometry allocation and main-thread upload. A stale tile completion cannot publish into a newer world session.
- Interior assets are separately streamed and instantiated when gameplay state says an entrance is usable; exterior appearance does not imply enterability.

Do not set numerical production budgets until the minimum supported PC and render pipeline are approved. The first benchmark fixture must report draw calls, batches, mesh count, vertices/indices by LOD, material count, collider count, CPU/GPU memory, build/upload time, and frame-time percentiles on the agreed hardware.

## 6. Validation and acceptance

A building appearance package/import report must reconcile:
- every profile's world identity and entity type;
- profile/catalog version and all referenced content IDs;
- evidence status and height basis/confidence;
- footprint, height and vertical datum compatibility;
- deterministic variant seed and repeat-build content hashes;
- geometry bounds, winding, holes, overhang policy and non-finite values;
- render/collision separation and LOD compatibility;
- missing/unknown profile references and fallback counts;
- source-derived, authored, inferred, and unknown totals.

Fixture coverage must include:
- dense downtown blocks with tall, mid-rise, low-rise, and mixed-use forms;
- historic brick residential streets and row-house patterns;
- detached and small multifamily residential blocks;
- industrial/warehouse districts;
- civic/institutional campuses;
- parks, riverfront and terrain transitions;
- tile boundaries and buildings spanning tile edges;
- irregular footprints, courtyards/holes, multipart footprints, narrow lots and large complexes;
- unknown-height, conflicting-semantic and missing-profile cases;
- curated landmarks and authored overrides.

The appearance fixture should be recognizable and geographically plausible, not survey-perfect. Review it at street height, neighborhood height, and city overview scale. Count reconciliation and uncertainty preservation are hard gates; architectural detail density is tuned to the actual performance budget.

## 7. Relationship to existing implementation

The current browser reference implements deterministic broad massing groups for residential, commercial, industrial, civic, and generic buildings, with source-height and estimated-residential layers retained separately. It is a visual QA prototype. It does not yet implement the full roof/facade profile catalog, curated landmark pipeline, Unity LOD system, collision separation, or production appearance profile importer.

The Unity system must reuse the semantic/evidence policy and geographic identities, not port the Three.js mesh implementation wholesale. The existing procedural archetype notes remain in [Procedural Building Archetypes](../research/PROCEDURAL_BUILDING_ARCHETYPES.md).
