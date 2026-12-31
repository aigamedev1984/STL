import {
  Group, InstancedMesh, Matrix4, MeshStandardMaterial, OctahedronGeometry, Vector3,
} from "three";
import type { PreviewBuildingFeature } from "./buildingPreview";
import type { TerrainHeightSampler } from "./terrainPreview";

export type BuildingMarkerCategory =
  | "residential"
  | "estimated_residential"
  | "commercial"
  | "civic"
  | "industrial"
  | "mixed_use"
  | "commercial_zoned"
  | "industrial_zoned"
  | "mixed_zoned";

export interface BuildingMarkerFeature {
  id: string;
  geometry: PreviewBuildingFeature["geometry"];
  height_m: number | null;
  semantic_class: string;
  building: string | null;
  building_use: string | null;
  business_category?: string | null;
  zoning_primary_category?: string | null;
  zoning_categories?: string[];
}

export interface BuildingCategoryMarkerResult {
  group: Group;
  counts: Record<BuildingMarkerCategory, number>;
}

const MARKER_COLORS: Record<BuildingMarkerCategory, number> = {
  residential: 0x4c9b74,
  estimated_residential: 0xc49a47,
  commercial: 0xd49a3a,
  civic: 0x6d91c9,
  industrial: 0x9a829e,
  mixed_use: 0x2a9d8f,
  commercial_zoned: 0xe7bd65,
  industrial_zoned: 0x6f7380,
  mixed_zoned: 0x7d74b5,
};
const COMMERCIAL_VALUES = new Set([
  "commercial", "retail", "office", "warehouse", "hotel", "restaurant", "parking",
]);
const CIVIC_VALUES = new Set([
  "school", "university", "college", "hospital", "church", "cathedral",
  "government", "civic", "public",
]);
const INDUSTRIAL_VALUES = new Set(["industrial"]);

export function classifyBuildingMarkerCategory(
  semanticClass: string,
  building: string | null,
  buildingUse: string | null,
  businessCategory: string | null = null,
  zoningPrimaryCategory: string | null = null,
  zoningCategories: string[] = [],
): BuildingMarkerCategory | null {
  const business = (businessCategory || "").trim().toLowerCase();
  const actualUse: Record<string, BuildingMarkerCategory> = {
    residential: "residential",
    estimated_residential: "estimated_residential",
    mixed_use: "mixed_use",
    automotive: "commercial",
    food_and_drink: "commercial",
    retail: "commercial",
    professional_services: "commercial",
    personal_services: "commercial",
    lodging: "commercial",
    transportation: "commercial",
    parking: "commercial",
    generic_commercial: "commercial",
    generic_non_residential: "commercial",
    civic_government: "civic",
    education: "civic",
    healthcare: "civic",
    religious: "civic",
    recreation: "civic",
    entertainment_culture: "civic",
    industrial_logistics: "industrial",
  };
  if (business && actualUse[business]) return actualUse[business];
  if (business === "vacant_or_unknown" || business === "ancillary") return null;
  if (semanticClass === "residential") return "residential";
  if (semanticClass === "estimated_residential") return "estimated_residential";

  const zoning = new Set(zoningCategories.map(value => value.trim().toLowerCase()));
  if (zoningPrimaryCategory === "mixed_zoning"
      || (zoning.has("commercial_zoning") && zoning.has("industrial_zoning"))) return "mixed_zoned";
  if (zoning.has("industrial_zoning")) return "industrial_zoned";
  if (zoning.has("commercial_zoning")) return "commercial_zoned";

  if (semanticClass !== "non_residential") return null;
  const tag = (buildingUse || building || "").trim().toLowerCase();
  if (COMMERCIAL_VALUES.has(tag)) return "commercial";
  if (CIVIC_VALUES.has(tag)) return "civic";
  if (INDUSTRIAL_VALUES.has(tag)) return "industrial";
  return null;
}

function polygonsOf(geometry: BuildingMarkerFeature["geometry"]): number[][][][] {
  return geometry.type === "Polygon"
    ? [geometry.coordinates as number[][][]]
    : geometry.coordinates as number[][][][];
}

function polygonArea(ring: number[][]): number {
  let twiceArea = 0;
  for (let index = 0; index < ring.length - 1; index += 1) {
    twiceArea += ring[index][0] * ring[index + 1][1] - ring[index + 1][0] * ring[index][1];
  }
  return Math.abs(twiceArea) * 0.5;
}

function polygonCentroid(ring: number[][]): [number, number] {
  let twiceArea = 0;
  let east = 0;
  let north = 0;
  for (let index = 0; index < ring.length - 1; index += 1) {
    const x1 = ring[index][0], y1 = ring[index][1];
    const x2 = ring[index + 1][0], y2 = ring[index + 1][1];
    const cross = x1 * y2 - x2 * y1;
    twiceArea += cross;
    east += (x1 + x2) * cross;
    north += (y1 + y2) * cross;
  }
  if (Math.abs(twiceArea) > 1e-8) return [east / (3 * twiceArea), north / (3 * twiceArea)];
  const points = ring.slice(0, -1);
  return [
    points.reduce((sum, point) => sum + point[0], 0) / points.length,
    points.reduce((sum, point) => sum + point[1], 0) / points.length,
  ];
}

function markerPoint(feature: BuildingMarkerFeature): [number, number] | null {
  const polygons = polygonsOf(feature.geometry);
  let selected: number[][] | null = null;
  let largestArea = -1;
  for (const polygon of polygons) {
    const outer = polygon[0];
    if (!Array.isArray(outer) || outer.length < 4) continue;
    const area = polygonArea(outer);
    if (area > largestArea) {
      largestArea = area;
      selected = outer;
    }
  }
  if (!selected) return null;
  const point = polygonCentroid(selected);
  return point.every(Number.isFinite) ? point : null;
}

export function createBuildingCategoryMarkers(
  features: BuildingMarkerFeature[],
  terrainHeightAt: TerrainHeightSampler,
  baseY = -8.5,
): BuildingCategoryMarkerResult {
  const group = new Group();
  group.name = "citywide-building-category-markers";
  const counts: Record<BuildingMarkerCategory, number> = {
    residential: 0, estimated_residential: 0, commercial: 0, civic: 0, industrial: 0,
    mixed_use: 0, commercial_zoned: 0, industrial_zoned: 0, mixed_zoned: 0,
  };
  const placements: Record<BuildingMarkerCategory, Array<{ id: string; east: number; north: number; y: number }>> = {
    residential: [], estimated_residential: [], commercial: [], civic: [], industrial: [],
    mixed_use: [], commercial_zoned: [], industrial_zoned: [], mixed_zoned: [],
  };

  for (const feature of features) {
    const category = classifyBuildingMarkerCategory(
      feature.semantic_class,
      feature.building,
      feature.building_use,
      feature.business_category ?? null,
      feature.zoning_primary_category ?? null,
      feature.zoning_categories ?? [],
    );
    if (!category) continue;
    const point = markerPoint(feature);
    if (!point) continue;
    let ground: number | null;
    try {
      ground = terrainHeightAt(point[0], point[1]);
    } catch (error) {
      if (error instanceof Error && error.message.includes("outside the preview grid")) continue;
      throw error;
    }
    if (ground === null || !Number.isFinite(ground)) continue;
    const displayHeight = typeof feature.height_m === "number"
      && Number.isFinite(feature.height_m) && feature.height_m > 1 && feature.height_m <= 150
      ? feature.height_m : 0;
    placements[category].push({
      id: feature.id,
      east: point[0],
      north: point[1],
      y: baseY + ground + displayHeight + 1.8,
    });
  }

  const matrix = new Matrix4();
  const position = new Vector3();
  for (const category of Object.keys(placements) as BuildingMarkerCategory[]) {
    const items = placements[category];
    counts[category] = items.length;
    if (items.length === 0) continue;
    const geometry = new OctahedronGeometry(0.85, 0);
    const material = new MeshStandardMaterial({
      color: MARKER_COLORS[category],
      roughness: 0.48,
      metalness: 0.08,
      emissive: MARKER_COLORS[category],
      emissiveIntensity: 0.12,
    });
    const markers = new InstancedMesh(geometry, material, items.length);
    markers.name = "building-category-markers-" + category;
    markers.userData.category = category;
    markers.userData.sourceFeatureIds = items.map(item => item.id);
    items.forEach((item, index) => {
      position.set(item.east, item.y, -item.north);
      matrix.makeTranslation(position.x, position.y, position.z);
      markers.setMatrixAt(index, matrix);
    });
    markers.instanceMatrix.needsUpdate = true;
    markers.computeBoundingSphere();
    group.add(markers);
  }
  return { group, counts };
}
