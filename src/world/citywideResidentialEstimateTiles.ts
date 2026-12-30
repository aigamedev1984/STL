import {
  Box3, BufferGeometry, Camera, Frustum, Group, Material, Matrix4, Object3D, Vector3,
} from "three";
import {
  createBuildingPreview,
  type PreviewBuildingFeature,
  type PreviewBuildingLayer,
} from "./buildingPreview";
import type { TerrainHeightSampler } from "./terrainPreview";
import { createBuildingCategoryMarkers } from "./buildingCategoryMarkers";

interface TileAsset {
  file: string;
  sha256: string;
  bytes: number;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
  compression: "gzip";
}
interface ResidentialEstimateTileEntry {
  tile_id: string;
  tile_x: number;
  tile_y: number;
  bounds_local_m: [number, number, number, number];
  feature_count: number;
  geometry_asset: TileAsset;
  semantic_asset: TileAsset;
}
export interface CitywideResidentialEstimateTileIndex {
  type: "STLResidentialEstimateTileIndex";
  schema_version: "1.0.0";
  tile_size_m: number;
  coordinate_reference: {
    projected: "EPSG:6344";
    units: "metres";
    axis_order: ["east", "north"];
  };
  preview_frame: {
    status: "temporary-simulation-frame-not-production-world-origin";
    anchor_projected_m: [number, number];
  };
  source: {
    provider: string;
    release: string;
    license: "ODbL-1.0";
    attribution: string;
  };
  tiles: ResidentialEstimateTileEntry[];
  summary: { tile_count: number; feature_count: number };
}
interface ResidentialEstimateTileManifest extends CitywideResidentialEstimateTileIndex {
  index_sha256: string;
  package_status: string;
}
interface GeometryTile {
  type: "STLResidentialEstimateGeometryTile";
  schema_version: "1.0.0";
  tile_id: string;
  feature_count: number;
  preview_frame: { status: string };
  features: Array<{
    id: string;
    geometry: PreviewBuildingFeature["geometry"];
    height: { metres: number; method: string; confidence: string; review_state: string };
    height_status: "estimated_residential";
  }>;
}
interface SemanticTile {
  type: "STLResidentialEstimateSemanticTile";
  schema_version: "1.0.0";
  tile_id: string;
  feature_count: number;
  license: "ODbL-1.0";
  features: Array<{
    feature_id: string;
    source_feature_id: string;
    source_provider: string;
    source_release: string;
    source_license: "ODbL-1.0";
    source_original_license: string;
    source_attribution: string;
    source_validation_method: string;
    source_tier: "ornl_manual_2024" | "legacy_nga_unverified_2012";
    source_image_date: string | null;
    occupancy_class: string;
    gap_review_class: string;
    estimated_storeys: number;
    estimated_roof_type: string;
    estimate_method: string;
    estimate_confidence: number;
    estimate_model_version: string;
    estimate_status: "approximate_not_measured";
  }>;
}

const BASE_URL = "./data/citywide-residential-estimates/";
const MAX_RESIDENT_TILES = 8;
const MAX_RESIDENT_FEATURES = 3500;
const MAX_IN_FLIGHT = 2;
const UPDATE_INTERVAL_MS = 250;
const MAX_ESTIMATED_HEIGHT_M = 12;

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
    throw new Error("Residential estimate tile has unsafe asset integrity metadata.");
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

export async function loadCitywideResidentialEstimateTileIndex(): Promise<CitywideResidentialEstimateTileIndex> {
  const response = await fetch(BASE_URL + "manifest.json", { cache: "no-cache" });
  if (!response.ok) throw new Error("Citywide residential estimate manifest request failed: HTTP " + response.status);
  const manifest = await response.json() as ResidentialEstimateTileManifest;
  if (manifest.type !== "STLResidentialEstimateTileIndex" || manifest.schema_version !== "1.0.0"
      || manifest.coordinate_reference?.projected !== "EPSG:6344"
      || manifest.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
      || manifest.source?.license !== "ODbL-1.0"
      || manifest.package_status !== "approximate_residential_layer_separate_from_observed_source_layers"
      || !Number.isFinite(manifest.tile_size_m) || manifest.tile_size_m < 250
      || !Array.isArray(manifest.tiles) || manifest.tiles.length === 0
      || manifest.tiles.length !== manifest.summary?.tile_count
      || !/^[0-9a-f]{64}$/.test(manifest.index_sha256)) {
    throw new Error("Unsupported or inconsistent citywide residential estimate manifest.");
  }
  const indexResponse = await fetch(BASE_URL + "residential-estimate-tile-index.json", { cache: "no-cache" });
  if (!indexResponse.ok) throw new Error("Citywide residential estimate index request failed: HTTP " + indexResponse.status);
  const indexBytes = new Uint8Array(await indexResponse.arrayBuffer());
  if (await sha256(indexBytes) !== manifest.index_sha256) {
    throw new Error("Citywide residential estimate tile index checksum mismatch.");
  }
  const index = JSON.parse(new TextDecoder().decode(indexBytes)) as CitywideResidentialEstimateTileIndex;
  if (index.type !== manifest.type || index.schema_version !== manifest.schema_version
      || index.tile_size_m !== manifest.tile_size_m
      || index.tiles.length !== manifest.tiles.length
      || JSON.stringify(index.tiles) !== JSON.stringify(manifest.tiles)
      || JSON.stringify(index.summary) !== JSON.stringify(manifest.summary)
      || index.source?.license !== "ODbL-1.0"
      || index.summary?.feature_count !== index.tiles.reduce((sum, tile) => sum + tile.feature_count, 0)) {
    throw new Error("Citywide residential estimate index and manifest disagree.");
  }
  const ids = new Set<string>();
  for (const tile of index.tiles) {
    if (!tile || typeof tile.tile_id !== "string" || ids.has(tile.tile_id)
        || !Number.isInteger(tile.tile_x) || !Number.isInteger(tile.tile_y)
        || tile.tile_id !== "preview-residential-estimates/" + tile.tile_x + "/" + tile.tile_y
        || !Array.isArray(tile.bounds_local_m) || tile.bounds_local_m.length !== 4
        || tile.bounds_local_m.some(value => !Number.isFinite(value))
        || tile.feature_count <= 0 || !Number.isSafeInteger(tile.feature_count)) {
      throw new Error("Citywide residential estimate index contains an invalid tile entry.");
    }
    ids.add(tile.tile_id);
    safeAssetUrl(tile.geometry_asset);
    safeAssetUrl(tile.semantic_asset);
  }
  return index;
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

export interface CitywideResidentialEstimateStats {
  residentTiles: number;
  residentFeatures: number;
  inFlight: number;
  failedTiles: number;
  estimatedResidentialMarkers: number;
  lastError: string | null;
}

export class CitywideResidentialEstimateTileStreamer {
  private readonly resident = new Map<string, {
    group: Group; featureCount: number; markerCount: number;
  }>();
  private readonly inFlight = new Map<string, AbortController>();
  private readonly failed = new Set<string>();
  private readonly frustum = new Frustum();
  private readonly viewProjection = new Matrix4();
  private lastUpdate = -Infinity;
  private desired = new Set<string>();
  private lastError: string | null = null;

  constructor(
    private readonly scene: Group,
    private readonly index: CitywideResidentialEstimateTileIndex,
    private readonly terrainHeightAt: TerrainHeightSampler,
    private readonly baseY = -8.5,
    private readonly terrainMinElevation = -120,
    private readonly terrainMaxElevation = 80,
  ) {}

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
        new Vector3(east, this.baseY + this.terrainMaxElevation + MAX_ESTIMATED_HEIGHT_M + 20, -south),
      );
      const center = new Vector3((west + east) / 2, this.baseY + 20, -(south + north) / 2);
      return { tile, bounds, distanceSq: center.distanceToSquared(camera.position) };
    }).filter(item => this.frustum.intersectsBox(item.bounds) || item.distanceSq < 1800 * 1800)
      .sort((a, b) => a.distanceSq - b.distanceSq || a.tile.tile_id.localeCompare(b.tile.tile_id));

    const selected: ResidentialEstimateTileEntry[] = [];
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
      }
    }
    for (const [tileId, controller] of this.inFlight) {
      if (!this.desired.has(tileId)) controller.abort();
    }
    this.startLoads(selected);
  }

  private startLoads(selected: ResidentialEstimateTileEntry[]): void {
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

  private async loadTile(tile: ResidentialEstimateTileEntry, controller: AbortController): Promise<void> {
    try {
      const [geometry, semantic] = await Promise.all([
        fetchPayload<GeometryTile>(tile.geometry_asset, tile.tile_id + " geometry", controller.signal),
        fetchPayload<SemanticTile>(tile.semantic_asset, tile.tile_id + " semantic sidecar", controller.signal),
      ]);
      if (controller.signal.aborted || !this.desired.has(tile.tile_id)) return;
      if (geometry.type !== "STLResidentialEstimateGeometryTile" || geometry.schema_version !== "1.0.0"
          || geometry.tile_id !== tile.tile_id || geometry.feature_count !== tile.feature_count
          || geometry.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
          || !Array.isArray(geometry.features) || geometry.features.length !== tile.feature_count
          || semantic.type !== "STLResidentialEstimateSemanticTile" || semantic.schema_version !== "1.0.0"
          || semantic.tile_id !== tile.tile_id || semantic.license !== "ODbL-1.0"
          || semantic.feature_count !== tile.feature_count || !Array.isArray(semantic.features)
          || semantic.features.length !== tile.feature_count) {
        throw new Error(tile.tile_id + " payload identity or feature counts are invalid.");
      }
      const featureIds = new Set(geometry.features.map(feature => feature.id));
      if (featureIds.size !== geometry.features.length
          || geometry.features.some(feature => typeof feature.id !== "string"
            || !feature.id.startsWith("fema-usa-structures:")
            || feature.height_status !== "estimated_residential"
            || !Number.isFinite(feature.height?.metres)
            || feature.height.metres < 3.4 || feature.height.metres > MAX_ESTIMATED_HEIGHT_M
            || feature.height.review_state !== "approximate_not_measured")) {
        throw new Error(tile.tile_id + " contains invalid residential estimate geometry or height.");
      }
      const semanticIds = new Set<string>();
      for (const row of semantic.features) {
        if (!featureIds.has(row.feature_id) || semanticIds.has(row.feature_id)
            || "geometry" in row || row.source_license !== "ODbL-1.0"
              || !(row.source_tier === "ornl_manual_2024" && row.source_validation_method === "Manual"
              || row.source_tier === "legacy_nga_unverified_2012" && row.source_validation_method === "Unverified")
            || row.estimate_status !== "approximate_not_measured"
            || !Number.isFinite(row.estimate_confidence) || row.estimate_confidence <= 0 || row.estimate_confidence > 1) {
          throw new Error(tile.tile_id + " residential estimate semantic sidecar is invalid or misaligned.");
        }
        semanticIds.add(row.feature_id);
      }
      if (semanticIds.size !== featureIds.size) throw new Error(tile.tile_id + " semantic sidecar is incomplete.");

      const semanticById = new Map(semantic.features.map(row => [row.feature_id, row]));
      const parent = new Group();
      let renderedFeatureCount = 0;
      for (const tier of ["ornl_manual_2024", "legacy_nga_unverified_2012"] as const) {
        const features: PreviewBuildingFeature[] = geometry.features
          .filter(feature => semanticById.get(feature.id)?.source_tier === tier)
          .map(feature => ({
            id: feature.id,
            geometry: feature.geometry,
            height_m: feature.height.metres,
            height_status: "estimated_residential",
          }));
        if (features.length === 0) continue;
        const layer: PreviewBuildingLayer = {
          type: "STLPreviewBuildingLayer",
          schema_version: "0.1.0",
          feature_count: features.length,
          features,
          source: {
            kind: tier === "legacy_nga_unverified_2012" ? "estimated_residential_legacy" : "estimated_residential",
            attribution: "National Geospatial-Intelligence Agency; Oak Ridge National Laboratory; FEMA Geospatial Response Office; ODbL-1.0",
            release: "2025-09-13",
          },
          preview_frame: { status: "temporary-simulation-frame-not-production-world-origin" },
        };
        const preview = createBuildingPreview(layer, this.baseY, this.terrainHeightAt);
        parent.add(preview.group);
        renderedFeatureCount += features.length;
      }
      const markers = createBuildingCategoryMarkers(
        geometry.features.map(feature => ({
          id: feature.id,
          geometry: feature.geometry,
          height_m: feature.height.metres,
          semantic_class: "estimated_residential",
          building: null,
          building_use: null,
        })),
        this.terrainHeightAt,
        this.baseY,
      );
      parent.add(markers.group);
      const markerCount = markers.counts.estimated_residential;
      if (controller.signal.aborted || !this.desired.has(tile.tile_id)) {
        disposeGroup(parent);
        return;
      }
      parent.name = "citywide-residential-estimate-tile-" + tile.tile_id;
      this.scene.add(parent);
      this.resident.set(tile.tile_id, {
        group: parent, featureCount: renderedFeatureCount, markerCount,
      });
      this.failed.delete(tile.tile_id);
    } catch (error) {
      if (!controller.signal.aborted) {
        this.failed.add(tile.tile_id);
        this.lastError = error instanceof Error ? error.message : String(error);
        console.warn("Unable to load citywide residential estimate tile.", tile.tile_id, error);
      }
    }
  }

  getStats(): CitywideResidentialEstimateStats {
    return {
      residentTiles: this.resident.size,
      residentFeatures: [...this.resident.values()].reduce((sum, item) => sum + item.featureCount, 0),
      inFlight: this.inFlight.size,
      failedTiles: this.failed.size,
      estimatedResidentialMarkers: [...this.resident.values()].reduce((sum, item) => sum + item.markerCount, 0),
      lastError: this.lastError,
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
    this.desired.clear();
  }
}
