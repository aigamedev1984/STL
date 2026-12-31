import {
  Box3, BufferGeometry, Camera, Frustum, Group, Material, Matrix4, Object3D, Vector3,
} from "three";
import { createBuildingPreview, type PreviewBuildingFeature, type PreviewBuildingLayer } from "./buildingPreview";
import type { TerrainHeightSampler } from "./terrainPreview";
import { createBuildingCategoryMarkers, type BuildingMarkerCategory } from "./buildingCategoryMarkers";
import {
  fetchCitywideBusinessSemanticTile,
  type CitywideBusinessSemanticFeature,
  type CitywideBusinessSemanticIndex,
  type CitywideBusinessSemanticTileEntry,
} from "./citywideBusinessSemantics";

interface TileAsset {
  file: string;
  sha256: string;
  bytes: number;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
  compression: "gzip";
}
interface CitywideTileEntry {
  tile_id: string;
  tile_x: number;
  tile_y: number;
  bounds_local_m: [number, number, number, number];
  feature_count: number;
  geometry_asset: TileAsset;
  semantic_asset: TileAsset;
}
interface CitywideTileIndex {
  type: "STLPreviewBuildingTileIndex";
  schema_version: "1.0.0";
  tile_size_m: number;
  coordinate_reference: { projected: "EPSG:6344"; units: "metres"; axis_order: ["east", "north"] };
  preview_frame: { status: string; anchor_projected_m: [number, number] };
  source: { provider: string; license: "CDLA-Permissive-2.0" };
  semantic_source: { provider: string; license: "ODbL-1.0" };
  tiles: CitywideTileEntry[];
  summary: { tile_count: number; feature_count: number };
  index_sha256: string;
}
interface CitywideTileManifest extends CitywideTileIndex {
  index_sha256: string;
}
interface GeometryTile {
  type: "STLPreviewBuildingTile";
  schema_version: "1.0.0";
  tile_id: string;
  feature_count: number;
  preview_frame: { status: string };
  features: Array<{
    id: string;
    geometry: PreviewBuildingFeature["geometry"];
    height: { metres: number | null; method: string; confidence: string; review_state: string };
    height_status: "imagery_ml_estimate" | "unknown" | "quarantined_outlier";
  }>;
}
interface SemanticTile {
  type: "STLPreviewBuildingSemanticTile";
  schema_version: "1.0.0";
  tile_id: string;
  feature_count: number;
  license: "ODbL-1.0";
  features: Array<{
    microsoft_feature_id: string;
    semantic_class: string;
    residential_landuse_context: boolean;
    osm_building_semantic_match: {
      building?: string | null;
      building_use?: string | null;
      semantic_class?: string;
    } | null;
  }>;
}

const BASE_URL = "./data/citywide-building-tiles/";
const MAX_RESIDENT_TILES = 16;
const MAX_RESIDENT_FEATURES = 7000;
const MAX_IN_FLIGHT = 2;
const UPDATE_INTERVAL_MS = 250;
const MAX_BUILDING_HEIGHT_M = 150;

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
    throw new Error("Citywide building tile has unsafe asset integrity metadata.");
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
  const buffer = compressed.buffer.slice(
    compressed.byteOffset, compressed.byteOffset + compressed.byteLength,
  ) as ArrayBuffer;
  const raw = new Uint8Array(await new Response(
    new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip")),
  ).arrayBuffer());
  if (raw.byteLength !== asset.uncompressed_bytes
      || await sha256(raw) !== asset.uncompressed_sha256) {
    throw new Error(label + " decompressed integrity check failed.");
  }
  return JSON.parse(new TextDecoder().decode(raw)) as T;
}

export async function loadCitywideBuildingTileIndex(): Promise<CitywideTileIndex> {
  const response = await fetch(BASE_URL + "manifest.json", { cache: "no-cache" });
  if (!response.ok) throw new Error("Citywide building tile manifest request failed: HTTP " + response.status);
  const manifest = await response.json() as CitywideTileManifest;
  if (manifest.type !== "STLPreviewBuildingTileIndex" || manifest.schema_version !== "1.0.0"
      || manifest.coordinate_reference?.projected !== "EPSG:6344"
      || manifest.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
      || manifest.source?.license !== "CDLA-Permissive-2.0"
      || manifest.semantic_source?.license !== "ODbL-1.0"
      || !Number.isFinite(manifest.tile_size_m) || manifest.tile_size_m < 250
      || !Array.isArray(manifest.tiles) || manifest.tiles.length === 0
      || manifest.tiles.length !== manifest.summary?.tile_count
      || !/^[0-9a-f]{64}$/.test(manifest.index_sha256)) {
    throw new Error("Unsupported or inconsistent citywide building tile manifest.");
  }
  const indexResponse = await fetch(BASE_URL + "building-tile-index.json", { cache: "no-cache" });
  if (!indexResponse.ok) throw new Error("Citywide building tile index request failed: HTTP " + indexResponse.status);
  const indexBytes = new Uint8Array(await indexResponse.arrayBuffer());
  if (await sha256(indexBytes) !== manifest.index_sha256) {
    throw new Error("Citywide building tile index checksum mismatch.");
  }
  const index = JSON.parse(new TextDecoder().decode(indexBytes)) as CitywideTileIndex;
  if (index.type !== manifest.type || index.schema_version !== manifest.schema_version
      || index.tile_size_m !== manifest.tile_size_m
      || index.tiles.length !== manifest.tiles.length
      || JSON.stringify(index.tiles) !== JSON.stringify(manifest.tiles)
      || JSON.stringify(index.summary) !== JSON.stringify(manifest.summary)) {
    throw new Error("Citywide building tile manifest and index disagree.");
  }
  if (index.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
      || index.source?.license !== "CDLA-Permissive-2.0"
      || index.semantic_source?.license !== "ODbL-1.0"
      || index.summary?.feature_count !== index.tiles.reduce((sum, tile) => sum + tile.feature_count, 0)) {
    throw new Error("Citywide building tile index provenance or aggregate counts are invalid.");
  }
  const ids = new Set<string>();
  for (const tile of index.tiles) {
    if (!tile || typeof tile.tile_id !== "string" || ids.has(tile.tile_id)
        || !Number.isInteger(tile.tile_x) || !Number.isInteger(tile.tile_y)
        || tile.tile_id !== "preview-buildings/" + tile.tile_x + "/" + tile.tile_y
        || !Array.isArray(tile.bounds_local_m) || tile.bounds_local_m.length !== 4
        || tile.bounds_local_m.some(value => !Number.isFinite(value))
        || tile.feature_count <= 0 || !Number.isSafeInteger(tile.feature_count)) {
      throw new Error("Citywide building tile index contains an invalid tile entry.");
    }
    ids.add(tile.tile_id);
    safeAssetUrl(tile.geometry_asset);
    safeAssetUrl(tile.semantic_asset);
  }
  return { ...index, index_sha256: manifest.index_sha256 };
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

export interface CitywideTileStreamerStats {
  residentTiles: number;
  residentFeatures: number;
  inFlight: number;
  failedTiles: number;
  lastError: string | null;
  categoryMarkerCounts: Record<BuildingMarkerCategory, number>;
  businessSemanticBuildings: number;
  businessFailedTiles: number;
  lastBusinessError: string | null;
  businessPrimaryCategoryCounts: Record<string, number>;
  businessZonedBuildings: number;
  businessZoningCategoryCounts: Record<string, number>;
}

export class CitywideBuildingTileStreamer {
  private readonly resident = new Map<string, {
    group: Group;
    featureCount: number;
    markerCounts: Record<BuildingMarkerCategory, number>;
    businessFeatureIds: string[];
    businessCategoryCounts: Record<string, number>;
    businessZoningCounts: Record<string, number>;
    businessZonedBuildings: number;
  }>();
  private readonly businessSemanticsByBuildingId = new Map<string, CitywideBusinessSemanticFeature>();
  private readonly businessTilesById = new Map<string, CitywideBusinessSemanticTileEntry>();
  private readonly businessFailed = new Set<string>();
  private lastBusinessError: string | null = null;
  private readonly inFlight = new Map<string, AbortController>();
  private readonly failed = new Set<string>();
  private readonly frustum = new Frustum();
  private readonly viewProjection = new Matrix4();
  private lastUpdate = -Infinity;
  private desired = new Set<string>();
  private lastError: string | null = null;

  constructor(
    private readonly scene: Group,
    private readonly index: CitywideTileIndex,
    private readonly terrainHeightAt: TerrainHeightSampler,
    private readonly baseY = -8.5,
    private readonly terrainMinElevation = -120,
    private readonly terrainMaxElevation = 80,
    businessIndex: CitywideBusinessSemanticIndex | null = null,
  ) {
    for (const tile of businessIndex?.assets.tiles ?? []) {
      this.businessTilesById.set(tile.tile_id, tile);
    }
  }

  update(camera: Camera, now = performance.now()): void {
    if (now - this.lastUpdate < UPDATE_INTERVAL_MS) return;
    this.lastUpdate = now;
    camera.updateMatrixWorld();
    this.viewProjection.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    this.frustum.setFromProjectionMatrix(this.viewProjection);

    const candidates = this.index.tiles.map(tile => {
      const [west, south, east, north] = tile.bounds_local_m;
      const bounds = new Box3(
        new Vector3(west, this.baseY + this.terrainMinElevation - 5, -north),
        new Vector3(east, this.baseY + this.terrainMaxElevation + MAX_BUILDING_HEIGHT_M + 20, -south),
      );
      const center = new Vector3((west + east) / 2, this.baseY + 30, -(south + north) / 2);
      return { tile, bounds, distanceSq: center.distanceToSquared(camera.position) };
    }).filter(item => this.frustum.intersectsBox(item.bounds) || item.distanceSq < 1800 * 1800)
      .sort((a, b) => a.distanceSq - b.distanceSq || a.tile.tile_id.localeCompare(b.tile.tile_id));

    const selected: CitywideTileEntry[] = [];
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
        for (const featureId of resident.businessFeatureIds) this.businessSemanticsByBuildingId.delete(featureId);
        this.businessFailed.delete(tileId);
        this.resident.delete(tileId);
      }
    }
    for (const [tileId, controller] of this.inFlight) {
      if (!this.desired.has(tileId)) controller.abort();
    }
    this.startLoads(selected);
  }

  private startLoads(selected: CitywideTileEntry[]): void {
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

  private async loadTile(tile: CitywideTileEntry, controller: AbortController): Promise<void> {
    try {
      const businessEntry = this.businessTilesById.get(tile.tile_id);
      const businessPromise = businessEntry
        ? fetchCitywideBusinessSemanticTile(businessEntry, controller.signal).catch(error => {
            if (!controller.signal.aborted) {
              this.businessFailed.add(tile.tile_id);
              this.lastBusinessError = error instanceof Error ? error.message : String(error);
              console.warn("Unable to load citywide building business semantics.", tile.tile_id, error);
            }
            return null;
          })
        : Promise.resolve(null);
      let [geometry, semantic, businessTile] = await Promise.all([
        fetchPayload<GeometryTile>(tile.geometry_asset, tile.tile_id + " geometry", controller.signal),
        fetchPayload<SemanticTile>(tile.semantic_asset, tile.tile_id + " semantic sidecar", controller.signal),
        businessPromise,
      ]);
      if (controller.signal.aborted || !this.desired.has(tile.tile_id)) return;
      if (geometry.type !== "STLPreviewBuildingTile" || geometry.schema_version !== "1.0.0"
          || geometry.tile_id !== tile.tile_id || geometry.feature_count !== tile.feature_count
          || geometry.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
          || !Array.isArray(geometry.features) || geometry.features.length !== tile.feature_count
          || semantic.type !== "STLPreviewBuildingSemanticTile" || semantic.schema_version !== "1.0.0"
          || semantic.tile_id !== tile.tile_id || semantic.license !== "ODbL-1.0"
          || semantic.feature_count !== tile.feature_count || !Array.isArray(semantic.features)
          || semantic.features.length !== tile.feature_count) {
        throw new Error(tile.tile_id + " payload identity or feature counts are invalid.");
      }
      if (geometry.features.some(feature => typeof feature.id !== "string" || !feature.id.startsWith("microsoft:global:"))) {
        throw new Error(tile.tile_id + " contains a feature without a stable Microsoft identity.");
      }
      const featureIds = new Set(geometry.features.map(feature => feature.id));
      if (featureIds.size !== geometry.features.length) throw new Error(tile.tile_id + " has duplicate geometry IDs.");
      const semanticIds = new Set<string>();
      for (const row of semantic.features) {
        if (!featureIds.has(row.microsoft_feature_id) || semanticIds.has(row.microsoft_feature_id)
            || "geometry" in row || typeof row.residential_landuse_context !== "boolean"
            || !["residential", "non_residential", "ancillary", "unclassified", "unknown"].includes(row.semantic_class)
            || (row.osm_building_semantic_match !== null
              && (!row.osm_building_semantic_match
                || typeof row.osm_building_semantic_match !== "object"
                || (row.osm_building_semantic_match.building !== undefined
                  && row.osm_building_semantic_match.building !== null
                  && typeof row.osm_building_semantic_match.building !== "string")
                || (row.osm_building_semantic_match.building_use !== undefined
                  && row.osm_building_semantic_match.building_use !== null
                  && typeof row.osm_building_semantic_match.building_use !== "string")
                || row.osm_building_semantic_match.semantic_class !== row.semantic_class))) {
          throw new Error(tile.tile_id + " semantic sidecar is invalid or misaligned.");
        }
        semanticIds.add(row.microsoft_feature_id);
      }
      if (semanticIds.size !== featureIds.size) throw new Error(tile.tile_id + " semantic sidecar is incomplete.");

      const businessFeatureIds: string[] = [];
      const businessCategoryCounts: Record<string, number> = {};
      const businessZoningCounts: Record<string, number> = {};
      let businessZonedBuildings = 0;
      if (businessTile) {
        const businessEntry = this.businessTilesById.get(tile.tile_id);
        if (!businessEntry || businessTile.type !== "STLCitywideBusinessSemanticTile"
            || businessTile.schema_version !== "1.0.0" || businessTile.tile_id !== tile.tile_id
            || businessTile.feature_count !== businessEntry.feature_count
            || !Array.isArray(businessTile.features) || businessTile.features.length !== businessEntry.feature_count) {
          this.businessFailed.add(tile.tile_id);
          this.lastBusinessError = tile.tile_id + " business semantic payload identity or feature count is invalid.";
          console.warn(this.lastBusinessError);
          businessTile = null;
        } else {
          const businessIds = new Set<string>();
          for (const row of businessTile.features) {
            if (!row || typeof row.id !== "string" || !featureIds.has(row.id) || businessIds.has(row.id)
                || typeof row.primary_game_category !== "string"
                || !Array.isArray(row.game_categories) || !Array.isArray(row.places)
                || !Array.isArray(row.zoning_categories) || !Array.isArray(row.zoning_districts)
                || !(row.zoning_primary_category === null || typeof row.zoning_primary_category === "string")) {
              this.businessFailed.add(tile.tile_id);
              this.lastBusinessError = tile.tile_id + " business semantic feature is invalid or not aligned to building geometry.";
              console.warn(this.lastBusinessError);
              businessTile = null;
              break;
            }
            businessIds.add(row.id);
          }
          if (businessTile) {
            for (const row of businessTile.features) {
              businessFeatureIds.push(row.id);
              businessCategoryCounts[row.primary_game_category] = (businessCategoryCounts[row.primary_game_category] ?? 0) + 1;
              if (row.zoning_districts.length > 0) businessZonedBuildings += 1;
              for (const category of row.zoning_categories) {
                businessZoningCounts[category] = (businessZoningCounts[category] ?? 0) + 1;
              }
            }
          }
        }
      }

      const semanticById = new Map(semantic.features.map(row => [row.microsoft_feature_id, row]));
      const businessById = new Map((businessTile?.features ?? []).map(row => [row.id, row]));
      const features: PreviewBuildingFeature[] = geometry.features.map(feature => {
        const semanticRow = semanticById.get(feature.id);
        const businessRow = businessById.get(feature.id);
        return {
          id: feature.id,
          geometry: feature.geometry,
          height_m: feature.height?.method === "imagery_ml_estimate" ? feature.height.metres : null,
          height_status: feature.height_status === "imagery_ml_estimate"
            ? "source_tagged_unvalidated"
            : feature.height_status === "quarantined_outlier" ? "quarantined_outlier" : "unknown",
          game_category: businessRow?.primary_game_category ?? null,
          semantic_class: semanticRow?.semantic_class ?? "unknown",
        };
      });
      const layer: PreviewBuildingLayer = {
        type: "STLPreviewBuildingLayer",
        schema_version: "1.0.0",
        feature_count: features.length,
        features,
        source: { attribution: "Microsoft Global ML Building Footprints; Bing Maps imagery contributors" },
        preview_frame: { status: "temporary-simulation-frame-not-production-world-origin" },
      };
      const preview = createBuildingPreview(layer, this.baseY, this.terrainHeightAt);
      const markerFeatures = geometry.features.map(feature => {
        const row = semanticById.get(feature.id);
        const business = businessById.get(feature.id);
        const match = row?.osm_building_semantic_match;
        return {
          id: feature.id,
          geometry: feature.geometry,
          height_m: feature.height?.method === "imagery_ml_estimate" ? feature.height.metres : null,
          semantic_class: row?.semantic_class ?? "unknown",
          building: match?.building ?? null,
          building_use: match?.building_use ?? null,
          business_category: business?.primary_game_category ?? null,
          zoning_primary_category: business?.zoning_primary_category ?? null,
          zoning_categories: business?.zoning_categories ?? [],
        };
      });
      const markers = createBuildingCategoryMarkers(markerFeatures, this.terrainHeightAt, this.baseY);
      preview.group.add(markers.group);
      if (controller.signal.aborted || !this.desired.has(tile.tile_id)) {
        disposeGroup(preview.group);
        return;
      }
      preview.group.name = "citywide-building-tile-" + tile.tile_id;
      this.scene.add(preview.group);
      this.resident.set(tile.tile_id, {
        group: preview.group,
        featureCount: features.length,
        markerCounts: markers.counts,
        businessFeatureIds,
        businessCategoryCounts,
        businessZoningCounts,
        businessZonedBuildings,
      });
      if (businessTile) {
        for (const row of businessTile.features) this.businessSemanticsByBuildingId.set(row.id, row);
        this.businessFailed.delete(tile.tile_id);
      }
      this.failed.delete(tile.tile_id);
    } catch (error) {
      if (!controller.signal.aborted) {
        this.failed.add(tile.tile_id);
        this.lastError = error instanceof Error ? error.message : String(error);
        console.warn("Unable to load citywide building tile.", tile.tile_id, error);
      }
    }
  }

  getBuildingBusinessSemantic(buildingId: string): CitywideBusinessSemanticFeature | null {
    return this.businessSemanticsByBuildingId.get(buildingId) ?? null;
  }

  getStats(): CitywideTileStreamerStats {
    const businessPrimaryCategoryCounts: Record<string, number> = {};
    const businessZoningCategoryCounts: Record<string, number> = {};
    let businessZonedBuildings = 0;
    for (const resident of this.resident.values()) {
      for (const [category, count] of Object.entries(resident.businessCategoryCounts)) {
        businessPrimaryCategoryCounts[category] = (businessPrimaryCategoryCounts[category] ?? 0) + count;
      }
      for (const [category, count] of Object.entries(resident.businessZoningCounts)) {
        businessZoningCategoryCounts[category] = (businessZoningCategoryCounts[category] ?? 0) + count;
      }
      businessZonedBuildings += resident.businessZonedBuildings;
    }
    return {
      residentTiles: this.resident.size,
      residentFeatures: [...this.resident.values()].reduce((sum, item) => sum + item.featureCount, 0),
      inFlight: this.inFlight.size,
      failedTiles: this.failed.size,
      lastError: this.lastError,
      categoryMarkerCounts: [...this.resident.values()].reduce((total, item) => ({
        residential: total.residential + item.markerCounts.residential,
        estimated_residential: total.estimated_residential + item.markerCounts.estimated_residential,
        commercial: total.commercial + item.markerCounts.commercial,
        civic: total.civic + item.markerCounts.civic,
        industrial: total.industrial + item.markerCounts.industrial,
        mixed_use: total.mixed_use + item.markerCounts.mixed_use,
        commercial_zoned: total.commercial_zoned + item.markerCounts.commercial_zoned,
        industrial_zoned: total.industrial_zoned + item.markerCounts.industrial_zoned,
        mixed_zoned: total.mixed_zoned + item.markerCounts.mixed_zoned,
      }), {
        residential: 0, estimated_residential: 0, commercial: 0, civic: 0, industrial: 0,
        mixed_use: 0, commercial_zoned: 0, industrial_zoned: 0, mixed_zoned: 0,
      }),
      businessSemanticBuildings: this.businessSemanticsByBuildingId.size,
      businessFailedTiles: this.businessFailed.size,
      lastBusinessError: this.lastBusinessError,
      businessPrimaryCategoryCounts,
      businessZonedBuildings,
      businessZoningCategoryCounts,
    };
  }

  dispose(): void {
    for (const controller of this.inFlight.values()) controller.abort();
    this.inFlight.clear();
    for (const resident of this.resident.values()) {
      this.scene.remove(resident.group);
      disposeGroup(resident.group);
    }
    this.resident.clear();
    this.businessSemanticsByBuildingId.clear();
    this.businessFailed.clear();
    this.desired.clear();
  }
}
