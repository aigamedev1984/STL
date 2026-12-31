import { createStreamedTerrainPreview, type PreviewTerrainHeader, type StreamedTerrainPreviewResult } from "./terrainPreview";

interface CitywideTerrainHeader extends PreviewTerrainHeader {
  type: "STLCitywideTerrainGrid";
  schema_version: "1.0.0";
  data_gzip_bytes: number;
  data_gzip_sha256: string;
  source: {
    provider: string;
    license: string;
    vertical_datums: string[];
    catalog_intersection_candidates: unknown[];
  };
  preview_frame: { status: string; anchor_easting: number; anchor_northing: number };
  coordinate_reference: { horizontal: "EPSG:6344"; vertical: "EPSG:5703" };
  vertical_base: "relative_to_provisional_preview_anchor";
  data_encoding: "gzip-compressed little-endian float32 row-major";
}

export interface CitywideTerrainResult extends StreamedTerrainPreviewResult {
  header: CitywideTerrainHeader;
}

export const CITYWIDE_TERRAIN_HEADER_URL = "./data/citywide-terrain/terrain-citywide.json";
export const CITYWIDE_TERRAIN_DATA_URL = "./data/citywide-terrain/terrain-citywide.bin.gz";

async function sha256(bytes: Uint8Array): Promise<string> {
  const view = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", view);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}

async function fetchBytes(url: string, label: string): Promise<Uint8Array> {
  const response = await fetch(url, { cache: "force-cache" });
  if (!response.ok) throw new Error("Citywide " + label + " request failed: HTTP " + response.status);
  return new Uint8Array(await response.arrayBuffer());
}

export async function loadCitywideTerrain(baseY = -8.5): Promise<CitywideTerrainResult> {
  const headerResponse = await fetch(CITYWIDE_TERRAIN_HEADER_URL, { cache: "no-cache" });
  if (!headerResponse.ok) {
    throw new Error("Citywide terrain header request failed: HTTP " + headerResponse.status);
  }
  const header = await headerResponse.json() as CitywideTerrainHeader;
  if (header.type !== "STLCitywideTerrainGrid" || header.schema_version !== "1.0.0"
      || header.preview_frame?.status !== "provisional_not_production_world_origin"
      || header.coordinate_reference?.horizontal !== "EPSG:6344"
      || header.coordinate_reference?.vertical !== "EPSG:5703"
      || header.vertical_base !== "relative_to_provisional_preview_anchor"
      || header.data_encoding !== "gzip-compressed little-endian float32 row-major"
      || !Number.isFinite(header.preview_frame.anchor_easting)
      || !Number.isFinite(header.preview_frame.anchor_northing)) {
    throw new Error("Unsupported or non-provisional citywide terrain package.");
  }
  if (header.source?.provider !== "U.S. Geological Survey 3D Elevation Program"
      || header.source.license !== "US Government Public Domain"
      || !Array.isArray(header.source.vertical_datums) || header.source.vertical_datums.length === 0
      || !Array.isArray(header.source.catalog_intersection_candidates)
      || header.source.catalog_intersection_candidates.length === 0) {
    throw new Error("Citywide terrain provenance or vertical datum metadata is incomplete.");
  }
  if (!Number.isSafeInteger(header.data_gzip_bytes) || header.data_gzip_bytes <= 0
      || !/^[0-9a-f]{64}$/.test(header.data_gzip_sha256)
      || !Number.isSafeInteger(header.data_bytes) || header.data_bytes <= 0
      || !/^[0-9a-f]{64}$/.test(header.data_sha256)) {
    throw new Error("Citywide terrain integrity metadata is invalid.");
  }

  const compressed = await fetchBytes(CITYWIDE_TERRAIN_DATA_URL + "?sha256=" + header.data_gzip_sha256, "binary data");
  if (compressed.byteLength !== header.data_gzip_bytes
      || await sha256(compressed) !== header.data_gzip_sha256) {
    throw new Error("Citywide terrain compressed integrity check failed.");
  }
  const buffer = compressed.buffer.slice(
    compressed.byteOffset, compressed.byteOffset + compressed.byteLength,
  ) as ArrayBuffer;
  const raw = new Uint8Array(await new Response(
    new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip")),
  ).arrayBuffer());
  if (raw.byteLength !== header.data_bytes || await sha256(raw) !== header.data_sha256) {
    throw new Error("Citywide terrain decompressed integrity check failed.");
  }
  if (raw.byteLength % Float32Array.BYTES_PER_ELEMENT !== 0) {
    throw new Error("Citywide terrain binary is not aligned to Float32 samples.");
  }
  return {
    ...createStreamedTerrainPreview(
      header,
      new Float32Array(raw.buffer, raw.byteOffset, raw.byteLength / 4),
      baseY,
      {
        tileCellSize: 64,
        maxResidentTiles: 64,
        maxDistanceM: 8000,
        maxTilesBuiltPerUpdate: 4,
        updateIntervalMs: 100,
      },
    ),
    header,
  };
}
