import {
  BufferAttribute, BufferGeometry, Camera, Group, Material,
  Mesh, MeshStandardMaterial, Object3D, Vector3,
} from "three";
import type { TerrainHeightSampler } from "./terrainPreview";

interface BridgeAsset {
  file: string;
  sha256: string;
  bytes: number;
  uncompressed_sha256: string;
  uncompressed_bytes: number;
  compression: "gzip";
}
interface BridgeRecord {
  id: string;
  source_way_id: string;
  classification: "explicit_osm_bridge" | "inferred_water_crossing";
  confidence: "source_tagged" | "geometric_candidate";
  highway: string | null;
  geometry: {
    type: "LineString" | "MultiLineString";
    coordinates: number[][] | number[][][];
  };
  length_m: number;
  renderable?: boolean;
  render_reason?: string;
  render_width_m?: number;
  render_geometry?: {
    type: "LineString" | "MultiLineString";
    coordinates: number[][] | number[][][];
  };
  render_component_way_ids?: string[];
}
interface BridgeManifest {
  type: "STLCitywideBridgeInventory";
  schema_version: "1.0.0";
  coordinate_reference: { projected: "EPSG:6344"; units: "metres"; axis_order: ["east", "north"] };
  preview_frame: { status: string; anchor_projected_m: [number, number] };
  source: { provider: "OpenStreetMap contributors"; license: "ODbL-1.0" };
  asset: BridgeAsset;
  summary: { bridge_record_count: number; explicit_osm_bridge_count: number; inferred_water_crossing_count: number };
}
const BASE_URL = "./data/citywide-bridge-inventory/";
const UPDATE_INTERVAL_MS = 250;
const MAX_RESIDENT_BRIDGES = 32;
const MAX_STREAM_DISTANCE_M = 1900;
const MAX_RECORDS = 5000;

async function digest(bytes: Uint8Array): Promise<string> {
  const view = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const result = await crypto.subtle.digest("SHA-256", view);
  return Array.from(new Uint8Array(result), value => value.toString(16).padStart(2, "0")).join("");
}
function validateAsset(asset: BridgeAsset): string {
  if (!asset || typeof asset.file !== "string" || asset.file !== "bridge-inventory.jsonl.gz"
      || !Number.isSafeInteger(asset.bytes) || asset.bytes <= 0
      || !Number.isSafeInteger(asset.uncompressed_bytes) || asset.uncompressed_bytes <= 0
      || !/^[0-9a-f]{64}$/.test(asset.sha256)
      || !/^[0-9a-f]{64}$/.test(asset.uncompressed_sha256)
      || asset.compression !== "gzip") {
    throw new Error("Citywide bridge inventory has invalid asset integrity metadata.");
  }
  return BASE_URL + asset.file + "?sha256=" + asset.sha256;
}
export async function loadCitywideBridgeInventory(): Promise<{ manifest: BridgeManifest; records: BridgeRecord[] }> {
  const response = await fetch(BASE_URL + "manifest.json", { cache: "no-cache" });
  if (!response.ok) throw new Error("Citywide bridge manifest request failed: HTTP " + response.status);
  const manifest = await response.json() as BridgeManifest;
  if (manifest.type !== "STLCitywideBridgeInventory" || manifest.schema_version !== "1.0.0"
      || manifest.coordinate_reference?.projected !== "EPSG:6344"
      || manifest.coordinate_reference?.axis_order?.[0] !== "east"
      || manifest.coordinate_reference?.axis_order?.[1] !== "north"
      || manifest.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
      || !Array.isArray(manifest.preview_frame.anchor_projected_m)
      || manifest.preview_frame.anchor_projected_m.length !== 2
      || manifest.preview_frame.anchor_projected_m.some(value => !Number.isFinite(value))
      || manifest.source?.provider !== "OpenStreetMap contributors"
      || manifest.source?.license !== "ODbL-1.0"
      || !Number.isSafeInteger(manifest.summary?.bridge_record_count)
      || manifest.summary.bridge_record_count <= 0
      || manifest.summary.bridge_record_count > MAX_RECORDS
      || !Number.isSafeInteger(manifest.summary.explicit_osm_bridge_count)
      || !Number.isSafeInteger(manifest.summary.inferred_water_crossing_count)
      || manifest.summary.explicit_osm_bridge_count + manifest.summary.inferred_water_crossing_count !== manifest.summary.bridge_record_count) {
    throw new Error("Unsupported or inconsistent citywide bridge inventory manifest.");
  }
  const assetUrl = validateAsset(manifest.asset);
  const assetResponse = await fetch(assetUrl, { cache: "force-cache" });
  if (!assetResponse.ok) throw new Error("Citywide bridge inventory request failed: HTTP " + assetResponse.status);
  const compressed = new Uint8Array(await assetResponse.arrayBuffer());
  if (compressed.byteLength !== manifest.asset.bytes || await digest(compressed) !== manifest.asset.sha256) {
    throw new Error("Citywide bridge inventory compressed checksum mismatch.");
  }
  const view = compressed.buffer.slice(compressed.byteOffset, compressed.byteOffset + compressed.byteLength) as ArrayBuffer;
  const raw = new Uint8Array(await new Response(new Blob([view]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
  if (raw.byteLength !== manifest.asset.uncompressed_bytes || await digest(raw) !== manifest.asset.uncompressed_sha256) {
    throw new Error("Citywide bridge inventory decompressed checksum mismatch.");
  }
  const records = new TextDecoder().decode(raw).split("\n").filter(Boolean).map(line => JSON.parse(line) as BridgeRecord);
  if (records.length !== manifest.summary.bridge_record_count) throw new Error("Citywide bridge inventory count mismatch.");
  const ids = new Set<string>();
  for (const record of records) {
    if (!record || typeof record.id !== "string" || ids.has(record.id)
        || typeof record.source_way_id !== "string" || !record.source_way_id.startsWith("osm:way:")
        || !["explicit_osm_bridge", "inferred_water_crossing"].includes(record.classification)
        || !["source_tagged", "geometric_candidate"].includes(record.confidence)
        || !record.geometry || !["LineString", "MultiLineString"].includes(record.geometry.type)
        || !Number.isFinite(record.length_m) || record.length_m <= 0) {
      throw new Error("Citywide bridge inventory contains an invalid record.");
    }
    ids.add(record.id);
    const lines = record.geometry.type === "LineString" ? [record.geometry.coordinates as number[][]] : record.geometry.coordinates as number[][][];
    if (!lines.length || lines.some(line => line.length < 2 || line.some(point => point.length < 2 || !Number.isFinite(point[0]) || !Number.isFinite(point[1])))) {
      throw new Error("Citywide bridge inventory contains invalid line coordinates.");
    }
  }
  return { manifest, records };
}

export function bridgeRoadWidth(highway: string | null): number {
  switch (highway) {
    case "motorway": case "motorway_link": return 11.5;
    case "trunk": case "trunk_link": return 10;
    case "primary": case "primary_link": return 9;
    case "secondary": case "secondary_link": return 8;
    case "tertiary": case "tertiary_link": return 7;
    case "residential": case "unclassified": case "road": return 6;
    case "service": case "living_street": return 4.5;
    case "track": return 3.5;
    case "cycleway": return 2.5;
    case "footway": case "path": return 2.0;
    case "bridleway": return 2.5;
    case "pedestrian": return 3.0;
    case "steps": return 1.5;
    default: return 4.0;
  }
}
export function requiredBridgeRise(
  startY: number,
  endY: number,
  totalLength: number,
  clearanceSamples: Array<{ distance: number; elevation: number; clearance?: number }>,
  clearance = 0.75,
): number {
  let rise = Math.max(1.35, totalLength * 0.018);
  if (totalLength <= 0) return rise;
  for (const sample of clearanceSamples) {
    const t = Math.max(0, Math.min(1, sample.distance / totalLength));
    const envelope = 4 * t * (1 - t);
    const linearY = startY + (endY - startY) * t;
    const requiredY = sample.elevation + (sample.clearance ?? clearance);
    if (envelope > 1e-5) rise = Math.max(rise, (requiredY - linearY) / envelope);
    else if (requiredY > linearY) rise = Math.max(rise, requiredY - linearY + 1.35);
  }
  return rise;
}
function lineParts(record: BridgeRecord): number[][][] {
  const geometry = record.render_geometry ?? record.geometry;
  return geometry.type === "LineString"
    ? [geometry.coordinates as number[][]]
    : geometry.coordinates as number[][][];
}
function appendOrientedBox(positions: number[], indices: number[], center: Vector3, direction: Vector3, normal: Vector3, length: number, height: number, depth: number): void {
  const x=direction.clone().normalize().multiplyScalar(length/2), y=new Vector3(0,height/2,0), z=normal.clone().normalize().multiplyScalar(depth/2);
  const corners=[center.clone().sub(x).sub(y).sub(z),center.clone().add(x).sub(y).sub(z),center.clone().add(x).add(y).sub(z),center.clone().sub(x).add(y).sub(z),center.clone().sub(x).sub(y).add(z),center.clone().add(x).sub(y).add(z),center.clone().add(x).add(y).add(z),center.clone().sub(x).add(y).add(z)];
  const b=positions.length/3; for(const p of corners)positions.push(p.x,p.y,p.z);
  indices.push(b,b+2,b+1,b,b+3,b+2,b+4,b+5,b+6,b+4,b+6,b+7,b,b+1,b+5,b,b+5,b+4,b+1,b+2,b+6,b+1,b+6,b+5,b+2,b+3,b+7,b+2,b+7,b+6,b+3,b,b+4,b+3,b+4,b+7);
}
function createBatchedBoxMesh(positions:number[],indices:number[],material:MeshStandardMaterial,name:string):Mesh|null{
  if(!positions.length)return null;
  const geometry=new BufferGeometry();geometry.setAttribute("position",new BufferAttribute(new Float32Array(positions),3));geometry.setIndex(indices);geometry.computeVertexNormals();geometry.computeBoundingSphere();
  const mesh=new Mesh(geometry,material);mesh.name=name;mesh.frustumCulled=true;return mesh;
}
function buildBridge(
  record: BridgeRecord,
  baseY: number,
  terrain: TerrainHeightSampler,
  waterHeightAt: (east: number, north: number) => number | null,
): Group | null {
  const group = new Group();
  group.name = "beam-bridge-" + record.id;
  group.userData.bridgeId = record.id;
  group.userData.sourceWayId = record.source_way_id;
  group.userData.confidence = record.confidence;
  group.userData.classification = record.classification;
  const width = Number.isFinite(record.render_width_m) && (record.render_width_m ?? 0) > 0
    ? record.render_width_m as number
    : bridgeRoadWidth(record.highway);
  const deckMaterial = new MeshStandardMaterial({ color: 0x454849, roughness: 0.9, metalness: 0.05 });
  const beamMaterial = new MeshStandardMaterial({ color: 0x62696b, roughness: 0.72, metalness: 0.28 });
  const railMaterial = new MeshStandardMaterial({ color: 0x9ba5a5, roughness: 0.55, metalness: 0.5 });
  const beamPositions:number[]=[],beamIndices:number[]=[],railPositions:number[]=[],railIndices:number[]=[];
  let partCount = 0;
  for (const coordinates of lineParts(record)) {
    const sourcePoints = coordinates.map(point => new Vector3(point[0], 0, -point[1]));
    if (sourcePoints.length < 2) continue;
    const points: Vector3[] = [sourcePoints[0].clone()];
    for (let i = 1; i < sourcePoints.length; i += 1) {
      const start = sourcePoints[i - 1], end = sourcePoints[i];
      const distance = start.distanceTo(end);
      const steps = Math.max(1, Math.ceil(distance / 1));
      for (let step = 1; step <= steps; step += 1) points.push(start.clone().lerp(end, step / steps));
    }
    const lengths: number[] = [0];
    for (let i = 1; i < points.length; i += 1) lengths.push(lengths[i - 1] + points[i].distanceTo(points[i - 1]));
    const total = lengths[lengths.length - 1];
    if (total < 2) continue;
    const startTerrain = terrain(points[0].x, -points[0].z);
    const endTerrain = terrain(points[points.length - 1].x, -points[points.length - 1].z);
    if (startTerrain === null || endTerrain === null || !Number.isFinite(startTerrain) || !Number.isFinite(endTerrain)) continue;
    const startWaterY = waterHeightAt(points[0].x, -points[0].z);
    const endWaterY = waterHeightAt(points[points.length - 1].x, -points[points.length - 1].z);
    // Even an imperfect source endpoint must never leave the deck below water.
    const startY = Math.max(baseY + startTerrain + 0.34, startWaterY === null ? -Infinity : startWaterY + 0.75);
    const endY = Math.max(baseY + endTerrain + 0.34, endWaterY === null ? -Infinity : endWaterY + 0.75);
    // Size the parabolic camber against every sampled water surface crossed by
    // the span. Endpoint terrain alone is not sufficient to establish clearance.
    const clearanceSamples: Array<{ distance: number; elevation: number; clearance: number }> = [];
    for (let i = 1; i < points.length - 1; i += 1) {
      const terrainY = terrain(points[i].x, -points[i].z);
      if (terrainY !== null && Number.isFinite(terrainY)) {
        clearanceSamples.push({ distance: lengths[i], elevation: baseY + terrainY, clearance: 0.4 });
      }
      const waterY = waterHeightAt(points[i].x, -points[i].z);
      if (waterY !== null && Number.isFinite(waterY)) {
        clearanceSamples.push({ distance: lengths[i], elevation: waterY, clearance: 0.75 });
      }
    }
    const rise = requiredBridgeRise(startY, endY, total, clearanceSamples, 0.75);
    const sampleY = (distance: number): number => {
      const t = distance / total;
      return startY + (endY - startY) * t + rise * 4 * t * (1 - t);
    };
    const left: Vector3[] = [];
    const right: Vector3[] = [];
    for (let i = 0; i < points.length; i += 1) {
      const before = points[Math.max(0, i - 1)];
      const after = points[Math.min(points.length - 1, i + 1)];
      const tangent = after.clone().sub(before).setY(0).normalize();
      if (tangent.lengthSq() < 1e-8) continue;
      const normal = new Vector3(-tangent.z, 0, tangent.x);
      const center = points[i].clone();
      center.y = sampleY(lengths[i]);
      left.push(center.clone().addScaledVector(normal, width / 2));
      right.push(center.clone().addScaledVector(normal, -width / 2));
    }
    if (left.length < 2 || right.length !== left.length) continue;
    const vertices: number[] = [];
    const indices: number[] = [];
    for (let i = 0; i < left.length; i += 1) vertices.push(left[i].x, left[i].y, left[i].z, right[i].x, right[i].y, right[i].z);
    for (let i = 0; i < left.length - 1; i += 1) {
      const a = i * 2;
      indices.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
    }
    const deckGeometry = new BufferGeometry();
    deckGeometry.setAttribute("position", new BufferAttribute(new Float32Array(vertices), 3));
    deckGeometry.setIndex(indices);
    deckGeometry.computeVertexNormals();
    deckGeometry.computeBoundingSphere();
    const deck = new Mesh(deckGeometry, deckMaterial);
    deck.name = "bridge-road-deck";
    deck.frustumCulled = true;
    group.add(deck);
    for (let i = 0; i < points.length - 1; i += 1) {
      const segment = points[i + 1].clone().sub(points[i]);
      const segmentLength = segment.length();
      if (segmentLength < 0.1) continue;
      const midpoint = points[i].clone().add(points[i + 1]).multiplyScalar(0.5);
      midpoint.y = (sampleY(lengths[i]) + sampleY(lengths[i + 1])) * 0.5 - 0.52;
      const direction = segment.clone().normalize();
      const normal = new Vector3(-direction.z, 0, direction.x);
      appendOrientedBox(beamPositions,beamIndices,midpoint.clone().addScaledVector(normal,-width*0.38),direction,normal,segmentLength+0.12,0.72,0.34);
      appendOrientedBox(beamPositions,beamIndices,midpoint.clone().addScaledVector(normal,width*0.38),direction,normal,segmentLength+0.12,0.72,0.34);
      const railCenter=midpoint.clone();railCenter.y=(sampleY(lengths[i])+sampleY(lengths[i+1]))*0.5+0.88;
      appendOrientedBox(railPositions,railIndices,railCenter.clone().addScaledVector(normal,-width*0.48),direction,normal,segmentLength+0.12,0.14,0.14);
      appendOrientedBox(railPositions,railIndices,railCenter.clone().addScaledVector(normal,width*0.48),direction,normal,segmentLength+0.12,0.14,0.14);
    }
    partCount += 1;
  }
  if (!partCount) {
    deckMaterial.dispose();
    beamMaterial.dispose();
    railMaterial.dispose();
    return null;
  }
  const beams=createBatchedBoxMesh(beamPositions,beamIndices,beamMaterial,"bridge-longitudinal-beams");
  const rails=createBatchedBoxMesh(railPositions,railIndices,railMaterial,"bridge-safety-rails");
  if(beams)group.add(beams); if(rails)group.add(rails);
  return group;
}
function disposeGroup(group: Group): void {
  group.traverse(object => {
    const item = object as Object3D & { geometry?: BufferGeometry; material?: Material | Material[] };
    item.geometry?.dispose();
    if (item.material) (Array.isArray(item.material) ? item.material : [item.material]).forEach(material => material.dispose());
  });
}
export interface CitywideBridgeStats {
  residentBridges: number;
  sourceTagged: number;
  inferredCandidates: number;
  skippedTerrain: number;
}
export class CitywideBridgeStreamer {
  private readonly resident = new Map<string, Group>();
  private lastUpdate = -Infinity;
  private lastWaterRevision = -1;
  private appliedWaterRevision = -1;
  private lastWaterChangeAt = 0;
  private skippedTerrain = 0;
  private readonly indexedRecords: Array<{record:BridgeRecord;east:number;north:number}>;
  constructor(
    private readonly scene: Group,
    records: BridgeRecord[],
    private readonly terrain: TerrainHeightSampler,
    private readonly baseY = -8.5,
    private readonly waterHeightAt: (east: number, north: number) => number | null = () => null,
    private readonly getWaterRevision: () => number = () => 0,
  ) {
    this.indexedRecords=records.filter(record=>record.renderable !== false).map(record=>{let east=0,north=0,count=0;for(const line of lineParts(record))for(const point of line){east+=point[0];north+=point[1];count++;}return{record,east:count?east/count:0,north:count?north/count:0};});
  }
  update(camera: Camera, now = performance.now()): void {
    if (now - this.lastUpdate < UPDATE_INTERVAL_MS) return;
    this.lastUpdate = now;
    camera.updateMatrixWorld();
    const waterRevision = this.getWaterRevision();
    if (waterRevision !== this.lastWaterRevision) {
      this.lastWaterRevision = waterRevision;
      this.lastWaterChangeAt = now;
    }
    const waterSettled = now - this.lastWaterChangeAt >= 1000;
    const waterChanged = waterSettled && this.appliedWaterRevision !== this.lastWaterRevision;
    const maxDistanceSq = MAX_STREAM_DISTANCE_M * MAX_STREAM_DISTANCE_M;
    const selected = this.indexedRecords.map(item => {
      const dx=item.east-camera.position.x, dz=-item.north-camera.position.z;
      return {record:item.record,distanceSq:dx*dx+dz*dz};
    }).filter(item => item.distanceSq < maxDistanceSq)
      .sort((a, b) => a.distanceSq - b.distanceSq || a.record.id.localeCompare(b.record.id))
      .slice(0, MAX_RESIDENT_BRIDGES);
    const desired = new Set(selected.map(item => item.record.id));
    for (const [id, group] of this.resident) {
      if (!desired.has(id)) { this.scene.remove(group); disposeGroup(group); this.resident.delete(id); }
    }
    if (waterChanged) {
      for (const [id, group] of this.resident) {
        this.scene.remove(group);
        disposeGroup(group);
        this.resident.delete(id);
      }
      this.appliedWaterRevision = this.lastWaterRevision;
      this.skippedTerrain = 0;
    }
    // Limit expensive bridge construction to four structures per update so a
    // dense cluster cannot monopolize a browser frame.
    if (!waterSettled) return;
    let buildBudget = 4;
    for (const item of selected) {
      if (buildBudget <= 0) break;
      if (this.resident.has(item.record.id)) continue;
      const group = buildBridge(item.record, this.baseY, this.terrain, this.waterHeightAt);
      if (group) { this.scene.add(group); this.resident.set(item.record.id, group); }
      else this.skippedTerrain += 1;
      buildBudget -= 1;
    }
  }
  getStats(): CitywideBridgeStats {
    let sourceTagged = 0;
    let inferredCandidates = 0;
    for (const group of this.resident.values()) {
      if (group.userData.confidence === "source_tagged") sourceTagged += 1;
      else inferredCandidates += 1;
    }
    return { residentBridges: this.resident.size, sourceTagged, inferredCandidates, skippedTerrain: this.skippedTerrain };
  }
  dispose(): void {
    for (const group of this.resident.values()) { this.scene.remove(group); disposeGroup(group); }
    this.resident.clear();
  }
}
