import {
  Box3, BufferGeometry, Camera, Frustum, Group, Material, Matrix4, Object3D, Vector3,
} from "three";
import {
  createRoadPreview, type PreviewRoadFeature, type PreviewRoadJunction,
} from "./roadPreview";
import type { TerrainHeightSampler } from "./terrainPreview";

interface TileAsset {
  file: string;
  sha256: string;
  bytes: number;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
  compression: "gzip";
}
interface CitywideRoadTileEntry {
  tile_id: string;
  tile_x: number;
  tile_y: number;
  bounds_local_m: [number, number, number, number];
  source_way_count: number;
  fragment_count: number;
  owned_feature_count: number;
  geometry_asset: TileAsset;
}
interface CitywideRoadTileIndex {
  type: "STLPreviewRoadTileIndex";
  schema_version: "1.0.0";
  tile_size_m: number;
  coordinate_reference: { projected: "EPSG:6344"; units: "metres"; axis_order: ["east", "north"] };
  preview_frame: { status: string; anchor_projected_m: [number, number] };
  source: { provider: string; license: "ODbL-1.0" };
  summary: {
    source_way_count: number;
    unique_osm_node_count: number;
    tile_count: number;
    fragment_count: number;
    max_tile_fragment_count: number;
  };
  tiles: CitywideRoadTileEntry[];
}
interface CitywideRoadTileManifest extends CitywideRoadTileIndex {
  index_sha256: string;
}
interface RoadGeometryTile {
  type: "STLPreviewRoadTile";
  schema_version: "1.0.0";
  tile_id: string;
  tile_size_m: number;
  bounds_local_m: [number, number, number, number];
  feature_count: number;
  source_way_count: number;
  preview_frame: { status: string; projected_crs: "EPSG:6344"; anchor_projected_m: [number, number] };
  junctions?: PreviewRoadJunction[];
  features: Array<PreviewRoadFeature & {
    source_way_id: string;
    source_object_id: string;
    owner_tile_id: string;
    boundary_relation?: string;
  }>;
}

const BASE_URL = "./data/citywide-road-tiles/";
const MAX_RESIDENT_TILES = 16;
const MAX_RESIDENT_FRAGMENTS = 12000;
const MAX_IN_FLIGHT = 2;
const UPDATE_INTERVAL_MS = 250;
const MAX_STREAM_DISTANCE_M = 1800;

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
    throw new Error("Citywide road tile has unsafe asset integrity metadata.");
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

export async function loadCitywideRoadTileIndex(): Promise<CitywideRoadTileIndex> {
  const response = await fetch(BASE_URL + "manifest.json", { cache: "no-cache" });
  if (!response.ok) throw new Error("Citywide road tile manifest request failed: HTTP " + response.status);
  const manifest = await response.json() as CitywideRoadTileManifest;
  if (manifest.type !== "STLPreviewRoadTileIndex" || manifest.schema_version !== "1.0.0"
      || manifest.coordinate_reference?.projected !== "EPSG:6344"
      || manifest.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
      || manifest.source?.provider !== "OpenStreetMap contributors"
      || manifest.source?.license !== "ODbL-1.0"
      || !Number.isFinite(manifest.tile_size_m) || manifest.tile_size_m < 250
      || !Array.isArray(manifest.tiles) || manifest.tiles.length === 0
      || manifest.tiles.length !== manifest.summary?.tile_count
      || !Number.isSafeInteger(manifest.summary?.source_way_count) || manifest.summary.source_way_count <= 0
      || !Number.isSafeInteger(manifest.summary?.unique_osm_node_count) || manifest.summary.unique_osm_node_count <= 0
      || !Number.isSafeInteger(manifest.summary?.fragment_count) || manifest.summary.fragment_count <= 0
      || !Array.isArray(manifest.preview_frame.anchor_projected_m)
      || manifest.preview_frame.anchor_projected_m.length !== 2
      || manifest.preview_frame.anchor_projected_m.some(value => !Number.isFinite(value))
      || !/^[0-9a-f]{64}$/.test(manifest.index_sha256)) {
    throw new Error("Unsupported or inconsistent citywide road tile manifest.");
  }

  const indexResponse = await fetch(BASE_URL + "road-tile-index.json", { cache: "no-cache" });
  if (!indexResponse.ok) throw new Error("Citywide road tile index request failed: HTTP " + indexResponse.status);
  const indexBytes = new Uint8Array(await indexResponse.arrayBuffer());
  if (await sha256(indexBytes) !== manifest.index_sha256) {
    throw new Error("Citywide road tile index checksum mismatch.");
  }
  const index = JSON.parse(new TextDecoder().decode(indexBytes)) as CitywideRoadTileIndex;
  if (index.type !== manifest.type || index.schema_version !== manifest.schema_version
      || index.tile_size_m !== manifest.tile_size_m
      || index.tiles.length !== manifest.tiles.length
      || JSON.stringify(index.tiles) !== JSON.stringify(manifest.tiles)
      || JSON.stringify(index.summary) !== JSON.stringify(manifest.summary)
      || JSON.stringify(index.preview_frame) !== JSON.stringify(manifest.preview_frame)
      || JSON.stringify(index.source) !== JSON.stringify(manifest.source)) {
    throw new Error("Citywide road tile manifest and index disagree.");
  }
  if (index.summary.fragment_count !== index.tiles.reduce((sum, tile) => sum + tile.fragment_count, 0)
      || index.summary.source_way_count !== index.tiles.reduce((sum, tile) => sum + tile.owned_feature_count, 0)) {
    throw new Error("Citywide road tile aggregate counts are invalid.");
  }

  const ids = new Set<string>();
  for (const tile of index.tiles) {
    if (!tile || typeof tile.tile_id !== "string" || ids.has(tile.tile_id)
        || !Number.isInteger(tile.tile_x) || !Number.isInteger(tile.tile_y)
        || tile.tile_id !== "preview-roads/" + tile.tile_x + "/" + tile.tile_y
        || !Array.isArray(tile.bounds_local_m) || tile.bounds_local_m.length !== 4
        || tile.bounds_local_m.some(value => !Number.isFinite(value))
        || tile.bounds_local_m[0] !== tile.tile_x * index.tile_size_m
        || tile.bounds_local_m[1] !== tile.tile_y * index.tile_size_m
        || tile.bounds_local_m[2] !== (tile.tile_x + 1) * index.tile_size_m
        || tile.bounds_local_m[3] !== (tile.tile_y + 1) * index.tile_size_m
        || !Number.isSafeInteger(tile.fragment_count) || tile.fragment_count <= 0
        || !Number.isSafeInteger(tile.source_way_count) || tile.source_way_count <= 0
        || !Number.isSafeInteger(tile.owned_feature_count) || tile.owned_feature_count < 0) {
      throw new Error("Citywide road tile index contains an invalid tile entry.");
    }
    ids.add(tile.tile_id);
    safeAssetUrl(tile.geometry_asset);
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

export interface CitywideRoadTileStreamerStats {
  residentTiles: number;
  residentFragments: number;
  inFlight: number;
  failedTiles: number;
  lastError: string | null;
  skippedNoDataEdges: number;
}

export class CitywideRoadTileStreamer {
  private readonly resident = new Map<string, { group: Group; fragmentCount: number; skippedEdgeCount: number }>();
  private readonly inFlight = new Map<string, AbortController>();
  private readonly failed = new Set<string>();
  private readonly frustum = new Frustum();
  private readonly viewProjection = new Matrix4();
  private lastUpdate = -Infinity;
  private desired = new Set<string>();
  private lastError: string | null = null;
  private skippedNoDataEdges = 0;
  private disposed = false;

  constructor(
    private readonly scene: Group,
    private readonly index: CitywideRoadTileIndex,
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
        new Vector3(east, this.baseY + this.terrainMaxElevation + 20, -south),
      );
      const center = new Vector3((west + east) / 2, this.baseY + 10, -(south + north) / 2);
      return { tile, bounds, distanceSq: center.distanceToSquared(camera.position) };
    }).filter(item => this.frustum.intersectsBox(item.bounds)
      || item.distanceSq < MAX_STREAM_DISTANCE_M * MAX_STREAM_DISTANCE_M)
      .sort((a, b) => a.distanceSq - b.distanceSq || a.tile.tile_id.localeCompare(b.tile.tile_id));

    const selected: CitywideRoadTileEntry[] = [];
    let fragmentBudget = 0;
    for (const candidate of candidates) {
      if (selected.length >= MAX_RESIDENT_TILES) break;
      if (fragmentBudget + candidate.tile.fragment_count > MAX_RESIDENT_FRAGMENTS) continue;
      selected.push(candidate.tile);
      fragmentBudget += candidate.tile.fragment_count;
    }
    const desired = new Set(selected.map(tile => tile.tile_id));
    this.desired = desired;

    for (const [tileId, controller] of this.inFlight) {
      if (!desired.has(tileId)) {
        controller.abort();
        this.inFlight.delete(tileId);
      }
    }

    for (const [tileId, resident] of this.resident) {
      if (!desired.has(tileId)) {
        this.scene.remove(resident.group);
        disposeGroup(resident.group);
        this.resident.delete(tileId);
        this.skippedNoDataEdges -= resident.skippedEdgeCount;
      }
    }

    for (const tile of selected) {
      if (this.resident.has(tile.tile_id) || this.inFlight.has(tile.tile_id) || this.failed.has(tile.tile_id)) continue;
      if (this.inFlight.size >= MAX_IN_FLIGHT) break;
      this.load(tile);
    }
  }

  getStats(): CitywideRoadTileStreamerStats {
    return {
      residentTiles: this.resident.size,
      residentFragments: [...this.resident.values()].reduce((sum, tile) => sum + tile.fragmentCount, 0),
      inFlight: this.inFlight.size,
      failedTiles: this.failed.size,
      lastError: this.lastError,
      skippedNoDataEdges: this.skippedNoDataEdges,
    };
  }

  dispose(): void {
    for (const controller of this.inFlight.values()) controller.abort();
    this.inFlight.clear();
    this.disposed = true;
    for (const resident of this.resident.values()) {
      this.scene.remove(resident.group);
      disposeGroup(resident.group);
    }
    this.resident.clear();
    this.skippedNoDataEdges = 0;
  }

  private load(tile: CitywideRoadTileEntry): void {
    const controller = new AbortController();
    this.inFlight.set(tile.tile_id, controller);
    void this.loadTile(tile, controller.signal)
      .then(payload => {
        if (!this.desired.has(tile.tile_id) || controller.signal.aborted || this.disposed) return;
        const preview = createRoadPreview({
          type: "STLPreviewRoadLayer",
          schema_version: "1.0.0",
          feature_count: payload.features.length,
          features: payload.features,
          junctions: payload.junctions,
        }, this.baseY, this.terrainHeightAt);
        preview.group.name = "citywide-osm-road-tile-" + tile.tile_id.replaceAll("/", "-");
        this.scene.add(preview.group);
        this.resident.set(tile.tile_id, {
          group: preview.group,
          fragmentCount: payload.features.length,
          skippedEdgeCount: preview.skippedEdgeCount,
        });
        this.skippedNoDataEdges += preview.skippedEdgeCount;
        this.lastError = null;
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        this.failed.add(tile.tile_id);
        this.lastError = error instanceof Error ? error.message : String(error);
        console.error("Unable to load citywide OSM road tile " + tile.tile_id, error);
      })
      .finally(() => {
        if (this.inFlight.get(tile.tile_id) === controller) this.inFlight.delete(tile.tile_id);
      });
  }

  private async loadTile(tile: CitywideRoadTileEntry, signal: AbortSignal): Promise<{ features: PreviewRoadFeature[]; junctions: PreviewRoadJunction[] }> {
    const payload = await fetchPayload<RoadGeometryTile>(tile.geometry_asset, tile.tile_id, signal);
    if (payload.type !== "STLPreviewRoadTile" || payload.schema_version !== "1.0.0"
        || payload.tile_id !== tile.tile_id || payload.tile_size_m !== this.index.tile_size_m
        || JSON.stringify(payload.bounds_local_m) !== JSON.stringify(tile.bounds_local_m)
        || payload.feature_count !== tile.fragment_count
        || payload.source_way_count !== tile.source_way_count
        || payload.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
        || payload.preview_frame.projected_crs !== "EPSG:6344"
        || Math.abs(payload.preview_frame.anchor_projected_m[0] - this.index.preview_frame.anchor_projected_m[0]) > 0.01
        || Math.abs(payload.preview_frame.anchor_projected_m[1] - this.index.preview_frame.anchor_projected_m[1]) > 0.01
        || !Array.isArray(payload.features) || payload.features.length !== tile.fragment_count) {
      throw new Error("Citywide OSM road tile schema, identity, or aggregate counts are invalid.");
    }
    const seen = new Set<string>();
    const sourceWayIds = new Set<string>();
    for (const feature of payload.features) {
      if (!feature || typeof feature.id !== "string" || !feature.id
          || seen.has(feature.id) || typeof feature.source_way_id !== "string"
          || typeof feature.road_class !== "string" || !feature.road_class
          || !feature.geometry || !["LineString", "MultiLineString"].includes(feature.geometry.type)
          || typeof feature.owner_tile_id !== "string") {
        throw new Error("Citywide OSM road tile contains an invalid feature fragment.");
      }
      seen.add(feature.id);
      sourceWayIds.add(feature.source_way_id);
      const paths = feature.geometry.type === "LineString"
        ? [feature.geometry.coordinates] : feature.geometry.coordinates;
      for (const path of paths) {
        if (!Array.isArray(path) || path.length < 2 || path.some(point =>
          !Array.isArray(point) || point.length < 2
          || !Number.isFinite(point[0]) || !Number.isFinite(point[1]))) {
          throw new Error("Citywide OSM road tile contains invalid line coordinates.");
        }
        for (const point of path) {
          const [west, south, east, north] = tile.bounds_local_m;
          if (point[0] < west - 1e-4 || point[0] > east + 1e-4
              || point[1] < south - 1e-4 || point[1] > north + 1e-4) {
            throw new Error("Citywide OSM road fragment escapes its tile bounds.");
          }
        }
      }
    }
    if (sourceWayIds.size !== tile.source_way_count) {
      throw new Error("Citywide OSM road tile source way count is inconsistent.");
    }
    const junctions = (payload.junctions ?? []).flatMap(junction => {
      if (!junction || typeof junction.id !== "string" || !junction.id
          || !Array.isArray(junction.position_local_m) || junction.position_local_m.length !== 2
          || junction.position_local_m.some(value => !Number.isFinite(value))
          || !Number.isSafeInteger(junction.source_node_id) || !Number.isSafeInteger(junction.connecting_way_count)
          || junction.connecting_way_count < 2) {
        throw new Error("Citywide OSM road tile contains invalid junction metadata.");
      }
      // Older source packages contain circular radius records. Ignore them rather
      // than rendering the pulse artifact; the next source rebuild emits polygons.
      if (!Array.isArray(junction.polygon_local_m)) return [];
      if (junction.polygon_local_m.length < 3 || junction.polygon_local_m.length > 16
          || junction.polygon_local_m.some(point => !Array.isArray(point) || point.length !== 2 || point.some(value => !Number.isFinite(value)))) {
        throw new Error("Citywide OSM road tile contains invalid junction polygon geometry.");
      }
      return [junction];
    });
    return {
      features: payload.features.map(feature => ({
        id: feature.id,
        geometry: feature.geometry,
        road_class: feature.road_class,
        name: feature.name,
        width: feature.width,
        lanes: feature.lanes,
        bridge: feature.bridge,
        tunnel: feature.tunnel,
        layer: feature.layer,
      })),
      junctions,
    };
  }

}
