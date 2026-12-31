import {
  Box3, BufferGeometry, Camera, DoubleSide, Frustum, Group, Material, Matrix4,
  Mesh, MeshStandardMaterial, Object3D, Path, Shape, ShapeGeometry, Vector3,
} from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import type { TerrainHeightSampler } from "./terrainPreview";

export type WaterCategory =
  | "river" | "stream" | "canal" | "drainage" | "lake" | "pond" | "reservoir" | "basin" | "other_water";

export interface WaterPolygon {
  type: "Polygon" | "MultiPolygon";
  coordinates: number[][][][] | number[][][];
}
export interface WaterFeature {
  fragment_id: string;
  source_feature_id: string;
  category: WaterCategory;
  name: string | null;
  tags: Record<string, string>;
  geometry: WaterPolygon;
  render_width_m?: number | null;
  width_source?: string | null;
}
interface TileAsset {
  file: string;
  sha256: string;
  bytes: number;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
  compression: "gzip";
}
export interface WaterTileEntry {
  tile_id: string;
  tile_x: number;
  tile_y: number;
  bounds_local_m: [number, number, number, number];
  feature_count: number;
  asset: TileAsset;
}
export interface CitywideWaterTileIndex {
  type: "STLCitywideWaterTileIndex";
  schema_version: "1.0.0";
  tile_size_m: number;
  coordinate_reference: { projected: "EPSG:6344"; units: "metres"; axis_order: ["east", "north"] };
  preview_frame: { status: string; anchor_projected_m: [number, number] };
  source: { provider: "OpenStreetMap contributors"; license: "ODbL-1.0"; attribution: string };
  summary: { source_feature_count: number; fragment_count: number; tile_count: number };
  tiles: WaterTileEntry[];
}
interface WaterTilePayload {
  type: "STLCitywideWaterTile";
  schema_version: "1.0.0";
  tile_id: string;
  feature_count: number;
  preview_frame: { status: string; anchor_projected_m: [number, number] };
  features: WaterFeature[];
}

const BASE_URL = "./data/citywide-water-tiles/";
const MAX_RESIDENT_TILES = 16;
const MAX_RESIDENT_FEATURES = 5000;
const MAX_IN_FLIGHT = 2;
const UPDATE_INTERVAL_MS = 250;
const MAX_STREAM_DISTANCE_M = 1800;
const WATER_COLORS: Record<WaterCategory, number> = {
  river: 0x287fbd,
  stream: 0x4b9ed0,
  canal: 0x347fb4,
  drainage: 0x639fbd,
  lake: 0x247db8,
  pond: 0x3f91c4,
  reservoir: 0x216fa8,
  basin: 0x4a91b7,
  other_water: 0x3989b7,
};

async function sha256(bytes: Uint8Array): Promise<string> {
  const view = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", view);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}
function safeAssetUrl(asset: TileAsset): string {
  if (!asset || typeof asset.file !== "string" || asset.file.startsWith("/")
      || asset.file.split("/").some(part => !part || part === "." || part === "..")
      || !/^[a-z0-9_./-]+$/i.test(asset.file)
      || !Number.isSafeInteger(asset.bytes) || asset.bytes <= 0
      || !Number.isSafeInteger(asset.uncompressed_bytes) || asset.uncompressed_bytes <= 0
      || !/^[0-9a-f]{64}$/.test(asset.sha256)
      || !/^[0-9a-f]{64}$/.test(asset.uncompressed_sha256)
      || asset.compression !== "gzip") {
    throw new Error("Citywide water tile has unsafe integrity metadata.");
  }
  return BASE_URL + asset.file + "?sha256=" + asset.sha256;
}
async function fetchPayload<T>(asset: TileAsset, label: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(safeAssetUrl(asset), { cache: "force-cache", signal });
  if (!response.ok) throw new Error(label + " request failed: HTTP " + response.status);
  const compressed = new Uint8Array(await response.arrayBuffer());
  if (compressed.byteLength !== asset.bytes || await sha256(compressed) !== asset.sha256) {
    throw new Error(label + " compressed integrity check failed.");
  }
  const view = compressed.buffer.slice(compressed.byteOffset, compressed.byteOffset + compressed.byteLength) as ArrayBuffer;
  const raw = new Uint8Array(await new Response(
    new Blob([view]).stream().pipeThrough(new DecompressionStream("gzip")),
  ).arrayBuffer());
  if (raw.byteLength !== asset.uncompressed_bytes || await sha256(raw) !== asset.uncompressed_sha256) {
    throw new Error(label + " decompressed integrity check failed.");
  }
  return JSON.parse(new TextDecoder().decode(raw)) as T;
}

export async function loadCitywideWaterTileIndex(): Promise<CitywideWaterTileIndex> {
  const response = await fetch(BASE_URL + "manifest.json", { cache: "no-cache" });
  if (!response.ok) throw new Error("Citywide water manifest request failed: HTTP " + response.status);
  const manifest = await response.json() as CitywideWaterTileIndex & { index_sha256?: string };
  if (manifest.type !== "STLCitywideWaterTileIndex" || manifest.schema_version !== "1.0.0"
      || manifest.coordinate_reference?.projected !== "EPSG:6344"
      || manifest.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
      || !Array.isArray(manifest.preview_frame?.anchor_projected_m)
      || manifest.preview_frame.anchor_projected_m.length !== 2
      || manifest.preview_frame.anchor_projected_m.some(value => !Number.isFinite(value))
      || manifest.source?.provider !== "OpenStreetMap contributors"
      || manifest.source?.license !== "ODbL-1.0"
      || !Number.isFinite(manifest.tile_size_m) || manifest.tile_size_m < 250
      || !Array.isArray(manifest.tiles) || manifest.tiles.length === 0
      || manifest.tiles.length !== manifest.summary?.tile_count
      || !Number.isSafeInteger(manifest.summary?.fragment_count)
      || !Number.isSafeInteger(manifest.summary?.source_feature_count)
      || !/^[0-9a-f]{64}$/.test(manifest.index_sha256 ?? "")) {
    throw new Error("Unsupported or inconsistent citywide water index.");
  }
  const indexResponse = await fetch(BASE_URL + "water-tile-index.json", { cache: "no-cache" });
  if (!indexResponse.ok) throw new Error("Citywide water tile index request failed: HTTP " + indexResponse.status);
  const bytes = new Uint8Array(await indexResponse.arrayBuffer());
  if (await sha256(bytes) !== manifest.index_sha256) throw new Error("Citywide water tile index checksum mismatch.");
  const index = JSON.parse(new TextDecoder().decode(bytes)) as CitywideWaterTileIndex;
  if (index.type !== manifest.type || index.schema_version !== manifest.schema_version
      || index.tile_size_m !== manifest.tile_size_m
      || JSON.stringify(index.tiles) !== JSON.stringify(manifest.tiles)
      || JSON.stringify(index.summary) !== JSON.stringify(manifest.summary)) {
    throw new Error("Citywide water manifest and index disagree.");
  }
  const ids = new Set<string>();
  for (const tile of index.tiles) {
    if (!tile || typeof tile.tile_id !== "string" || ids.has(tile.tile_id)
        || !Number.isInteger(tile.tile_x) || !Number.isInteger(tile.tile_y)
        || tile.tile_id !== "water/" + tile.tile_x + "/" + tile.tile_y
        || !Array.isArray(tile.bounds_local_m) || tile.bounds_local_m.length !== 4
        || tile.bounds_local_m.some(value => !Number.isFinite(value))
        || !Number.isSafeInteger(tile.feature_count) || tile.feature_count <= 0) {
      throw new Error("Citywide water index contains an invalid tile entry.");
    }
    ids.add(tile.tile_id);
    safeAssetUrl(tile.asset);
  }
  if (index.tiles.reduce((sum, tile) => sum + tile.feature_count, 0) !== index.summary.fragment_count) {
    throw new Error("Citywide water tile feature accounting is inconsistent.");
  }
  return index;
}

export function constrainWaterElevationToShoreline(
  terrainElevations: Array<number | null>,
  taggedElevation: number | null,
  shorelineMargin = 0.35,
): number | null {
  const valid = terrainElevations.filter((value): value is number => value !== null && Number.isFinite(value));
  if (!valid.length) return null;
  const lowestShoreline = Math.min(...valid);
  return taggedElevation !== null && Number.isFinite(taggedElevation)
    ? Math.min(taggedElevation, lowestShoreline - shorelineMargin)
    : lowestShoreline - shorelineMargin;
}

function finite(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) throw new Error("Water " + label + " must be finite.");
  return value;
}
function makePath(ring: number[][], target: Shape | import("three").Path): void {
  if (!Array.isArray(ring) || ring.length < 4) throw new Error("Water polygon ring is incomplete.");
  const first = ring[0], last = ring[ring.length - 1];
  if (first[0] !== last[0] || first[1] !== last[1]) throw new Error("Water polygon ring must be closed.");
  target.moveTo(finite(first[0], "easting"), finite(first[1], "northing"));
  for (let index = 1; index < ring.length; index += 1) {
    target.lineTo(finite(ring[index][0], "easting"), finite(ring[index][1], "northing"));
  }
}
function shapeFromRings(rings: number[][][]): Shape {
  if (!Array.isArray(rings) || rings.length === 0) throw new Error("Water polygon has no rings.");
  const shape = new Shape();
  makePath(rings[0], shape);
  for (const ring of rings.slice(1)) {
    const hole = new Path();
    makePath(ring, hole);
    shape.holes.push(hole);
  }
  return shape;
}
function polygonsOf(feature: WaterFeature): number[][][][] {
  return feature.geometry.type === "Polygon"
    ? [feature.geometry.coordinates as number[][][]]
    : feature.geometry.coordinates as number[][][][];
}
function disposeGroup(group: Group): void {
  group.traverse(object => {
    const resource = object as Object3D & { geometry?: BufferGeometry; material?: Material | Material[] };
    resource.geometry?.dispose();
    if (resource.material) {
      const materials = Array.isArray(resource.material) ? resource.material : [resource.material];
      materials.forEach(material => material.dispose());
    }
  });
}

export interface WaterPreviewResult {
  group: Group;
  renderedPolygonCount: number;
  skippedTerrainPolygonCount: number;
  categoryCounts: Record<string, number>;
}
export function createWaterTilePreview(
  features: WaterFeature[],
  terrainHeightAt: TerrainHeightSampler,
  baseY = -8.5,
): WaterPreviewResult {
  const group = new Group();
  group.name = "citywide-water-tile";
  const geometries = new Map<WaterCategory, Array<{
    geometry: BufferGeometry;
    sourceFeatureId: string;
    fragmentId: string;
    name: string | null;
    tags: Record<string, string>;
    renderWidthM: number | null;
    widthSource: string | null;
  }>>();
  const categoryCounts: Record<string, number> = {};
  const waterSurfaces: Array<{ rings: number[][][]; elevation: number }> = [];
  let renderedPolygonCount = 0;
  let skippedTerrainPolygonCount = 0;
  for (const feature of features) {
    if (!feature || typeof feature.fragment_id !== "string" || !feature.fragment_id
        || typeof feature.source_feature_id !== "string" || !feature.source_feature_id.startsWith("osm:")
        || !Object.prototype.hasOwnProperty.call(WATER_COLORS, feature.category)) {
      throw new Error("Water tile contains an invalid feature record.");
    }
    const category = feature.category;
    for (const polygon of polygonsOf(feature)) {
      const shape = shapeFromRings(polygon);
      const geometry = new ShapeGeometry(shape, 1);
      const positions = geometry.getAttribute("position");
      let valid = true;
      const elevations: Array<number | null> = [];
      for (let index = 0; index < positions.count; index += 1) {
        const east = positions.getX(index);
        const north = positions.getY(index);
        try {
          const elevation = terrainHeightAt(east, north);
          elevations.push(elevation !== null && Number.isFinite(elevation) ? elevation : null);
        } catch (error) {
          if (error instanceof Error && error.message.includes("outside the preview grid")) {
            valid = false;
            break;
          }
          throw error;
        }
      }
      const parsedElevation = Number.parseFloat(feature.tags?.ele ?? "");
      const taggedElevation = Number.isFinite(parsedElevation) ? parsedElevation : null;
      const fallbackElevation = constrainWaterElevationToShoreline(elevations, taggedElevation);
      if (fallbackElevation === null || elevations.length !== positions.count) valid = false;
      const waterElevation = fallbackElevation ?? 0;
      if (valid) {
        const surfaceY = baseY + waterElevation + 0.26;
        for (let index = 0; index < positions.count; index += 1) {
          const east = positions.getX(index);
          const north = positions.getY(index);
          positions.setXYZ(index, east, surfaceY, -north);
        }
        waterSurfaces.push({ rings: polygon, elevation: surfaceY });
      }
      if (!valid) {
        geometry.dispose();
        skippedTerrainPolygonCount += 1;
        continue;
      }
      positions.needsUpdate = true;
      geometry.computeVertexNormals();
      geometry.computeBoundingBox();
      geometry.computeBoundingSphere();
      const list = geometries.get(category) ?? [];
      list.push({
        geometry,
        sourceFeatureId: feature.source_feature_id,
        fragmentId: feature.fragment_id,
        name: feature.name,
        tags: feature.tags,
        renderWidthM: feature.render_width_m ?? null,
        widthSource: feature.width_source ?? null,
      });
      geometries.set(category, list);
      categoryCounts[category] = (categoryCounts[category] ?? 0) + 1;
      renderedPolygonCount += 1;
    }
  }
  for (const [category, parts] of geometries) {
    let firstTriangle = 0;
    const sourceFeatureRanges = parts.map(part => {
      const triangleCount = (part.geometry.index?.count ?? part.geometry.getAttribute("position").count) / 3;
      const range = {
        firstTriangle,
        triangleCount,
        sourceFeatureId: part.sourceFeatureId,
        fragmentId: part.fragmentId,
        name: part.name,
        tags: part.tags,
        renderWidthM: part.renderWidthM,
        widthSource: part.widthSource,
      };
      firstTriangle += triangleCount;
      return range;
    });
    const merged = mergeGeometries(parts.map(part => part.geometry), false);
    parts.forEach(part => part.geometry.dispose());
    if (!merged) throw new Error("Unable to merge water polygon geometry for " + category + ".");
    merged.computeBoundingBox();
    merged.computeBoundingSphere();
    const material = new MeshStandardMaterial({
      color: WATER_COLORS[category],
      roughness: 1,
      metalness: 0,
      transparent: true,
      opacity: 0.78,
      depthWrite: false,
      side: DoubleSide,
    });
    const mesh = new Mesh(merged, material);
    mesh.name = "water-" + category;
    mesh.userData.category = category;
    mesh.userData.sourceFeatureRanges = sourceFeatureRanges;
    group.add(mesh);
  }
  group.userData.waterSurfaces = waterSurfaces;
  return { group, renderedPolygonCount, skippedTerrainPolygonCount, categoryCounts };
}

export interface CitywideWaterStreamerStats {
  residentTiles: number;
  residentFeatures: number;
  inFlight: number;
  failedTiles: number;
  skippedTerrainPolygons: number;
  lastError: string | null;
}
export class CitywideWaterTileStreamer {
  private readonly resident = new Map<string, {
    group: Group; featureCount: number; skippedTerrainPolygonCount: number;
  }>();
  private readonly inFlight = new Map<string, AbortController>();
  private readonly failed = new Set<string>();
  private readonly frustum = new Frustum();
  private readonly viewProjection = new Matrix4();
  private lastUpdate = -Infinity;
  private desired = new Set<string>();
  private lastError: string | null = null;
  private disposed = false;
  private surfaceRevision = 0;

  constructor(
    private readonly scene: Group,
    private readonly index: CitywideWaterTileIndex,
    private readonly terrainHeightAt: TerrainHeightSampler,
    private readonly baseY = -8.5,
    private readonly terrainMinElevation = -120,
    private readonly terrainMaxElevation = 80,
  ) {}

  update(camera: Camera, now = performance.now()): void {
    if (this.disposed || now - this.lastUpdate < UPDATE_INTERVAL_MS) return;
    this.lastUpdate = now;
    camera.updateMatrixWorld();
    this.viewProjection.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    this.frustum.setFromProjectionMatrix(this.viewProjection);
    const candidates = this.index.tiles.map(tile => {
      const [west, south, east, north] = tile.bounds_local_m;
      const bounds = new Box3(
        new Vector3(west, this.baseY + this.terrainMinElevation - 5, -north),
        new Vector3(east, this.baseY + this.terrainMaxElevation + 5, -south),
      );
      const center = new Vector3((west + east) / 2, this.baseY + 1, -(south + north) / 2);
      return { tile, bounds, distanceSq: center.distanceToSquared(camera.position) };
    }).filter(item => this.frustum.intersectsBox(item.bounds)
      || item.distanceSq < MAX_STREAM_DISTANCE_M * MAX_STREAM_DISTANCE_M)
      .sort((a, b) => a.distanceSq - b.distanceSq || a.tile.tile_id.localeCompare(b.tile.tile_id));

    const selected: WaterTileEntry[] = [];
    let featureBudget = 0;
    for (const candidate of candidates) {
      if (selected.length >= MAX_RESIDENT_TILES) break;
      if (featureBudget + candidate.tile.feature_count > MAX_RESIDENT_FEATURES) continue;
      selected.push(candidate.tile);
      featureBudget += candidate.tile.feature_count;
    }
    this.desired = new Set(selected.map(tile => tile.tile_id));
    for (const [tileId, resident] of this.resident) {
      if (!this.desired.has(tileId)) {
        this.scene.remove(resident.group);
        disposeGroup(resident.group);
        this.resident.delete(tileId);
        this.surfaceRevision += 1;
      }
    }
    for (const [tileId, controller] of this.inFlight) {
      if (!this.desired.has(tileId)) controller.abort();
    }
    this.startLoads(selected);
  }

  private startLoads(selected: WaterTileEntry[]): void {
    let active = this.inFlight.size;
    for (const tile of selected) {
      if (active >= MAX_IN_FLIGHT) break;
      if (!this.desired.has(tile.tile_id) || this.resident.has(tile.tile_id)
          || this.inFlight.has(tile.tile_id) || this.failed.has(tile.tile_id)) continue;
      const controller = new AbortController();
      this.inFlight.set(tile.tile_id, controller);
      active += 1;
      void this.loadTile(tile, controller).finally(() => {
        this.inFlight.delete(tile.tile_id);
        if (this.desired.has(tile.tile_id)) this.startLoads(selected);
      });
    }
  }

  private async loadTile(tile: WaterTileEntry, controller: AbortController): Promise<void> {
    try {
      const payload = await fetchPayload<WaterTilePayload>(tile.asset, tile.tile_id, controller.signal);
      if (controller.signal.aborted || !this.desired.has(tile.tile_id)) return;
      if (payload.type !== "STLCitywideWaterTile" || payload.schema_version !== "1.0.0"
          || payload.tile_id !== tile.tile_id || payload.feature_count !== tile.feature_count
          || payload.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
          || !Array.isArray(payload.preview_frame.anchor_projected_m)
          || payload.preview_frame.anchor_projected_m.length !== 2
          || payload.preview_frame.anchor_projected_m.some(value => !Number.isFinite(value))
          || !Array.isArray(payload.features) || payload.features.length !== tile.feature_count) {
        throw new Error(tile.tile_id + " payload identity or feature counts are invalid.");
      }
      const seen = new Set<string>();
      for (const feature of payload.features) {
        if (!feature || typeof feature.fragment_id !== "string" || seen.has(feature.fragment_id)
            || typeof feature.source_feature_id !== "string" || !feature.source_feature_id.startsWith("osm:")
            || !Object.prototype.hasOwnProperty.call(WATER_COLORS, feature.category) || !feature.geometry
            || !["Polygon", "MultiPolygon"].includes(feature.geometry.type)
            || !feature.tags || typeof feature.tags !== "object") {
          throw new Error(tile.tile_id + " contains an invalid water feature.");
        }
        seen.add(feature.fragment_id);
      }
      const preview = createWaterTilePreview(payload.features, this.terrainHeightAt, this.baseY);
      if (controller.signal.aborted || !this.desired.has(tile.tile_id)) {
        disposeGroup(preview.group);
        return;
      }
      preview.group.name = "citywide-water-tile-" + tile.tile_id;
      this.scene.add(preview.group);
      this.resident.set(tile.tile_id, {
        group: preview.group,
        featureCount: payload.features.length,
        skippedTerrainPolygonCount: preview.skippedTerrainPolygonCount,
      });
      this.surfaceRevision += 1;
      this.failed.delete(tile.tile_id);
    } catch (error) {
      if (!controller.signal.aborted) {
        this.failed.add(tile.tile_id);
        this.lastError = error instanceof Error ? error.message : String(error);
        console.warn("Unable to load citywide water tile.", tile.tile_id, error);
      }
    }
  }

  getSurfaceRevision(): number { return this.surfaceRevision; }

  sampleWaterSurfaceHeightAt(east: number, north: number): number | null {
    const insideRing = (x: number, y: number, ring: number[][]): boolean => {
      let inside = false;
      for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const xi = ring[i][0], yi = ring[i][1], xj = ring[j][0], yj = ring[j][1];
        if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / ((yj - yi) || 1e-12) + xi) inside = !inside;
      }
      return inside;
    };
    let highest: number | null = null;
    for (const resident of this.resident.values()) {
      const surfaces = resident.group.userData.waterSurfaces as Array<{ rings: number[][][]; elevation: number }> | undefined;
      if (!surfaces) continue;
      for (const surface of surfaces) {
        if (!surface.rings.length || !insideRing(east, north, surface.rings[0])) continue;
        if (surface.rings.slice(1).some(hole => insideRing(east, north, hole))) continue;
        if (highest === null || surface.elevation > highest) highest = surface.elevation;
      }
    }
    return highest;
  }

  getStats(): CitywideWaterStreamerStats {
    return {
      residentTiles: this.resident.size,
      residentFeatures: [...this.resident.values()].reduce((sum, item) => sum + item.featureCount, 0),
      inFlight: this.inFlight.size,
      failedTiles: this.failed.size,
      skippedTerrainPolygons: [...this.resident.values()].reduce((sum, item) => sum + item.skippedTerrainPolygonCount, 0),
      lastError: this.lastError,
    };
  }

  dispose(): void {
    this.disposed = true;
    for (const controller of this.inFlight.values()) controller.abort();
    this.inFlight.clear();
    for (const resident of this.resident.values()) {
      this.scene.remove(resident.group);
      disposeGroup(resident.group);
    }
    this.resident.clear();
    this.desired.clear();
  }
}
