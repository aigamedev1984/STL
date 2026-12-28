# Semantic world graph contract

Contract: STLWorldSemanticGraph schema 1.1.0.

The semantic graph is a relationship layer over the persistent identity registry. It contains no geometry, tile coordinates, mesh indices, or renderer references. Nodes mirror every identity-registry entry; edges connect persistent IDs and carry evidence.

## Supported relationship types and endpoint rules

- belongs_to: building -> block
- has_entrance: building -> entrance
- entrance_of: entrance -> building
- pedestrian_access_to: entrance -> road
- road_incident_to: road -> intersection (reserved for curated named street intersections)
- road_connects_to: road -> connector (an Overture transportation connector is an explicit routing decision point)\n- road_connects_to: road -> connector (Overture transportation connector IDs are explicit network decision points)
- adjacent_to: block -> block, with lexically ordered endpoints to avoid storing the same undirected relationship twice

These are deliberately a small initial vocabulary. New relationship types require a schema review and explicit endpoint constraints. Do not infer semantic edges merely because polygons touch or lines cross; evidence and a documented derivation method are required.

## Edge contract

Each edge has a deterministic ID derived from relationship type and its two persistent endpoint IDs, a relationship type, directed endpoint IDs, and one or more evidence records. Evidence records identify provider, dataset, source ID, and method. Duplicate edges, unknown identities, wrong endpoint types, missing evidence, self-edges, and noncanonical undirected edges are rejected.

## Build and validate

    python -m scripts.world.semantic_graph world-identities.json reviewed-relationships.json semantic-graph.json --release-id semantic-graph-2027-01

The relationship input is a JSON array. Each record contains relationship, from_identity_id, to_identity_id, and evidence. Overture segment connector references now generate evidence-backed road_connects_to edges. Connector identities are distinct from named intersections, and one connector may be shared by multiple segments. The current pipeline generates these edges from the connector IDs and linear-reference positions in the pinned segment records, without inventing line intersections. Turn restrictions, access rules, connector point geometries, building/block membership, entrances, and pedestrian access remain future work. Connector entities use their own persistent identity type, distinct from named intersections. A connector may be referenced by multiple segments and may occur at an interior linear-reference position. A connector is a physical connection point, not necessarily a named street intersection. Connector identities are geometry-independent and may be shared by multiple road segments. The current connector build uses the connector IDs referenced by each road segment; it does not yet include connector point geometry or turn/access restrictions. Building/block membership, entrances, and pedestrian access still require dedicated source extraction and QA pipelines.

## Runtime/save policy

Gameplay systems query this graph by persistent identity. Save files store persistent IDs and gameplay state; they do not store graph array offsets or tile-local geometry references. The graph is rebuilt/versioned independently of the renderer assets. Any future graph migration must preserve old identity IDs and provide explicit successor mappings.
