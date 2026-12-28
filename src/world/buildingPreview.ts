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
  height_status: "source_tagged_unvalidated" | "unknown" | "quarantined_outlier";
}
export interface PreviewBuildingLayer {
  type: "STLPreviewBuildingLayer";
  schema_version: string;
  feature_count: number;
  features: PreviewBuildingFeature[];
  source?: { attribution?: string; release?: string };
  preview_frame?: { status?: string };
}
export interface BuildingPreviewResult {
  group: Group;
  footprintCount: number;
  extrudedBuildingCount: number;
  quarantinedHeightCount: number;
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
  const extrusionGeometries: BufferGeometry[] = [];
  const outlinePositions: number[] = [];
  const seen = new Set<string>();
  let footprintCount = 0;
  let extrudedBuildingCount = 0;
  let quarantinedHeightCount = 0;

  for (const feature of layer.features) {
    if (!feature || typeof feature.id !== "string" || !feature.id || seen.has(feature.id)) {
      throw new Error("Building preview feature IDs must be non-empty and unique.");
    }
    seen.add(feature.id);
    const polygons = polygonsOf(feature);
    const validHeight = feature.height_status === "source_tagged_unvalidated"
      && typeof feature.height_m === "number"
      && Number.isFinite(feature.height_m)
      && feature.height_m > 1
      && feature.height_m <= 150;
    if (feature.height_status === "quarantined_outlier") quarantinedHeightCount += 1;

    for (const polygon of polygons) {
      const shape = buildShape(polygon);
      footprintCount += 1;
      const outer = polygon[0];
      const centroidPoints = outer.slice(0, -1);
      const centerEast = centroidPoints.reduce((sum, point) => sum + finiteCoordinate(point[0], "easting"), 0) / centroidPoints.length;
      const centerNorth = centroidPoints.reduce((sum, point) => sum + finiteCoordinate(point[1], "northing"), 0) / centroidPoints.length;
      const sampledBase = terrainHeightAt ? terrainHeightAt(centerEast, centerNorth) : 0;
      if (sampledBase === null) throw new Error("Building " + feature.id + " has no valid terrain sample at its footprint.");
      const polygonBaseY = baseY + sampledBase;
      for (let index = 0; index < outer.length - 1; index += 1) {
        const start = outer[index];
        const end = outer[index + 1];
        const startHeight = terrainHeightAt ? terrainHeightAt(start[0], start[1]) : 0;
        const endHeight = terrainHeightAt ? terrainHeightAt(end[0], end[1]) : 0;
        if (startHeight === null || endHeight === null) throw new Error("Building " + feature.id + " footprint outline intersects terrain NoData.");
        outlinePositions.push(
          finiteCoordinate(start[0], "easting"), baseY + startHeight + 0.16, -finiteCoordinate(start[1], "northing"),
          finiteCoordinate(end[0], "easting"), baseY + endHeight + 0.16, -finiteCoordinate(end[1], "northing"),
        );
      }
      if (validHeight) {
        const geometry = new ExtrudeGeometry(shape, {
          depth: feature.height_m as number,
          bevelEnabled: false,
          curveSegments: 1,
        });
        geometry.rotateX(-Math.PI / 2);
        geometry.translate(0, polygonBaseY, 0);
        geometry.computeBoundingBox();
        extrusionGeometries.push(geometry);
        extrudedBuildingCount += 1;
      }
    }
  }

  if (extrusionGeometries.length > 0) {
    const merged = mergeGeometries(extrusionGeometries, false);
    for (const geometry of extrusionGeometries) geometry.dispose();
    if (!merged) throw new Error("Unable to merge downtown building geometry.");
    merged.computeVertexNormals();
    merged.computeBoundingBox();
    merged.computeBoundingSphere();
    const material = new MeshStandardMaterial({
      color: 0x899995,
      roughness: 0.88,
      metalness: 0.04,
    });
    const buildings = new Mesh(merged, material);
    buildings.name = "overture-source-tagged-building-massing";
    group.add(buildings);
  }

  if (outlinePositions.length > 0) {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(outlinePositions, 3));
    const material = new LineBasicMaterial({ color: 0x263b3b, transparent: true, opacity: 0.82 });
    const outlines = new LineSegments(geometry, material);
    outlines.name = "overture-building-footprint-outlines";
    group.add(outlines);
  }

  return { group, footprintCount, extrudedBuildingCount, quarantinedHeightCount };
}
