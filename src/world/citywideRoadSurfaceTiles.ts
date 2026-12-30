import {
  Box3, BufferAttribute, BufferGeometry, Camera, Frustum, Group, Material,
  Matrix4, Mesh, MeshStandardMaterial, Object3D, Vector3,
} from "three";

interface TileAsset {
  file: string;
  sha256: string;
  bytes: number;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
  compression: "gzip";
}
export interface CitywideRoadSurfaceTileEntry {
  tile_id: string;
  tile_x: number;
  tile_y: number;
  bounds_local_m: [number, number, number, number];
  surface_count: number;
  triangle_count: number;
  vertex_count: number;
  geometry_asset: TileAsset;
}
export interface CitywideRoadSurfaceTileIndex {
  type: "STLCitywideRoadSurfaceTileIndex";
  schema_version: "1.0.0";
  tile_size_m: number;
  coordinate_reference: {
    projected: "EPSG:6344";
    units: "metres";
    axis_order: ["east", "north"];
    vertical: string;
  };
  preview_frame: { status: string; anchor_projected_m: [number, number] };
  source: {
    provider: "OpenStreetMap contributors";
    license: "ODbL-1.0";
    conformance_manifest_sha256: string;
    terrain_header_sha256: string;
    terrain_binary_gzip_sha256: string;
  };
  summary: {
    tile_count: number;
    surface_count: number;
    triangle_count: number;
    vertex_count: number;
    source_corridor_count: number;
    rendered_source_corridor_count: number;
    source_ground_surface_count: number;
    omitted_ground_surface_count: number;
    omitted_ground_source_corridor_count: number;
    omitted_ground_area_m2: number;
    source_ground_area_m2: number;
    emitted_ground_area_m2: number;
    max_tile_triangle_count: number;
    ground_coverage_complete: boolean;
    outside_terrain_grid_omitted_area_m2: number;
  };
  tiles: CitywideRoadSurfaceTileEntry[];
}
interface CitywideRoadSurfaceTileManifest extends CitywideRoadSurfaceTileIndex {
  index_sha256: string;
  omitted_ground_asset: TileAsset & { record_count: number };
}
interface RoadSurfaceTilePayload {
  type: "STLCitywideRoadSurfaceTile";
  schema_version: "1.0.0";
  tile_id: string;
  tile_x: number;
  tile_y: number;
  tile_size_m: number;
  bounds_local_m: [number, number, number, number];
  preview_frame: { status: string; projected_crs: "EPSG:6344"; anchor_projected_m: [number, number] };
  surface_count: number;
  triangle_count: number;
  vertex_count: number;
  positions_east_up_minus_north: number[];
  surfaces: Array<{
    surface_id: string;
    grade_group_key: string;
    source_corridor_ids: string[];
    start_vertex: number;
    vertex_count: number;
  }>;
}

const BASE_URL = "./data/citywide-road-surface-tiles/";
const MAX_RESIDENT_TILES = 16;
const MAX_RESIDENT_TRIANGLES = 650_000;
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
    throw new Error("Citywide road surface tile has unsafe asset integrity metadata.");
  }
  return BASE_URL + asset.file + "?sha256=" + asset.sha256;
}

async function fetchTextAsset(asset: TileAsset, label: string): Promise<string> {
  const response = await fetch(safeAssetUrl(asset), { cache: "force-cache" });
  if (!response.ok) throw new Error(label + " request failed: HTTP " + response.status);
  const compressed = new Uint8Array(await response.arrayBuffer());
  if (compressed.byteLength !== asset.bytes || await sha256(compressed) !== asset.sha256) {
    throw new Error(label + " compressed integrity check failed.");
  }
  const buffer = compressed.buffer.slice(compressed.byteOffset, compressed.byteOffset + compressed.byteLength) as ArrayBuffer;
  const raw = new Uint8Array(await new Response(
    new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip")),
  ).arrayBuffer());
  if (raw.byteLength !== asset.uncompressed_bytes || await sha256(raw) !== asset.uncompressed_sha256) {
    throw new Error(label + " decompressed integrity check failed.");
  }
  return new TextDecoder().decode(raw);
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

export async function loadCitywideRoadSurfaceTileIndex(): Promise<CitywideRoadSurfaceTileIndex> {
  const response = await fetch(BASE_URL + "manifest.json", { cache: "no-cache" });
  if (!response.ok) throw new Error("Citywide road surface tile manifest request failed: HTTP " + response.status);
  const manifest = await response.json() as CitywideRoadSurfaceTileManifest;
  if (manifest.type !== "STLCitywideRoadSurfaceTileIndex" || manifest.schema_version !== "1.0.0"
      || manifest.coordinate_reference?.projected !== "EPSG:6344"
      || manifest.coordinate_reference?.axis_order?.[0] !== "east"
      || manifest.coordinate_reference?.axis_order?.[1] !== "north"
      || manifest.preview_frame?.status !== "temporary-simulation-frame-not-production-world-origin"
      || manifest.source?.provider !== "OpenStreetMap contributors"
      || manifest.source?.license !== "ODbL-1.0"
      || !Number.isFinite(manifest.tile_size_m) || manifest.tile_size_m !== 500
      || !Array.isArray(manifest.tiles) || manifest.tiles.length === 0
      || manifest.tiles.length !== manifest.summary?.tile_count
      || !Array.isArray(manifest.preview_frame.anchor_projected_m)
      || manifest.preview_frame.anchor_projected_m.length !== 2
      || manifest.preview_frame.anchor_projected_m.some(value => !Number.isFinite(value))
      || !Number.isSafeInteger(manifest.summary?.triangle_count) || manifest.summary.triangle_count <= 0
      || !Number.isSafeInteger(manifest.summary?.max_tile_triangle_count)
      || manifest.summary.max_tile_triangle_count <= 0
      || manifest.summary.max_tile_triangle_count > MAX_RESIDENT_TRIANGLES
      || !Number.isSafeInteger(manifest.summary?.source_corridor_count)
      || !Number.isSafeInteger(manifest.summary?.rendered_source_corridor_count)
      || manifest.summary.rendered_source_corridor_count <= 0
      || manifest.summary.source_corridor_count < manifest.summary.rendered_source_corridor_count
      || !Number.isSafeInteger(manifest.summary?.source_ground_surface_count)
      || !Number.isSafeInteger(manifest.summary?.omitted_ground_surface_count)
      || manifest.summary.omitted_ground_surface_count < 0
      || manifest.summary.source_ground_surface_count !== manifest.summary.surface_count + manifest.summary.omitted_ground_surface_count
      || !Number.isSafeInteger(manifest.summary?.omitted_ground_source_corridor_count)
      || manifest.summary.omitted_ground_source_corridor_count < 0
      || !Number.isFinite(manifest.summary?.omitted_ground_area_m2)
      || manifest.summary.omitted_ground_area_m2 < 0
      || !Number.isFinite(manifest.summary?.source_ground_area_m2)
      || manifest.summary.source_ground_area_m2 <= 0
      || !Number.isFinite(manifest.summary?.emitted_ground_area_m2)
      || manifest.summary.emitted_ground_area_m2 < 0
      || Math.abs(manifest.summary.emitted_ground_area_m2 + manifest.summary.omitted_ground_area_m2
        - manifest.summary.source_ground_area_m2) > Math.max(1e-6, manifest.summary.source_ground_area_m2 * 1e-8)
      || manifest.summary.omitted_ground_area_m2 / manifest.summary.source_ground_area_m2 > 0.005
      || typeof manifest.summary?.ground_coverage_complete !== "boolean"
      || !manifest.omitted_ground_asset || !Number.isSafeInteger(manifest.omitted_ground_asset.record_count)
      || manifest.omitted_ground_asset.record_count !== manifest.summary.omitted_ground_surface_count
      || !Number.isSafeInteger(manifest.summary?.vertex_count) || manifest.summary.vertex_count !== manifest.summary.triangle_count * 3
      || !/^[0-9a-f]{64}$/.test(manifest.index_sha256)) {
    throw new Error("Unsupported or inconsistent citywide road surface tile manifest.");
  }
  const indexResponse = await fetch(BASE_URL + "road-surface-tile-index.json", { cache: "no-cache" });
  if (!indexResponse.ok) throw new Error("Citywide road surface tile index request failed: HTTP " + indexResponse.status);
  const indexBytes = new Uint8Array(await indexResponse.arrayBuffer());
  if (await sha256(indexBytes) !== manifest.index_sha256) {
    throw new Error("Citywide road surface tile index checksum mismatch.");
  }
  const index = JSON.parse(new TextDecoder().decode(indexBytes)) as CitywideRoadSurfaceTileIndex;
  if (index.type !== manifest.type || index.schema_version !== manifest.schema_version
      || index.tile_size_m !== manifest.tile_size_m
      || JSON.stringify(index.tiles) !== JSON.stringify(manifest.tiles)
      || JSON.stringify(index.summary) !== JSON.stringify(manifest.summary)
      || JSON.stringify(index.preview_frame) !== JSON.stringify(manifest.preview_frame)
      || JSON.stringify(index.coordinate_reference) !== JSON.stringify(manifest.coordinate_reference)
      || JSON.stringify(index.source) !== JSON.stringify(manifest.source)) {
    throw new Error("Citywide road surface manifest and index disagree.");
  }
  const ids = new Set<string>();
  for (const tile of index.tiles) {
    if (!tile || typeof tile.tile_id !== "string" || ids.has(tile.tile_id)
        || !Number.isInteger(tile.tile_x) || !Number.isInteger(tile.tile_y)
        || tile.tile_id !== "road-surfaces/" + tile.tile_x + "/" + tile.tile_y
        || JSON.stringify(tile.bounds_local_m) !== JSON.stringify([
          tile.tile_x * index.tile_size_m, tile.tile_y * index.tile_size_m,
          (tile.tile_x + 1) * index.tile_size_m, (tile.tile_y + 1) * index.tile_size_m,
        ])
        || !Number.isSafeInteger(tile.triangle_count) || tile.triangle_count <= 0
        || tile.triangle_count > manifest.summary.max_tile_triangle_count
        || tile.triangle_count > MAX_RESIDENT_TRIANGLES
        || tile.vertex_count !== tile.triangle_count * 3
        || !Number.isSafeInteger(tile.surface_count) || tile.surface_count <= 0) {
      throw new Error("Citywide road surface tile index contains an invalid tile entry.");
    }
    ids.add(tile.tile_id);
    safeAssetUrl(tile.geometry_asset);
  }
  if (index.summary.vertex_count !== index.tiles.reduce((sum, tile) => sum + tile.vertex_count, 0)
      || index.summary.triangle_count !== index.tiles.reduce((sum, tile) => sum + tile.triangle_count, 0)
      || index.summary.surface_count !== index.tiles.reduce((sum, tile) => sum + tile.surface_count, 0)) {
    throw new Error("Citywide road surface tile aggregate counts are invalid.");
  }
  const omittedText = await fetchTextAsset(manifest.omitted_ground_asset, "Omitted-ground road surface sidecar");
  const omittedRecords = omittedText.split(/\\r?\\n/).filter(line => line.trim().length > 0).map(line => {
    try {
      return JSON.parse(line) as {
        grade_classification?: string;
        status?: string;
        emitted_triangle_count?: number;
        triangles?: unknown[];
        source_corridor_ids?: string[];
        source_area_m2?: number;
        no_data_omitted_area_m2?: number;
        outside_grid_omitted_area_m2?: number;
      };
    } catch {
      throw new Error("Omitted-ground road surface sidecar contains invalid JSONL.");
    }
  });
  const omittedCorridorIds = new Set<string>();
  let omittedArea = 0;
  for (const record of omittedRecords) {
    const noDataArea = record.no_data_omitted_area_m2;
    const outsideArea = record.outside_grid_omitted_area_m2;
    const sourceArea = record.source_area_m2;
    if (record.grade_classification !== "ground" || record.status !== "omitted_by_terrain_coverage"
        || record.emitted_triangle_count !== 0 || !Array.isArray(record.triangles) || record.triangles.length !== 0
        || !Array.isArray(record.source_corridor_ids) || record.source_corridor_ids.length === 0
        || record.source_corridor_ids.some(id => typeof id !== "string" || !id.startsWith("osm:"))
        || typeof noDataArea !== "number" || !Number.isFinite(noDataArea) || noDataArea < 0
        || typeof outsideArea !== "number" || !Number.isFinite(outsideArea) || outsideArea < 0
        || typeof sourceArea !== "number" || !Number.isFinite(sourceArea) || sourceArea < 0
        || Math.abs(sourceArea - noDataArea - outsideArea) > Math.max(1e-6, sourceArea * 1e-8)) {
      throw new Error("Omitted-ground road surface sidecar contains invalid source accounting.");
    }
    record.source_corridor_ids.forEach(id => omittedCorridorIds.add(id));
    omittedArea += noDataArea + outsideArea;
  }
  if (omittedRecords.length !== manifest.summary.omitted_ground_surface_count
      || omittedCorridorIds.size !== manifest.summary.omitted_ground_source_corridor_count
      || Math.abs(omittedArea - manifest.summary.omitted_ground_area_m2)
        > Math.max(1e-6, manifest.summary.omitted_ground_area_m2 * 1e-8)) {
    throw new Error("Omitted-ground road surface sidecar accounting does not match its manifest.");
  }
  const coverageTolerance = Math.max(1e-6, manifest.summary.source_ground_area_m2 * 1e-9);
  if (manifest.summary.ground_coverage_complete !== (omittedArea <= coverageTolerance)) {
    throw new Error("Road surface ground coverage flag does not match its omission area.");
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

function createSurfaceMesh(payload: RoadSurfaceTilePayload, baseY: number): Mesh {
  const positions = new Float32Array(payload.positions_east_up_minus_north);
  for (let vertex = 1; vertex < positions.length; vertex += 3) positions[vertex] += baseY;
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  const indices = new Uint32Array(payload.vertex_count);
  for (let triangle = 0; triangle < payload.triangle_count; triangle += 1) {
    const vertex = triangle * 3;
    // Mapping north to negative Three.js Z preserves upward-facing winding for east/north CCW triangles.
    indices[vertex] = vertex;
    indices[vertex + 1] = vertex + 1;
    indices[vertex + 2] = vertex + 2;
  }
  geometry.setIndex(new BufferAttribute(indices, 1));
  geometry.computeVertexNormals();
  geometry.computeBoundingSphere();
  const material = new MeshStandardMaterial({
    color: 0x454849,
    roughness: 0.94,
    metalness: 0,
  });
  const mesh = new Mesh(geometry, material);
  mesh.name = "terrain-conformed-asphalt-road-surface-" + payload.tile_id.replaceAll("/", "-");
  mesh.frustumCulled = true;
  return mesh;
}

export interface CitywideRoadSurfaceStreamerStats {
  residentTiles: number;
  residentTriangles: number;
  inFlight: number;
  failedTiles: number;
  lastError: string | null;
}

export class CitywideRoadSurfaceTileStreamer {
  private readonly resident = new Map<string, { group: Group; triangleCount: number }>();
  private readonly inFlight = new Map<string, AbortController>();
  private readonly failed = new Set<string>();
  private readonly frustum = new Frustum();
  private readonly viewProjection = new Matrix4();
  private lastUpdate = -Infinity;
  private desired = new Set<string>();
  private lastError: string | null = null;
  private disposed = false;

  constructor(
    private readonly scene: Group,
    private readonly index: CitywideRoadSurfaceTileIndex,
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
        new Vector3(east, this.baseY + this.terrainMaxElevation + 5, -south),
      );
      const center = new Vector3((west + east) / 2, this.baseY + 10, -(south + north) / 2);
      return { tile, bounds, distanceSq: center.distanceToSquared(camera.position) };
    }).filter(item => this.frustum.intersectsBox(item.bounds)
      || item.distanceSq < MAX_STREAM_DISTANCE_M * MAX_STREAM_DISTANCE_M)
      .sort((a, b) => a.distanceSq - b.distanceSq || a.tile.tile_id.localeCompare(b.tile.tile_id));

    const selected: CitywideRoadSurfaceTileEntry[] = [];
    let triangleBudget = 0;
    for (const candidate of candidates) {
      if (selected.length >= MAX_RESIDENT_TILES) break;
      if (triangleBudget + candidate.tile.triangle_count > MAX_RESIDENT_TRIANGLES) continue;
      selected.push(candidate.tile);
      triangleBudget += candidate.tile.triangle_count;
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
      }
    }
    for (const tile of selected) {
      if (this.resident.has(tile.tile_id) || this.inFlight.has(tile.tile_id) || this.failed.has(tile.tile_id)) continue;
      if (this.inFlight.size >= MAX_IN_FLIGHT) break;
      this.load(tile);
    }
  }

  getStats(): CitywideRoadSurfaceStreamerStats {
    return {
      residentTiles: this.resident.size,
      residentTriangles: [...this.resident.values()].reduce((sum, tile) => sum + tile.triangleCount, 0),
      inFlight: this.inFlight.size,
      failedTiles: this.failed.size,
      lastError: this.lastError,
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
  }

  private load(tile: CitywideRoadSurfaceTileEntry): void {
    const controller = new AbortController();
    this.inFlight.set(tile.tile_id, controller);
    void this.loadTile(tile, controller.signal)
      .then(payload => {
        if (!this.desired.has(tile.tile_id) || controller.signal.aborted || this.disposed) return;
        const group = new Group();
        group.add(createSurfaceMesh(payload, this.baseY));
        group.name = "citywide-road-surface-tile-" + tile.tile_id.replaceAll("/", "-");
        this.scene.add(group);
        this.resident.set(tile.tile_id, { group, triangleCount: payload.triangle_count });
        this.lastError = null;
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        this.failed.add(tile.tile_id);
        this.lastError = error instanceof Error ? error.message : String(error);
        console.error("Unable to load citywide road surface tile " + tile.tile_id, error);
      })
      .finally(() => {
        if (this.inFlight.get(tile.tile_id) === controller) this.inFlight.delete(tile.tile_id);
      });
  }

  private async loadTile(tile: CitywideRoadSurfaceTileEntry, signal: AbortSignal): Promise<RoadSurfaceTilePayload> {
    const payload = await fetchPayload<RoadSurfaceTilePayload>(tile.geometry_asset, tile.tile_id, signal);
    if (payload.type !== "STLCitywideRoadSurfaceTile" || payload.schema_version !== "1.0.0"
        || payload.tile_id !== tile.tile_id || payload.tile_x !== tile.tile_x || payload.tile_y !== tile.tile_y
        || payload.tile_size_m !== this.index.tile_size_m
        || JSON.stringify(payload.bounds_local_m) !== JSON.stringify(tile.bounds_local_m)
        || payload.surface_count !== tile.surface_count
        || payload.triangle_count !== tile.triangle_count
        || payload.vertex_count !== tile.vertex_count
        || payload.preview_frame?.status !== this.index.preview_frame.status
        || payload.preview_frame.projected_crs !== "EPSG:6344"
        || !Array.isArray(payload.preview_frame.anchor_projected_m)
        || payload.preview_frame.anchor_projected_m.length !== 2
        || payload.preview_frame.anchor_projected_m.some(value => !Number.isFinite(value))
        || Math.abs(payload.preview_frame.anchor_projected_m[0] - this.index.preview_frame.anchor_projected_m[0]) > 0.01
        || Math.abs(payload.preview_frame.anchor_projected_m[1] - this.index.preview_frame.anchor_projected_m[1]) > 0.01
        || !Array.isArray(payload.positions_east_up_minus_north)
        || payload.positions_east_up_minus_north.length !== payload.vertex_count * 3
        || !Array.isArray(payload.surfaces) || payload.surfaces.length !== payload.surface_count) {
      throw new Error("Citywide road surface tile schema, identity, or aggregate counts are invalid.");
    }
    const [west, south, east, north] = tile.bounds_local_m;
    for (let vertex = 0; vertex < payload.vertex_count; vertex += 1) {
      const x = payload.positions_east_up_minus_north[vertex * 3];
      const y = payload.positions_east_up_minus_north[vertex * 3 + 1];
      const z = payload.positions_east_up_minus_north[vertex * 3 + 2];
      if (![x, y, z].every(Number.isFinite) || x < west - 1e-3 || x > east + 1e-3
          || -z < south - 1e-3 || -z > north + 1e-3) {
        throw new Error("Citywide road surface tile contains invalid or out-of-bounds vertices.");
      }
    }
    let nextVertex = 0;
    for (const surface of payload.surfaces) {
      if (!surface || typeof surface.surface_id !== "string" || !surface.surface_id
          || typeof surface.grade_group_key !== "string" || !surface.grade_group_key
          || !Array.isArray(surface.source_corridor_ids) || surface.source_corridor_ids.length === 0
          || surface.source_corridor_ids.some(id => typeof id !== "string" || id.length === 0)
          || !Number.isSafeInteger(surface.start_vertex) || surface.start_vertex !== nextVertex
          || !Number.isSafeInteger(surface.vertex_count) || surface.vertex_count <= 0
          || surface.vertex_count % 3 !== 0 || surface.start_vertex + surface.vertex_count > payload.vertex_count) {
        throw new Error("Citywide road surface tile contains invalid source surface metadata.");
      }
      nextVertex += surface.vertex_count;
    }
    if (nextVertex !== payload.vertex_count) {
      throw new Error("Citywide road surface tile surface ranges do not cover its vertices.");
    }
    return payload;
  }
}
