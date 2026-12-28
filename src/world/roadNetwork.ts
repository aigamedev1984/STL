import type { PreviewConnectorLayer, WorldIdentityRegistry, WorldSemanticGraph } from "./mapAssets";
import type { PersistentIdentityId } from "./worldIdentity";

export interface RoadNetworkIndex {
  readonly roadCount:number;
  readonly connectorCount:number;
  getRoadConnectors(roadIdentityId:string):readonly PersistentIdentityId[];
  getRoadsAtConnector(connectorIdentityId:string):readonly PersistentIdentityId[];
  getConnectedRoads(roadIdentityId:string):readonly PersistentIdentityId[];
  getConnectorPosition(connectorIdentityId:string):readonly [number,number]|undefined;
}

export function createRoadNetworkIndex(graph:WorldSemanticGraph,connectors:PreviewConnectorLayer,registry:WorldIdentityRegistry):RoadNetworkIndex {
  if(graph.type!=="STLWorldSemanticGraph"||graph.schema_version!=="1.1.0"||graph.release_id!==registry.release_id) throw new Error("Road network graph does not match the identity registry.");
  if(connectors.type!=="STLPreviewConnectorLayer"||connectors.schema_version!=="0.1.0"||connectors.source.release!==registry.release_id) throw new Error("Connector points do not match the identity registry.");
  const types=new Map(registry.entries.map(entry=>[entry.identity_id,entry.entity_type]));
  const roadToConnectors=new Map<string,Set<PersistentIdentityId>>();
  const connectorToRoads=new Map<string,Set<PersistentIdentityId>>();
  for(const edge of graph.edges) {
    if(edge.relationship!=="road_uses_connector") continue;
    if(types.get(edge.from_identity_id)!=="road"||types.get(edge.to_identity_id)!=="connector") throw new Error("Road network edge has invalid endpoint entity types.");
    const road=edge.from_identity_id as PersistentIdentityId;
    const connector=edge.to_identity_id as PersistentIdentityId;
    if(!roadToConnectors.has(road)) roadToConnectors.set(road,new Set());
    if(!connectorToRoads.has(connector)) connectorToRoads.set(connector,new Set());
    roadToConnectors.get(road)!.add(connector);
    connectorToRoads.get(connector)!.add(road);
  }
  const positions=new Map<string,readonly [number,number]>();
  const seenConnectors=new Set<string>();
  for(const feature of connectors.features) {
    if(seenConnectors.has(feature.identity_id)||types.get(feature.identity_id)!=="connector") throw new Error("Connector point layer contains duplicate or mismatched persistent identities.");
    seenConnectors.add(feature.identity_id);
    if(feature.position_status==="consistent_source_references"&&feature.geometry) {
      positions.set(feature.identity_id,Object.freeze([feature.geometry.coordinates[0],feature.geometry.coordinates[1]] as [number,number]));
    } else if(feature.position_status!=="quarantined_reference_spread"||feature.geometry!==null) {
      throw new Error("Connector point layer contains an invalid position status.");
    }
  }
  const roadToConnectorsFrozen=new Map<string,readonly PersistentIdentityId[]>();
  for(const [road,ids] of roadToConnectors) roadToConnectorsFrozen.set(road,Object.freeze([...ids].sort()));
  const connectorToRoadsFrozen=new Map<string,readonly PersistentIdentityId[]>();
  for(const [connector,ids] of connectorToRoads) connectorToRoadsFrozen.set(connector,Object.freeze([...ids].sort()));
  const connectedRoads=new Map<string,readonly PersistentIdentityId[]>();
  for(const road of roadToConnectors.keys()) {
    const adjacent=new Set<PersistentIdentityId>();
    for(const connector of roadToConnectors.get(road)!) for(const other of connectorToRoads.get(connector)!) if(other!==road) adjacent.add(other);
    connectedRoads.set(road,Object.freeze([...adjacent].sort()));
  }
  return Object.freeze({
    roadCount:roadToConnectors.size,connectorCount:connectorToRoads.size,
    getRoadConnectors:(roadId:string)=>roadToConnectorsFrozen.get(roadId)??Object.freeze([]),
    getRoadsAtConnector:(connectorId:string)=>connectorToRoadsFrozen.get(connectorId)??Object.freeze([]),
    getConnectedRoads:(roadId:string)=>connectedRoads.get(roadId)??Object.freeze([]),
    getConnectorPosition:(connectorId:string)=>positions.get(connectorId),
  });
}
