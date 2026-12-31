import {
  BufferGeometry,
  Float32BufferAttribute,
  Group,
  LineBasicMaterial,
  LineSegments,
  Mesh,
  MeshStandardMaterial,
  Path,
  Shape,
  ExtrudeGeometry,
} from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import type { TerrainHeightSampler } from "./terrainPreview";

export interface PreviewPolygon {
  type: "Polygon" | "MultiPolygon";
  coordinates: number[][][][] | number[][][];
}
export interface PreviewBuildingFeature {
  id: string;
  geometry: PreviewPolygon;
  height_m: number | null;
  height_status: "source_tagged_unvalidated" | "estimated_residential" | "unknown" | "quarantined_outlier";
  game_category?: string | null;
  semantic_class?: string;
}
export interface PreviewBuildingLayer {
  type: "STLPreviewBuildingLayer";
  schema_version: string;
  feature_count: number;
  features: PreviewBuildingFeature[];
  source?: { attribution?: string; release?: string; kind?: "observed" | "estimated_residential" | "estimated_residential_legacy" };
  preview_frame?: { status?: string };
}
export interface BuildingPreviewResult {
  group: Group;
  footprintCount: number;
  extrudedBuildingCount: number;
  quarantinedHeightCount: number;
  skippedTerrainPolygonCount: number;
}

function finiteCoordinate(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`Building preview ${label} must be finite.`);
  }
  return value;
}

function buildShape(rings: number[][][]): Shape {
  if (!Array.isArray(rings) || rings.length === 0) {
    throw new Error("Building polygon has no rings.");
  }
  const makePath = (ring: number[][], path: Shape | Path): void => {
    if (!Array.isArray(ring) || ring.length < 4) {
      throw new Error("Building polygon ring must contain at least four points.");
    }
    const first = ring[0];
    const last = ring[ring.length - 1];
    if (first[0] !== last[0] || first[1] !== last[1]) {
      throw new Error("Building polygon ring must be closed.");
    }
    path.moveTo(finiteCoordinate(first[0], "easting"), finiteCoordinate(first[1], "northing"));
    for (let index = 1; index < ring.length; index += 1) {
      path.lineTo(
        finiteCoordinate(ring[index][0], "easting"),
        finiteCoordinate(ring[index][1], "northing"),
      );
    }
  };

  const shape = new Shape();
  makePath(rings[0], shape);
  for (const ring of rings.slice(1)) {
    const hole = new Path();
    makePath(ring, hole);
    shape.holes.push(hole);
  }
  return shape;
}

function polygonsOf(feature: PreviewBuildingFeature): number[][][][] {
  if (feature.geometry.type === "Polygon") {
    return [feature.geometry.coordinates as number[][][]];
  }
  if (feature.geometry.type === "MultiPolygon") {
    return feature.geometry.coordinates as number[][][][];
  }
  throw new Error(`Building ${feature.id} has unsupported geometry.`);
}


function polygonArea(ring: number[][]): number {
  let twiceArea = 0;
  for (let index = 0; index < ring.length - 1; index += 1) {
    const first = ring[index], second = ring[index + 1];
    twiceArea += first[0] * second[1] - second[0] * first[1];
  }
  return Math.abs(twiceArea) * 0.5;
}

function buildingArchetype(feature: PreviewBuildingFeature): "residential" | "commercial" | "industrial" | "civic" | "generic" {
  const category = (feature.game_category ?? "").toLowerCase();
  if (category === "mixed_use" || /retail|food|drink|professional|automotive|health|lodging|entertainment|recreation|personal|commercial/.test(category)) return "commercial";
  if (/industrial|logistics|warehouse|manufactur/.test(category)) return "industrial";
  if (/education|civic|government|religious|community/.test(category)) return "civic";
  if (feature.semantic_class === "residential") return "residential";
  if (feature.semantic_class === "non_residential") return "commercial";
  return "generic";
}

function gameplayHeight(area: number, archetype: ReturnType<typeof buildingArchetype>): number {
  const scale = Math.sqrt(Math.max(1, area));
  if (archetype === "residential") return Math.max(4.5, Math.min(12, 4.5 + scale * 0.18));
  if (archetype === "commercial") return Math.max(5.5, Math.min(18, 5.5 + scale * 0.20));
  if (archetype === "industrial") return Math.max(5, Math.min(14, 5 + scale * 0.12));
  if (archetype === "civic") return Math.max(7, Math.min(24, 7 + scale * 0.22));
  return Math.max(4, Math.min(10, 4 + scale * 0.12));
}

export function createBuildingPreview(
  layer: PreviewBuildingLayer,
  baseY = -8.5,
  terrainHeightAt?: TerrainHeightSampler,
): BuildingPreviewResult {
  if (layer.type !== "STLPreviewBuildingLayer" || !Array.isArray(layer.features)) {
    throw new Error("Unsupported downtown building preview layer.");
  }
  if (!Number.isFinite(baseY)) throw new Error("Building preview base elevation must be finite.");

  const group = new Group();
  group.name = "overture-downtown-building-preview";
  const extrusionGeometries = new Map<string, BufferGeometry[]>();
  const outlinePositions: number[] = [];
  const seen = new Set<string>();
  let footprintCount = 0;
  let extrudedBuildingCount = 0;
  let quarantinedHeightCount = 0;
  let skippedTerrainPolygonCount = 0;

  const safeTerrainSample = (east: number, north: number): number | null => {
    if (!terrainHeightAt) return 0;
    try {
      return terrainHeightAt(east, north);
    } catch (error) {
      if (error instanceof Error && error.message.includes("outside the preview grid")) return null;
      throw error;
    }
  };

  for (const feature of layer.features) {
    if (!feature || typeof feature.id !== "string" || !feature.id || seen.has(feature.id)) {
      throw new Error("Building preview feature IDs must be non-empty and unique.");
    }
    seen.add(feature.id);
    const polygons = polygonsOf(feature);
    const validSourceHeight = feature.height_status === "source_tagged_unvalidated"
      && typeof feature.height_m === "number"
      && Number.isFinite(feature.height_m)
      && feature.height_m > 1
      && feature.height_m <= 150;
    const validEstimatedResidentialHeight = feature.height_status === "estimated_residential"
      && typeof feature.height_m === "number"
      && Number.isFinite(feature.height_m)
      && feature.height_m >= 3.4
      && feature.height_m <= 12;
    const validHeight = validSourceHeight || validEstimatedResidentialHeight;
    if (feature.height_status === "quarantined_outlier") quarantinedHeightCount += 1;

    for (const polygon of polygons) {
      const outer = polygon[0];
      const centroidPoints = outer.slice(0, -1);
      const centerEast = centroidPoints.reduce((sum, point) => sum + finiteCoordinate(point[0], "easting"), 0) / centroidPoints.length;
      const centerNorth = centroidPoints.reduce((sum, point) => sum + finiteCoordinate(point[1], "northing"), 0) / centroidPoints.length;
      const centerHeight = safeTerrainSample(centerEast, centerNorth);
      const localOutline: number[] = [];
      let polygonHasTerrain = centerHeight !== null;
      if (polygonHasTerrain) {
        for (let index = 0; index < outer.length - 1; index += 1) {
          const first = outer[index], second = outer[index + 1];
          const firstHeight = safeTerrainSample(first[0], first[1]);
          const secondHeight = safeTerrainSample(second[0], second[1]);
          if (firstHeight === null || secondHeight === null) {
            polygonHasTerrain = false;
            break;
          }
          localOutline.push(
            finiteCoordinate(first[0], "easting"), baseY + firstHeight + 0.16, -finiteCoordinate(first[1], "northing"),
            finiteCoordinate(second[0], "easting"), baseY + secondHeight + 0.16, -finiteCoordinate(second[1], "northing"),
          );
        }
      }
      if (!polygonHasTerrain) {
        skippedTerrainPolygonCount += 1;
        continue;
      }

      const shape = buildShape(polygon);
      footprintCount += 1;
      outlinePositions.push(...localOutline);
      const polygonBaseY = baseY + (centerHeight ?? 0);
      const archetype = buildingArchetype(feature);
      const area = polygonArea(outer);
      // Preserve the established estimate layers. Procedural fallback is only for
      // semantically classified unknown-height buildings; unclassified footprints
      // remain outlines rather than receiving an invented generic extrusion.
      const displayHeight = validHeight ? feature.height_m as number
        : feature.height_status === "unknown" && archetype !== "generic" ? gameplayHeight(area, archetype) : null;
      const geometryGroup = feature.height_status === "estimated_residential"
        ? layer.source?.kind === "estimated_residential_legacy" ? "legacy-estimated-residential" : "estimated-residential"
        : archetype;
      if (displayHeight !== null) {
        const geometry = new ExtrudeGeometry(shape, {
          depth: displayHeight,
          bevelEnabled: false,
          curveSegments: 1,
        });
        geometry.rotateX(-Math.PI / 2);
        geometry.translate(0, polygonBaseY, 0);
        geometry.computeBoundingBox();
        const bucket = extrusionGeometries.get(geometryGroup) ?? [];
        bucket.push(geometry);
        extrusionGeometries.set(geometryGroup, bucket);
        extrudedBuildingCount += 1;
      }
    }
  }

  const archetypeStyles: Record<string, { color: number; name: string }> = {
    residential: { color: 0x9a8b76, name: "residential" },
    commercial: { color: 0x899995, name: "commercial" },
    industrial: { color: 0x777f86, name: "industrial" },
    civic: { color: 0x9a9aa8, name: "civic" },
    generic: { color: 0x898b85, name: "generic" },
    "estimated-residential": { color: 0x9a8b76, name: "estimated-residential" },
    "legacy-estimated-residential": { color: 0xaaa092, name: "legacy-estimated-residential" },
  };
  for (const [archetype, geometries] of extrusionGeometries) {
    const merged = mergeGeometries(geometries, false);
    for (const geometry of geometries) geometry.dispose();
    if (!merged) throw new Error("Unable to merge " + archetype + " building geometry.");
    merged.computeVertexNormals();
    merged.computeBoundingBox();
    merged.computeBoundingSphere();
    const style = archetypeStyles[archetype] ?? archetypeStyles.generic;
    const material = new MeshStandardMaterial({ color: style.color, roughness: 0.9, metalness: 0.02 });
    const buildings = new Mesh(merged, material);
    buildings.name = (archetype === "estimated-residential" || archetype === "legacy-estimated-residential" ? "" : "citywide-") + style.name + "-building-massing";
    group.add(buildings);
  }
  if (outlinePositions.length > 0) {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(outlinePositions, 3));
    const material = new LineBasicMaterial({ color: 0x263b3b, transparent: true, opacity: 0.82 });
    const outlines = new LineSegments(geometry, material);
    outlines.name = layer.source?.kind === "estimated_residential_legacy" ? "legacy-estimated-residential-footprint-outlines" : layer.source?.kind === "estimated_residential" ? "estimated-residential-footprint-outlines" : "overture-building-footprint-outlines";
    group.add(outlines);
  }
  return { group, footprintCount, extrudedBuildingCount, quarantinedHeightCount, skippedTerrainPolygonCount };
}
