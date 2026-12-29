import { BufferGeometry, Float32BufferAttribute, Group, Mesh, MeshStandardMaterial } from "three";
import type { TerrainHeightSampler } from "./terrainPreview";

export interface PreviewRoadFeature {
  id: string;
  geometry: { type: "LineString"; coordinates: number[][] } | { type: "MultiLineString"; coordinates: number[][][] };
  name?: string | null;
  road_class: string;
  width?: string | null;
  lanes?: string | null;
  surface?: string | null;
  bridge?: string | null;
  tunnel?: string | null;
  layer?: string | null;
  connectors?: Array<{ connector_id: string; at: number }>;
}
export interface PreviewRoadJunction {
  id: string;
  position_local_m: [number, number];
  radius_m: number;
  road_class: string;
  source_node_id: number;
  connecting_way_count: number;
}
export interface PreviewRoadLayer {
  type: "STLPreviewRoadLayer";
  schema_version: string;
  feature_count: number;
  features: PreviewRoadFeature[];
  junctions?: PreviewRoadJunction[];
}
export interface RoadPreviewResult {
  group: Group;
  roadCount: number;
  pathCount: number;
  classCounts: Record<string, number>;
  skippedEdgeCount: number;
}

const MAX_DRAPED_SEGMENT_LENGTH_M = 6;
const ROAD_SURFACE_CLEARANCE_M = 0.3;
const MAX_MITER_MULTIPLIER = 2.5;

const STYLES: Record<string, { width: number; color: number }> = {
  motorway: { width: 10, color: 0xb7a18b }, motorway_link: { width: 6.5, color: 0xb7a18b },
  trunk: { width: 8, color: 0xb7a18b }, trunk_link: { width: 6, color: 0xb7a18b },
  primary: { width: 7, color: 0xb4a18e }, primary_link: { width: 5.5, color: 0xb4a18e },
  secondary: { width: 6, color: 0xaaa39a }, secondary_link: { width: 4.8, color: 0xaaa39a },
  tertiary: { width: 5, color: 0x9caaa6 }, tertiary_link: { width: 4.2, color: 0x9caaa6 },
  residential: { width: 4, color: 0x899a98 }, living_street: { width: 3.5, color: 0x899a98 },
  unclassified: { width: 3.5, color: 0x899a98 }, road: { width: 3.5, color: 0x899a98 },
  service: { width: 2.8, color: 0x758986 }, services: { width: 2.5, color: 0x758986 },
  pedestrian: { width: 3, color: 0x9caa9c }, footway: { width: 1.8, color: 0x7e9b89 },
  cycleway: { width: 2, color: 0x7e9b89 }, path: { width: 1.6, color: 0x7e9b89 },
  bridleway: { width: 2, color: 0x7e9b89 }, track: { width: 2.2, color: 0x7e9b89 },
  steps: { width: 1.8, color: 0x7e9b89 }, corridor: { width: 1.8, color: 0x7e9b89 },
  platform: { width: 2.5, color: 0x9caa9c }, elevator: { width: 1.5, color: 0x9caa9c },
  trailhead: { width: 1.5, color: 0x7e9b89 }, construction: { width: 4, color: 0x817a6f },
  proposed: { width: 3.5, color: 0x817a6f }, driveway: { width: 2.5, color: 0x758986 },
  parking_aisle: { width: 2.5, color: 0x758986 }, unknown: { width: 3, color: 0x899a98 },
};

function roadWidth(feature: PreviewRoadFeature, fallback: number): number {
  if (typeof feature.width === "string") {
    const match = feature.width.trim().match(/^(\d+(?:\.\d+)?)\s*(m|metres?|meters?|ft|feet|')?$/i);
    if (match) {
      const raw = Number(match[1]);
      const metres = /^(ft|feet|')$/i.test(match[2] ?? "") ? raw * 0.3048 : raw;
      if (Number.isFinite(metres) && metres >= 0.5 && metres <= 40) return metres;
    }
  }
  if (typeof feature.lanes === "string") {
    const match = feature.lanes.trim().match(/^(\d+(?:\.\d+)?)/);
    if (match) {
      const lanes = Number(match[1]);
      if (Number.isFinite(lanes) && lanes >= 1 && lanes <= 12) return lanes * 3.2;
    }
  }
  return fallback;
}
function finite(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) throw new Error(`Road preview ${label} must be finite.`);
  return value;
}
function pathsOf(feature: PreviewRoadFeature): number[][][] {
  if (feature.geometry.type === "LineString") return [feature.geometry.coordinates];
  if (feature.geometry.type === "MultiLineString") return feature.geometry.coordinates;
  throw new Error(`Road ${feature.id} has unsupported geometry.`);
}

interface RibbonPoint { east: number; north: number; offsetEast: number; offsetNorth: number; }

function drapedPath(path: number[][], halfWidth: number): RibbonPoint[] {
  const source: Array<{ east: number; north: number }> = [];
  for (let index = 0; index < path.length - 1; index += 1) {
    const start = path[index], end = path[index + 1];
    const x1 = finite(start[0], "easting"), n1 = finite(start[1], "northing");
    const x2 = finite(end[0], "easting"), n2 = finite(end[1], "northing");
    const dx = x2 - x1, dn = n2 - n1, length = Math.hypot(dx, dn);
    if (length < 0.001) continue;
    const subdivisions = Math.max(1, Math.ceil(length / MAX_DRAPED_SEGMENT_LENGTH_M));
    if (source.length === 0) source.push({ east: x1, north: n1 });
    for (let step = 1; step <= subdivisions; step += 1) {
      const t = step / subdivisions;
      source.push({ east: x1 + dx * t, north: n1 + dn * t });
    }
  }
  if (source.length < 2) return [];
  return source.map((point, index) => {
    const previous = source[Math.max(0, index - 1)];
    const next = source[Math.min(source.length - 1, index + 1)];
    const prevLength = Math.hypot(point.east - previous.east, point.north - previous.north) || 1;
    const nextLength = Math.hypot(next.east - point.east, next.north - point.north) || 1;
    const prevNormal = { east: (point.north - previous.north) / prevLength, north: -(point.east - previous.east) / prevLength };
    const nextNormal = { east: (next.north - point.north) / nextLength, north: -(next.east - point.east) / nextLength };
    if (index === 0) return { ...point, offsetEast: nextNormal.east * halfWidth, offsetNorth: nextNormal.north * halfWidth };
    if (index === source.length - 1) return { ...point, offsetEast: prevNormal.east * halfWidth, offsetNorth: prevNormal.north * halfWidth };
    let miterEast = prevNormal.east + nextNormal.east;
    let miterNorth = prevNormal.north + nextNormal.north;
    const miterLength = Math.hypot(miterEast, miterNorth);
    if (miterLength < 1e-6) return { ...point, offsetEast: nextNormal.east * halfWidth, offsetNorth: nextNormal.north * halfWidth };
    miterEast /= miterLength; miterNorth /= miterLength;
    const denominator = miterEast * nextNormal.east + miterNorth * nextNormal.north;
    const scale = Math.min(halfWidth / Math.max(0.2, denominator), halfWidth * MAX_MITER_MULTIPLIER);
    return { ...point, offsetEast: miterEast * scale, offsetNorth: miterNorth * scale };
  });
}

export function createRoadPreview(layer: PreviewRoadLayer, baseY = -8.5, terrainHeightAt?: TerrainHeightSampler): RoadPreviewResult {
  if (layer.type !== "STLPreviewRoadLayer" || !Array.isArray(layer.features)) throw new Error("Unsupported downtown road preview layer.");
  if (!Number.isFinite(baseY)) throw new Error("Road preview base elevation must be finite.");
  const group = new Group();
  group.name = "road-preview";
  const seen = new Set<string>();
  const batches = new Map<string, { positions: number[]; indices: number[] }>();
  const classCounts: Record<string, number> = {};
  const junctionBatches = new Map<string, { positions: number[]; indices: number[] }>();
  let roadCount = 0, pathCount = 0, skippedEdgeCount = 0;
  const safeTerrainSample = (east: number, north: number): number | null => {
    if (!terrainHeightAt) return 0;
    try { return terrainHeightAt(east, north); }
    catch (error) { if (error instanceof Error && error.message.includes("outside the preview grid")) return null; throw error; }
  };

  for (const feature of layer.features) {
    if (!feature || typeof feature.id !== "string" || !feature.id || seen.has(feature.id)) {
      throw new Error("Road preview feature IDs must be non-empty and unique.");
    }
    seen.add(feature.id);
    const roadClass = typeof feature.road_class === "string" && feature.road_class ? feature.road_class : "unknown";
    const style = STYLES[roadClass] ?? STYLES.unknown;
    const batch = batches.get(roadClass) ?? { positions: [], indices: [] };
    batches.set(roadClass, batch);
    classCounts[roadClass] = (classCounts[roadClass] ?? 0) + 1;
    roadCount += 1;
    const halfWidth = roadWidth(feature, style.width) * 0.5;
    for (const path of pathsOf(feature)) {
      if (!Array.isArray(path) || path.length < 2) throw new Error(`Road ${feature.id} centerline must contain at least two points.`);
      pathCount += 1;
      const points = drapedPath(path, halfWidth);
      if (points.length < 2) continue;
      const samples = points.map(point => {
        const leftEast = point.east + point.offsetEast;
        const leftNorth = point.north + point.offsetNorth;
        const rightEast = point.east - point.offsetEast;
        const rightNorth = point.north - point.offsetNorth;
        const leftHeight = safeTerrainSample(leftEast, leftNorth);
        const rightHeight = safeTerrainSample(rightEast, rightNorth);
        return { leftEast, leftNorth, rightEast, rightNorth, leftHeight, rightHeight };
      });
      for (let index = 0; index < samples.length - 1; index += 1) {
        const a = samples[index], b = samples[index + 1];
        if (a.leftHeight === null || a.rightHeight === null || b.leftHeight === null || b.rightHeight === null) {
          skippedEdgeCount += 1;
          continue;
        }
        const base = batch.positions.length / 3;
        batch.positions.push(
          a.leftEast, baseY + a.leftHeight + ROAD_SURFACE_CLEARANCE_M, -a.leftNorth,
          a.rightEast, baseY + a.rightHeight + ROAD_SURFACE_CLEARANCE_M, -a.rightNorth,
          b.leftEast, baseY + b.leftHeight + ROAD_SURFACE_CLEARANCE_M, -b.leftNorth,
          b.rightEast, baseY + b.rightHeight + ROAD_SURFACE_CLEARANCE_M, -b.rightNorth,
        );
        batch.indices.push(base, base + 2, base + 1, base + 2, base + 3, base + 1);
      }
    }
  }

  for (const junction of layer.junctions ?? []) {
    if (!junction || typeof junction.id !== "string" || !junction.id
        || !Array.isArray(junction.position_local_m) || junction.position_local_m.length !== 2
        || !Number.isFinite(junction.position_local_m[0]) || !Number.isFinite(junction.position_local_m[1])
        || !Number.isFinite(junction.radius_m) || junction.radius_m < 1 || junction.radius_m > 40
        || !Number.isSafeInteger(junction.source_node_id) || !Number.isSafeInteger(junction.connecting_way_count)
        || junction.connecting_way_count < 2) {
      throw new Error("Road junction metadata is invalid.");
    }
    // Legacy source packages may still contain two-way caps; never render them.
    if (junction.connecting_way_count < 3) continue;
    const roadClass = STYLES[junction.road_class] ? junction.road_class : "unknown";
    const batch = junctionBatches.get(roadClass) ?? { positions: [], indices: [] };
    junctionBatches.set(roadClass, batch);
    const [east, north] = junction.position_local_m;
    const centerHeight = safeTerrainSample(east, north);
    if (centerHeight === null) continue;
    const segments = 16;
    const base = batch.positions.length / 3;
    batch.positions.push(east, baseY + centerHeight + ROAD_SURFACE_CLEARANCE_M + 0.015, -north);
    let valid = true;
    for (let step = 0; step < segments; step += 1) {
      const angle = (step / segments) * Math.PI * 2;
      const ringEast = east + Math.cos(angle) * junction.radius_m;
      const ringNorth = north + Math.sin(angle) * junction.radius_m;
      const height = safeTerrainSample(ringEast, ringNorth);
      if (height === null) { valid = false; break; }
      batch.positions.push(ringEast, baseY + height + ROAD_SURFACE_CLEARANCE_M + 0.015, -ringNorth);
    }
    if (!valid) {
      batch.positions.length = base * 3;
      continue;
    }
    for (let step = 0; step < segments; step += 1) {
      const current = base + 1 + step;
      const next = base + 1 + ((step + 1) % segments);
      batch.indices.push(base, current, next);
    }
  }

  for (const [roadClass, batch] of batches) {
    if (batch.indices.length === 0) continue;
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(batch.positions, 3));
    geometry.setIndex(batch.indices);
    geometry.computeVertexNormals(); geometry.computeBoundingBox(); geometry.computeBoundingSphere();
    const style = STYLES[roadClass] ?? STYLES.unknown;
    const material = new MeshStandardMaterial({
      color: style.color,
      roughness: 0.94,
      metalness: 0,
      polygonOffset: true,
      polygonOffsetFactor: -1,
      polygonOffsetUnits: -1,
    });
    const mesh = new Mesh(geometry, material);
    mesh.name = `road-class-${roadClass}`;
    mesh.renderOrder = Object.keys(STYLES).indexOf(roadClass) + 1;
    group.add(mesh);
  }
  for (const [roadClass, batch] of junctionBatches) {
    if (batch.indices.length === 0) continue;
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(batch.positions, 3));
    geometry.setIndex(batch.indices);
    geometry.computeVertexNormals(); geometry.computeBoundingBox(); geometry.computeBoundingSphere();
    const style = STYLES[roadClass] ?? STYLES.unknown;
    const material = new MeshStandardMaterial({
      color: style.color, roughness: 0.94, metalness: 0,
      polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
    });
    const mesh = new Mesh(geometry, material);
    mesh.name = `road-junctions-${roadClass}`;
    mesh.renderOrder = 100;
    group.add(mesh);
  }
  return { group, roadCount, pathCount, classCounts, skippedEdgeCount };
}
