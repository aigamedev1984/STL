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
export interface PreviewRoadLayer {
  type: "STLPreviewRoadLayer";
  schema_version: string;
  feature_count: number;
  features: PreviewRoadFeature[];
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

export function createRoadPreview(layer: PreviewRoadLayer, baseY = -8.5, terrainHeightAt?: TerrainHeightSampler): RoadPreviewResult {
  if (layer.type !== "STLPreviewRoadLayer" || !Array.isArray(layer.features)) throw new Error("Unsupported downtown road preview layer.");
  if (!Number.isFinite(baseY)) throw new Error("Road preview base elevation must be finite.");
  const group = new Group();
  group.name = "road-preview";
  const seen = new Set<string>();
  const batches = new Map<string, { positions: number[]; indices: number[] }>();
  const classCounts: Record<string, number> = {};
  let roadCount = 0, pathCount = 0, skippedEdgeCount = 0;
  const safeTerrainSample = (east:number,north:number):number|null => {
    if (!terrainHeightAt) return 0;
    try { return terrainHeightAt(east,north); }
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
      for (let index = 0; index < path.length - 1; index += 1) {
        const start = path[index], end = path[index + 1];
        const x1 = finite(start[0], "easting"), z1 = -finite(start[1], "northing");
        const x2 = finite(end[0], "easting"), z2 = -finite(end[1], "northing");
        const dx = x2 - x1, dz = z2 - z1, length = Math.hypot(dx, dz);
        if (length < 0.001) continue;
        const ox = (-dz / length) * halfWidth, oz = (dx / length) * halfWidth;
        // Long OSM edges can span several coarse DEM cells. Split only the
        // rendered ribbon, never the source centerline, so its surface can
        // follow the sampled ground rather than bridging across terrain relief.
        const subdivisions = Math.max(1, Math.ceil(length / MAX_DRAPED_SEGMENT_LENGTH_M));
        for (let step = 0; step < subdivisions; step += 1) {
          const t0 = step / subdivisions, t1 = (step + 1) / subdivisions;
          const sx = x1 + dx * t0, sz = z1 + dz * t0;
          const ex = x1 + dx * t1, ez = z1 + dz * t1;
          const eastA = sx + ox, northA = -(sz + oz);
          const eastB = sx - ox, northB = -(sz - oz);
          const eastC = ex + ox, northC = -(ez + oz);
          const eastD = ex - ox, northD = -(ez - oz);
          const heightA = safeTerrainSample(eastA, northA);
          const heightB = safeTerrainSample(eastB, northB);
          const heightC = safeTerrainSample(eastC, northC);
          const heightD = safeTerrainSample(eastD, northD);
          if (heightA === null || heightB === null || heightC === null || heightD === null) {
            skippedEdgeCount += 1;
            continue;
          }
          const base = batch.positions.length / 3;
          const yA = baseY + heightA + ROAD_SURFACE_CLEARANCE_M;
          const yB = baseY + heightB + ROAD_SURFACE_CLEARANCE_M;
          const yC = baseY + heightC + ROAD_SURFACE_CLEARANCE_M;
          const yD = baseY + heightD + ROAD_SURFACE_CLEARANCE_M;
          batch.positions.push(
            eastA,yA,sz + oz, eastB,yB,sz - oz,
            eastC,yC,ez + oz, eastD,yD,ez - oz,
          );
          batch.indices.push(base,base+2,base+1, base+2,base+3,base+1);
        }
      }
    }
  }

  for (const [roadClass, batch] of batches) {
    if (batch.indices.length === 0) continue;
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(batch.positions, 3));
    geometry.setIndex(batch.indices);
    geometry.computeVertexNormals(); geometry.computeBoundingBox(); geometry.computeBoundingSphere();
    const style = STYLES[roadClass] ?? STYLES.unknown;
    const material = new MeshStandardMaterial({ color: style.color, roughness: 0.94, metalness: 0 });
    const mesh = new Mesh(geometry, material);
    mesh.name = `road-class-${roadClass}`;
    group.add(mesh);
  }
  return { group, roadCount, pathCount, classCounts, skippedEdgeCount };
}
