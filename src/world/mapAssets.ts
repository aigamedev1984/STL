import type { PreviewBuildingLayer } from "./buildingPreview";
import type { PreviewRoadLayer } from "./roadPreview";
import type { PreviewTerrainHeader } from "./terrainPreview";
import { createWorldIdentityIndex, type WorldIdentityIndex } from "./worldIdentity";
import { createRoadNetworkIndex, type RoadNetworkIndex } from "./roadNetwork";
export interface MapAssetDescriptor { file:string; sha256:string; bytes:number; schema_version:string; media_type:string; compression?:"gzip"; uncompressed_bytes?:number; uncompressed_sha256?:string; }
export interface PreviewConnectorFeature { id:string; identity_id:string; geometry:{type:"Point";coordinates:[number,number]}|null; position_status:"consistent_source_references"|"quarantined_reference_spread"; reference_count:number; max_reference_spread_m:number; observations:Array<{road_feature_id:string;position_fraction:number}>; }
export interface PreviewConnectorLayer { type:"STLPreviewConnectorLayer"; schema_version:"0.1.0"; feature_count:number; coordinate_reference:{projected:"EPSG:6344";axis_order:["east","north"];units:"metres"}; source:{provider:string;release:string;dataset:string}; position_method:string; spread_tolerance_m:number; features:PreviewConnectorFeature[]; limitations:string[]; }
export interface WorldSemanticGraph { type:"STLWorldSemanticGraph"; schema_version:"1.1.0"; registry_id:string; release_id:string; nodes:Array<{identity_id:string;entity_type:string;status:string}>; edges:Array<{edge_id:string;relationship:string;from_identity_id:string;to_identity_id:string;evidence:Array<Record<string,unknown>>}>; }
export interface WorldIdentityRegistry { type:"STLWorldIdentityRegistry"; schema_version:"1.1.0"|"1.2.0"|"1.3.0"; registry_id:string; release_id:string; entries:Array<{identity_id:string;entity_type:string;status:string;canonical_source:Record<string,string>;source_aliases:Array<Record<string,string>>;successor_identity_ids?:string[]}>; feature_bindings:Array<{feature_id:string;identity_id:string}>; }
export interface MapAssetManifest { type:"STLMapAssetManifest"; schema_version:"1.0.0"; dataset:string; source_snapshots:Record<string,unknown>; assets:{buildings:MapAssetDescriptor;roads:MapAssetDescriptor;terrain_header:MapAssetDescriptor;terrain_data:MapAssetDescriptor;identities?:MapAssetDescriptor;semantic_graph?:MapAssetDescriptor;connectors?:MapAssetDescriptor}; summary:Record<string,number>; }
export interface LocalMapAssets { manifest:MapAssetManifest; buildings:PreviewBuildingLayer; roads:PreviewRoadLayer; terrainHeader:PreviewTerrainHeader; terrainElevations:Float32Array; identityRegistry?:WorldIdentityRegistry; identityIndex?:WorldIdentityIndex; loadSemanticGraph:()=>Promise<WorldSemanticGraph>; loadConnectors:()=>Promise<PreviewConnectorLayer>; loadRoadNetwork:()=>Promise<RoadNetworkIndex>; }
function assetPath(asset:MapAssetDescriptor,label:string):string {
 if(!asset||typeof asset.file!=="string"||!/^[a-z0-9._-]+$/i.test(asset.file)||asset.file==="."||asset.file==="..") throw new Error("Unsafe local map "+label+" filename.");
 if(!/^[0-9a-f]{64}$/.test(asset.sha256)||!Number.isSafeInteger(asset.bytes)||asset.bytes<=0) throw new Error("Invalid local map "+label+" integrity metadata.");
 return "./data/"+asset.file;
}
async function sha256(bytes:Uint8Array):Promise<string> { const buffer=bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength) as ArrayBuffer; const digest=await crypto.subtle.digest("SHA-256",buffer); return Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,"0")).join(""); }
async function fetchVerified(asset:MapAssetDescriptor,label:string):Promise<Uint8Array> {
 const response=await fetch(assetPath(asset,label),{cache:"force-cache"});
 if(!response.ok) throw new Error("Local map "+label+" request failed: HTTP "+response.status);
 const bytes=new Uint8Array(await response.arrayBuffer());
 if(bytes.byteLength!==asset.bytes||await sha256(bytes)!==asset.sha256) throw new Error("Local map "+label+" integrity check failed.");
 return bytes;
}
function parseJson<T>(bytes:Uint8Array,label:string):T { try{return JSON.parse(new TextDecoder().decode(bytes)) as T;}catch(error){throw new Error("Invalid local map "+label+" JSON: "+String(error));} }
export async function loadLocalSemanticGraph(manifest:MapAssetManifest,registry:WorldIdentityRegistry):Promise<WorldSemanticGraph> {
 const asset=manifest.assets.semantic_graph;
 if(!asset) throw new Error("Local map package does not include a semantic graph.");
 if(asset.compression!=="gzip"||!Number.isSafeInteger(asset.uncompressed_bytes)||typeof asset.uncompressed_sha256!=="string") throw new Error("Semantic graph compression/integrity metadata is invalid.");
 const compressed=await fetchVerified(asset,"semantic graph");
 const buffer=compressed.buffer.slice(compressed.byteOffset,compressed.byteOffset+compressed.byteLength) as ArrayBuffer;
 const raw=new Uint8Array(await new Response(new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
 if(raw.byteLength!==asset.uncompressed_bytes||await sha256(raw)!==asset.uncompressed_sha256) throw new Error("Semantic graph decompression integrity check failed.");
 const graph=parseJson<WorldSemanticGraph>(raw,"semantic graph");
 if(graph.type!=="STLWorldSemanticGraph"||graph.schema_version!=="1.1.0"||graph.registry_id!==registry.registry_id||graph.release_id!==registry.release_id) throw new Error("Semantic graph does not match the local identity registry.");
 const identityIds=new Set(registry.entries.map(entry=>entry.identity_id));
 const remaining=new Set(identityIds);
 if(graph.nodes.length!==identityIds.size||graph.nodes.some(node=>!remaining.delete(node.identity_id))||remaining.size!==0) throw new Error("Semantic graph nodes do not exactly match persistent identities.");
 if(graph.edges.some(edge=>!identityIds.has(edge.from_identity_id)||!identityIds.has(edge.to_identity_id))) throw new Error("Semantic graph edge references an unknown persistent identity.");
 return graph;
}
export async function loadLocalConnectors(manifest:MapAssetManifest,registry:WorldIdentityRegistry):Promise<PreviewConnectorLayer> {
 const asset=manifest.assets.connectors;
 if(!asset) throw new Error("Local map package does not include spatial connector points.");
 if(asset.compression!=="gzip"||!Number.isSafeInteger(asset.uncompressed_bytes)||typeof asset.uncompressed_sha256!=="string") throw new Error("Connector layer compression/integrity metadata is invalid.");
 const compressed=await fetchVerified(asset,"connector layer");
 const buffer=compressed.buffer.slice(compressed.byteOffset,compressed.byteOffset+compressed.byteLength) as ArrayBuffer;
 const raw=new Uint8Array(await new Response(new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
 if(raw.byteLength!==asset.uncompressed_bytes||await sha256(raw)!==asset.uncompressed_sha256) throw new Error("Connector layer decompression integrity check failed.");
 const layer=parseJson<PreviewConnectorLayer>(raw,"connector layer");
 if(layer.type!=="STLPreviewConnectorLayer"||layer.schema_version!=="0.1.0"||layer.source.release!==registry.release_id) throw new Error("Connector layer does not match the local identity registry.");
 const bindings=new Map(registry.feature_bindings.filter(binding=>binding.feature_id.startsWith("connector:")).map(binding=>[binding.feature_id.slice("connector:".length),binding.identity_id]));
 const seen=new Set<string>();
 if(layer.feature_count!==layer.features.length) throw new Error("Connector layer feature count is inconsistent.");
 for(const feature of layer.features) {
  if(seen.has(feature.id)||bindings.get(feature.id)!==feature.identity_id) throw new Error("Connector layer has duplicate IDs or mismatched persistent identities.");
  seen.add(feature.id);
  if(feature.position_status==="consistent_source_references") {
   const point=feature.geometry?.coordinates;
   if(feature.geometry?.type!=="Point"||!point||point.length!==2||point.some(value=>!Number.isFinite(value))) throw new Error("Consistent connector is missing finite point coordinates.");
  } else if(feature.position_status==="quarantined_reference_spread") {
   if(feature.geometry!==null) throw new Error("Quarantined connector must not expose point geometry.");
  } else throw new Error("Connector layer has an unsupported position status.");
 }
 if(seen.size!==bindings.size) throw new Error("Connector layer does not cover all persistent connector identities.");
 return layer;
}
export async function loadLocalMapAssets():Promise<LocalMapAssets> {
 const response=await fetch("./data/map-manifest.json",{cache:"no-cache"});
 if(!response.ok) throw new Error("Local map manifest request failed: HTTP "+response.status);
 const manifest=await response.json() as MapAssetManifest;
 if(manifest.type!=="STLMapAssetManifest"||manifest.schema_version!=="1.0.0"||!manifest.assets) throw new Error("Unsupported local STL map manifest.");
 const [bb,rb,hb,compressed]=await Promise.all([fetchVerified(manifest.assets.buildings,"buildings"),fetchVerified(manifest.assets.roads,"roads"),fetchVerified(manifest.assets.terrain_header,"terrain header"),fetchVerified(manifest.assets.terrain_data,"terrain data")]);
 const identityAsset=manifest.assets.identities;
 const ib=identityAsset?await fetchVerified(identityAsset,"persistent identities"):undefined;
 let identityRaw=ib;
 if(ib&&identityAsset?.compression==="gzip"){
  const buffer=ib.buffer.slice(ib.byteOffset,ib.byteOffset+ib.byteLength) as ArrayBuffer;
  const raw=await new Response(new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
  identityRaw=new Uint8Array(raw);
  if(identityRaw.byteLength!==identityAsset.uncompressed_bytes||await sha256(identityRaw)!==identityAsset.uncompressed_sha256) throw new Error("Persistent identity registry decompression integrity check failed.");
 }
 const identityRegistry=identityRaw?parseJson<WorldIdentityRegistry>(identityRaw,"persistent identity registry"):undefined;
 if(identityRegistry&&(identityRegistry.type!=="STLWorldIdentityRegistry"||!["1.1.0","1.2.0"].includes(identityRegistry.schema_version)||identityRegistry.release_id!==String((manifest.source_snapshots.buildings as {release?:string}).release||""))) throw new Error("Unsupported or mismatched local identity registry.");
 const buildings=parseJson<PreviewBuildingLayer>(bb,"building layer");
 const roads=parseJson<PreviewRoadLayer>(rb,"road layer");
 const header=parseJson<PreviewTerrainHeader & {data_file?:string;data_gzip_sha256?:string}>(hb,"terrain header");
 if(header.type!=="STLPreviewTerrainGrid"||header.data_file!==manifest.assets.terrain_data.file||header.data_gzip_sha256!==manifest.assets.terrain_data.sha256) throw new Error("Terrain header does not match its manifest data asset.");
 const buffer=compressed.buffer.slice(compressed.byteOffset,compressed.byteOffset+compressed.byteLength) as ArrayBuffer;
 const stream=new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip"));
 const raw=await new Response(stream).arrayBuffer();
 if(raw.byteLength!==header.data_bytes||await sha256(new Uint8Array(raw))!==header.data_sha256) throw new Error("Terrain decompressed checksum or byte count mismatch.");
 if(raw.byteLength%Float32Array.BYTES_PER_ELEMENT!==0) throw new Error("Terrain data is not aligned to float32 samples.");
 if(identityRegistry){const connectorIds=new Set(identityRegistry.schema_version==="1.2.0"?roads.features.flatMap(f=>f.connectors?.map(c=>c.connector_id)??[]):[]);
 const expectedBindings=new Set([...buildings.features.map(f=>"building:"+f.id),...roads.features.map(f=>"road:"+f.id),...[...connectorIds].map(id=>"connector:"+id)]);if(identityRegistry.feature_bindings.length!==expectedBindings.size||identityRegistry.feature_bindings.some(b=>!expectedBindings.delete(b.feature_id))||expectedBindings.size!==0) throw new Error("Local identity bindings do not match the loaded map features.");}
 const identityIndex=identityRegistry?createWorldIdentityIndex(identityRegistry):undefined;
 return {manifest,buildings,roads,terrainHeader:header,terrainElevations:new Float32Array(raw),...(identityRegistry?{identityRegistry}:{}),...(identityIndex?{identityIndex}:{}),loadSemanticGraph:()=>{if(!identityRegistry)throw new Error("Semantic graph requires a persistent identity registry.");return loadLocalSemanticGraph(manifest,identityRegistry);},loadConnectors:()=>{if(!identityRegistry)throw new Error("Connector geometry requires a persistent identity registry.");return loadLocalConnectors(manifest,identityRegistry);},loadRoadNetwork:async()=>{if(!identityRegistry)throw new Error("Road network requires a persistent identity registry.");const [graph,connectors]=await Promise.all([loadLocalSemanticGraph(manifest,identityRegistry),loadLocalConnectors(manifest,identityRegistry)]);return createRoadNetworkIndex(graph,connectors,identityRegistry);}};
}
