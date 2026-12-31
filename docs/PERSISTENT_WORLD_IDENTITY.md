# Persistent gameplay identity contract

Contract: STLWorldIdentityRegistry schema 1.3.0.

## Identity rules

1. A persistent ID has the form stl:<entity-type>:<UUIDv5>. The UUIDv5 namespace is fixed in scripts/world/semantic_identity.py. Its name key is the entity type plus a canonical source tuple (provider, dataset, source_id).
2. Geometry, coordinates, tile IDs, LODs, material names, mesh indices, and transient runtime entity IDs are never inputs to persistent identity.
3. All known source aliases are recorded. When a provider changes a source ID, an existing identity is preserved only when an old alias is explicitly carried forward or a reviewed migration maps the new source to the old identity. No geometric-nearest-neighbour guess may silently rewrite save identity.
4. A source alias may belong to exactly one current feature and one persistent identity. Ambiguous source mappings, entity-type changes, and merge/split collisions fail closed.
5. Missing features in a partial-area refresh are retained. Absence from a package is not evidence that a real-world entity was demolished.
6. Retired, merged, and split identities are never silently reused. Merge/split records require explicit successor IDs. Migration tooling must preserve old IDs and produce a reviewed mapping.
7. Save data stores persistent identity IDs and gameplay state only. It must not store tile IDs, feature array offsets, mesh indices, or geometry hashes as entity identity.
8. Source attribution/license and complete source lineage remain attached to aliases; persistent identity does not change source data rights.

## Registry structure

Each entry includes identity_id, entity_type, canonical_source, source_aliases, lifecycle status, successor_identity_ids, created_in, and last_seen_in. Supported types include building, road, connector, block, entrance, intersection, place, water, vegetation, landmark, and terrain. Schema 1.2.0 added Overture transportation connector identities; schema 1.3.0 adds source-derived semantic place identities for Overture Places and OpenStreetMap POIs. Existing 1.1.0 and 1.2.0 identities migrate forward without changing their UUIDv5 IDs. A place identity is distinct from a building identity: a place may be associated with a building through evidence-bearing semantic linkage, but it is not the building itself. The registry also contains feature_bindings mapping the current normalized source feature ID to its persistent identity ID. This is a package-local join only; saves must store identity_id, never feature_id. The registry itself has a schema version and release ID. Entries remain in the registry when not present in a partial refresh.

## Build and validate

    python -m scripts.world.semantic_identity normalized-features.json artifacts/world-identities.json --release-id overture-2026-12-16.0
    python -m scripts.world.semantic_identity normalized-features-next.json artifacts/world-identities-next.json --release-id refresh-2027-01 --previous artifacts/world-identities.json

normalized-features.json is a JSON array using the engine-neutral feature kind and provenance fields. The tool is standard-library-only and deterministic. The previous registry should be version-controlled with the generated world package when this contract is integrated into the production bake. This implementation establishes the identity policy, tested registry builder, and packaged runtime resolver. The current downtown preview package includes its scoped registry; `src/world/worldIdentity.ts` builds a validated in-memory index that supports registry schemas 1.1.0, 1.2.0, and 1.3.0, including `place` identities in 1.3.0. The current `loadLocalMapAssets()` preview loader still accepts only the preview package schemas 1.1.0/1.2.0 and its existing building/road/connector binding set; it does not yet load citywide place payloads or a complete citywide registry. Do not conflate the standalone identity-index capability with full citywide package-loader support. The index rejects malformed IDs, schema-incompatible entity types, duplicate bindings, dangling references, alias conflicts, missing canonical aliases, and typed entity mismatches. Gameplay state and save files do not yet consume the resolver; when introduced, they must store only persistent identity IDs and must validate them against the registry/migration contract.

## Runtime integration

`loadLocalMapAssets()` returns the validated `identityRegistry` and `identityIndex`. Runtime systems should resolve a source feature ID once when binding an entity, then retain the persistent identity ID. They must not retain a mesh index, tile ID, feature-array offset, or geometry hash as identity. A missing binding is an error, not a cue to infer identity spatially.

## Semantic graph integration

The 1.2.0 identity registry includes Overture transportation connector identities. The separate `STLWorldSemanticGraph` schema 1.1.0 contains evidence-backed `road_uses_connector` edges. These are network connector nodes, not automatically physical intersections. The graph is packaged separately and exposed through lazy loading so it is not fetched during normal scene startup. Current downtown counts: 8,605 identities, including 5,182 connector identities, and 10,280 road-to-connector edges. The graph is not yet a full routing graph; verified directionality, access rules, pedestrian links, and physical intersection classification remain future gates.

## Future semantic graph relationships

Gameplay relationships will be represented separately as typed, versioned edges between persistent IDs—for example building --belongs_to--> block, entrance --serves--> building, and road --connects_to--> intersection. Geometry remains in the world dataset and render package; relationship records remain independent of meshes and tile layout. The graph contract is a subsequent implementation step, not implied by this identity registry.
