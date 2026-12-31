export interface CitywideBusinessSemanticAsset {
  file: string;
  sha256: string;
  bytes: number;
  uncompressed_bytes: number;
  uncompressed_sha256: string;
  compression: "gzip";
}

export interface CitywideBusinessSemanticTileEntry {
  tile_id: string;
  tile_x: number;
  tile_y: number;
  bounds_local_m: [number, number, number, number];
  feature_count: number;
  asset: CitywideBusinessSemanticAsset;
}

export interface CitywideBusinessSemanticIndex {
  type: "STLCitywideBusinessSemanticIndex";
  schema_version: "1.0.0";
  coordinate_reference: {
    projected: "EPSG:6344";
    units: "metres";
    axis_order: ["east", "north"];
    preview_anchor_projected_m: [number, number];
  };
  index_sha256: string;
  source: { building_tile_index_sha256: string };
  assets: { tiles: CitywideBusinessSemanticTileEntry[] };
  summary: {
    city_building_count: number;
    tile_count: number;
    building_primary_category_counts: Record<string, number>;
    buildings_with_zoning: number;
    buildings_with_commercial_zoning: number;
    buildings_with_industrial_zoning: number;
  };
}

export interface CitywideBusinessSemanticPlace {
  place_id: string;
  name: string | null;
  brand: string | null;
  basic_category: string | null;
  game_category: string | null;
  operating_status: string;
  source_type: "overture" | "osm" | string;
  association_method: string;
  association_confidence: string;
  [key: string]: unknown;
}

export interface CitywideBusinessSemanticFeature {
  id: string;
  primary_game_category: string;
  game_categories: string[];
  semantic_class: string;
  places: CitywideBusinessSemanticPlace[];
  zoning_primary_category: string | null;
  zoning_categories: string[];
  zoning_districts: Array<{
    field: string;
    code: string;
    district_name: string;
    zoning_category: string;
  }>;
  assessor_game_categories: string[];
  source_conflict: boolean;
  [key: string]: unknown;
}

export interface CitywideBusinessSemanticTile {
  type: "STLCitywideBusinessSemanticTile";
  schema_version: "1.0.0";
  tile_id: string;
  feature_count: number;
  features: CitywideBusinessSemanticFeature[];
}

const BASE_URL = "./data/citywide-business-semantics/";

async function sha256(bytes: Uint8Array): Promise<string> {
  const view = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", view);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}

function validateAsset(asset: CitywideBusinessSemanticAsset): void {
  if (!asset || typeof asset.file !== "string" || asset.file.startsWith("/")
      || asset.file.split("/").some(part => !part || part === "." || part === "..")
      || !/^[a-z0-9_./-]+$/i.test(asset.file)
      || !Number.isSafeInteger(asset.bytes) || asset.bytes <= 0
      || !Number.isSafeInteger(asset.uncompressed_bytes) || asset.uncompressed_bytes <= 0
      || !/^[0-9a-f]{64}$/.test(asset.sha256)
      || !/^[0-9a-f]{64}$/.test(asset.uncompressed_sha256)
      || asset.compression !== "gzip") {
    throw new Error("Citywide business semantic tile has unsafe asset integrity metadata.");
  }
}

export async function fetchCitywideBusinessSemanticTile(
  entry: CitywideBusinessSemanticTileEntry,
  signal: AbortSignal,
): Promise<CitywideBusinessSemanticTile> {
  validateAsset(entry.asset);
  const response = await fetch(BASE_URL + entry.asset.file + "?sha256=" + entry.asset.sha256, {
    cache: "force-cache",
    signal,
  });
  if (!response.ok) throw new Error(entry.tile_id + " business semantic request failed: HTTP " + response.status);
  const compressed = new Uint8Array(await response.arrayBuffer());
  if (compressed.byteLength !== entry.asset.bytes || await sha256(compressed) !== entry.asset.sha256) {
    throw new Error(entry.tile_id + " business semantic compressed integrity check failed.");
  }
  const buffer = compressed.buffer.slice(
    compressed.byteOffset, compressed.byteOffset + compressed.byteLength,
  ) as ArrayBuffer;
  const raw = new Uint8Array(await new Response(
    new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip")),
  ).arrayBuffer());
  if (raw.byteLength !== entry.asset.uncompressed_bytes
      || await sha256(raw) !== entry.asset.uncompressed_sha256) {
    throw new Error(entry.tile_id + " business semantic decompressed integrity check failed.");
  }
  return JSON.parse(new TextDecoder().decode(raw)) as CitywideBusinessSemanticTile;
}

export async function loadCitywideBusinessSemanticIndex(): Promise<CitywideBusinessSemanticIndex> {
  const response = await fetch(BASE_URL + "manifest.json", { cache: "no-cache" });
  if (!response.ok) {
    throw new Error("Citywide business semantic manifest request failed: HTTP " + response.status);
  }
  const manifest = await response.json() as CitywideBusinessSemanticIndex;
  if (manifest.type !== "STLCitywideBusinessSemanticIndex" || manifest.schema_version !== "1.0.0"
      || manifest.coordinate_reference?.projected !== "EPSG:6344"
      || manifest.coordinate_reference?.units !== "metres"
      || manifest.coordinate_reference?.axis_order?.[0] !== "east"
      || manifest.coordinate_reference?.axis_order?.[1] !== "north"
      || !Array.isArray(manifest.coordinate_reference.preview_anchor_projected_m)
      || manifest.coordinate_reference.preview_anchor_projected_m.length !== 2
      || manifest.coordinate_reference.preview_anchor_projected_m.some(value => !Number.isFinite(value))
      || !/^[0-9a-f]{64}$/.test(manifest.index_sha256)
      || !/^[0-9a-f]{64}$/.test(manifest.source?.building_tile_index_sha256)
      || !Array.isArray(manifest.assets?.tiles)
      || !Number.isSafeInteger(manifest.summary?.city_building_count)
      || manifest.summary.city_building_count <= 0) {
    throw new Error("Citywide business semantic manifest has an unsupported schema or coordinate frame.");
  }
  const indexResponse = await fetch(BASE_URL + "business-tile-index.json", { cache: "no-cache" });
  if (!indexResponse.ok) {
    throw new Error("Citywide business semantic tile index request failed: HTTP " + indexResponse.status);
  }
  const indexBytes = new Uint8Array(await indexResponse.arrayBuffer());
  if (await sha256(indexBytes) !== manifest.index_sha256) {
    throw new Error("Citywide business semantic tile index checksum mismatch.");
  }
  const index = JSON.parse(new TextDecoder().decode(indexBytes)) as {
    type: string;
    schema_version: string;
    coordinate_reference: CitywideBusinessSemanticIndex["coordinate_reference"];
    summary: CitywideBusinessSemanticIndex["summary"];
    tiles: CitywideBusinessSemanticTileEntry[];
  };
  if (index.type !== manifest.type || index.schema_version !== manifest.schema_version
      || JSON.stringify(index.coordinate_reference) !== JSON.stringify(manifest.coordinate_reference)
      || JSON.stringify(index.summary) !== JSON.stringify(manifest.summary)
      || JSON.stringify(index.tiles) !== JSON.stringify(manifest.assets.tiles)) {
    throw new Error("Citywide business semantic manifest and tile index disagree.");
  }
  const tileIds = new Set<string>();
  for (const tile of manifest.assets.tiles) {
    if (!tile || typeof tile.tile_id !== "string" || !/^preview-buildings\/-?\d+\/-?\d+$/.test(tile.tile_id)
        || tileIds.has(tile.tile_id)
        || !Number.isSafeInteger(tile.tile_x) || !Number.isSafeInteger(tile.tile_y)
        || !Array.isArray(tile.bounds_local_m) || tile.bounds_local_m.length !== 4
        || tile.bounds_local_m.some(value => !Number.isFinite(value))
        || !Number.isSafeInteger(tile.feature_count) || tile.feature_count <= 0) {
      throw new Error("Citywide business semantic manifest contains an invalid tile entry.");
    }
    validateAsset(tile.asset);
    tileIds.add(tile.tile_id);
  }
  if (manifest.summary.tile_count !== manifest.assets.tiles.length) {
    throw new Error("Citywide business semantic manifest tile count is inconsistent.");
  }
  return manifest;
}
