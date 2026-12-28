# Semantic world graph contract

Contract: STLWorldSemanticGraph schema 1.1.0.

The semantic graph is a relationship layer over the persistent identity registry. It contains no geometry, tile coordinates, mesh indices, or renderer references. Nodes mirror every identity-registry entry; edges connect persistent IDs and carry evidence.

## Supported relationship types and endpoint rules

- belongs_to: building -> block
- has_entrance: building -> entrance
- entrance_of: entrance -> building
- pedestrian_access_to: entrance -> road
- road_incident_to: road -> intersection (reserved for verified physical intersection features)
- road_uses_connector: road -> connector (directly sourced from Overture Transportation Segment connector references; a connector is a network node and is not automatically labelled a physical intersection)
- adjacent_to: block -> block, with lexically ordered endpoints to avoid storing the same undirected relationship twice

These are deliberately a small initial vocabulary. New relationship types require a schema review and explicit endpoint constraints. Do not infer semantic edges merely because polygons touch or lines cross; evidence and a documented derivation method are required.

## Edge contract

Each edge has a deterministic ID derived from relationship type and its two persistent endpoint IDs, a relationship type, directed endpoint IDs, and one or more evidence records. Evidence records identify provider, dataset, source ID, and method. Duplicate edges, unknown identities, wrong endpoint types, missing evidence, self-edges, and noncanonical undirected edges are rejected.

## Build and validate

    python scripts/world/build_preview_semantic_graph.py --roads artifacts/map-build/roads-preview.json --identities artifacts/map-build/world-identities.json --output artifacts/map-build/semantic-graph.json --release-id 2026-12-16.0

The preview graph builder derives only road_uses_connector edges from Overture connector references. Each edge records the road source ID, method, and connector position fraction. The lower-level graph builder still accepts a reviewed relationship JSON array. The downtown graph now includes the road_uses_connector relationship only. In the pinned Overture release, all 2,986 road features expose connector references: 10,280 references resolve to 5,182 unique connector identities. The graph preserves each source road-to-connector link and its normalized position along the road. Connector nodes are network topology anchors, not claims that every connector is a street intersection.

### Aggregate topology QA snapshot

The deterministic `scripts/world/analyze_road_connector_topology.py` refresh step reports:

- Connector degree (number of road features referencing a connector): 869 degree-1, 3,692 degree-2, 475 degree-3, 129 degree-4, 16 degree-5, and 1 degree-6.
- Connector positions: 2,986 at road start, 4,308 interior, and 2,986 at road end.
- Connected components formed by shared connector IDs: 14 total; largest component 2,970 road features, next component 4, and 12 singleton road features.

This is a useful integrity/coverage diagnostic. It does not establish navigable routes, physical intersections, legal access, one-way direction, turn permissions, pedestrian connectivity, or grade-separated crossing behavior.

### Derived connector point layer

A separate `STLPreviewConnectorLayer` stores one 2D local point per persistent connector ID. The point is derived by interpolating the connector's normalized `at` fraction along the source road's projected LineString. For connectors referenced by multiple roads, the builder compares every derived position and accepts the mean only when the maximum pairwise spread is at most 0.05 m; otherwise it quarantines the connector and exposes no point geometry. In the pinned downtown snapshot, all 5,182 connector points pass, none are quarantined, and the maximum shared-reference spread is 0.0012776 m. The points remain derived from the same road geometry, not independent survey checkpoints, and contain no elevation. They are packaged separately from the semantic graph and lazy-loaded only when navigation/gameplay asks for them. Those require additional source semantics and validation. Building/block membership, entrances, pedestrian access, block adjacency, and physical intersection classification remain unpopulated until independent evidence is available.

## Runtime/save policy

Gameplay systems query this graph by persistent identity. Save files store persistent IDs and gameplay state; they do not store graph array offsets or tile-local geometry references. The graph is rebuilt/versioned independently of the renderer assets. Any future graph migration must preserve old identity IDs and provide explicit successor mappings.


## Runtime topology index

`src/world/roadNetwork.ts` provides an on-demand, renderer-neutral index over the semantic graph and connector point layer. It exposes road-to-connector membership, roads sharing a connector, and accepted connector positions in local east/north metres. It uses persistent identity IDs rather than mesh indices or tile IDs. Quarantined connector points remain addressable topologically but return no coordinate. The index does not calculate routes or infer one-way, access, turn, pedestrian, or grade-separation rules; those are still required before claiming a routable navigation network.
