import { describe, expect, it } from "vitest";
import { createRoadNetworkIndex } from "../../src/world/roadNetwork";
import type { PreviewConnectorLayer, WorldIdentityRegistry, WorldSemanticGraph } from "../../src/world/mapAssets";
const roadA="stl:road:123e4567-e89b-52d3-a456-426614174001";
const roadB="stl:road:123e4567-e89b-52d3-a456-426614174002";
const connector="stl:connector:123e4567-e89b-52d3-a456-426614174003";
const registry:WorldIdentityRegistry={type:"STLWorldIdentityRegistry",schema_version:"1.2.0",registry_id:"stl:saint-louis",release_id:"r1",
 entries:[
  {identity_id:roadA,entity_type:"road",status:"active",canonical_source:{provider:"test",dataset:"roads",source_id:"a",license:"CC0"},source_aliases:[{provider:"test",dataset:"roads",source_id:"a",license:"CC0"}]},
  {identity_id:roadB,entity_type:"road",status:"active",canonical_source:{provider:"test",dataset:"roads",source_id:"b",license:"CC0"},source_aliases:[{provider:"test",dataset:"roads",source_id:"b",license:"CC0"}]},
  {identity_id:connector,entity_type:"connector",status:"active",canonical_source:{provider:"test",dataset:"connectors",source_id:"c",license:"CC0"},source_aliases:[{provider:"test",dataset:"connectors",source_id:"c",license:"CC0"}]},
 ],
 feature_bindings:[{feature_id:"road:a",identity_id:roadA},{feature_id:"road:b",identity_id:roadB},{feature_id:"connector:c",identity_id:connector}]};
const graph:WorldSemanticGraph={type:"STLWorldSemanticGraph",schema_version:"1.1.0",registry_id:registry.registry_id,release_id:"r1",nodes:registry.entries.map(e=>({identity_id:e.identity_id,entity_type:e.entity_type,status:e.status})),
 edges:[{edge_id:"e1",relationship:"road_uses_connector",from_identity_id:roadA,to_identity_id:connector,evidence:[{provider:"test",dataset:"roads",source_id:"a",method:"connector"}]},
 {edge_id:"e2",relationship:"road_uses_connector",from_identity_id:roadB,to_identity_id:connector,evidence:[{provider:"test",dataset:"roads",source_id:"b",method:"connector"}]}]};
const connectorLayer:PreviewConnectorLayer={type:"STLPreviewConnectorLayer",schema_version:"0.1.0",feature_count:1,
 coordinate_reference:{projected:"EPSG:6344",axis_order:["east","north"],units:"metres"},source:{provider:"test",release:"r1",dataset:"connectors"},
 position_method:"test",spread_tolerance_m:0.05,features:[{id:"c",identity_id:connector,geometry:{type:"Point",coordinates:[12,34]},
 position_status:"consistent_source_references",reference_count:2,max_reference_spread_m:0,observations:[]}],limitations:[]};
describe("runtime road network index",()=>{
 it("builds adjacency through shared connector IDs and resolves local positions",()=>{
  const index=createRoadNetworkIndex(graph,connectorLayer,registry);
  expect(index.roadCount).toBe(2);expect(index.connectorCount).toBe(1);
  expect(index.getRoadConnectors(roadA)).toEqual([connector]);
  expect(index.getRoadsAtConnector(connector)).toEqual([roadA,roadB]);
  expect(index.getConnectedRoads(roadA)).toEqual([roadB]);
  expect(index.getConnectorPosition(connector)).toEqual([12,34]);
 });
 it("does not invent a position for a quarantined connector",()=>{
  const layer={...connectorLayer,features:[{...connectorLayer.features[0],geometry:null,position_status:"quarantined_reference_spread" as const}]};
  const index=createRoadNetworkIndex(graph,layer,registry);
  expect(index.getConnectorPosition(connector)).toBeUndefined();
 });
 it("rejects a road edge with incorrect endpoint types",()=>{
  const invalid={...graph,edges:[{...graph.edges[0],from_identity_id:connector}]};
  expect(()=>createRoadNetworkIndex(invalid,connectorLayer,registry)).toThrow(/endpoint entity types/);
 });
});
