import { afterEach, describe, expect, it, vi } from "vitest";
import { loadCitywideBuildingTileIndex } from "../../src/world/citywideBuildingTiles";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function makeIndex(assetFile = "tiles/geometry_0_0.json.gz") {
  const asset = {
    file: assetFile,
    sha256: "a".repeat(64),
    bytes: 100,
    uncompressed_bytes: 500,
    uncompressed_sha256: "b".repeat(64),
    compression: "gzip" as const,
  };
  const semanticAsset = { ...asset, file: "tiles/semantic_0_0.json.gz" };
  const tile = {
    tile_id: "preview-buildings/0/0",
    tile_x: 0,
    tile_y: 0,
    bounds_local_m: [0, 0, 1000, 1000] as [number, number, number, number],
    feature_count: 1,
    geometry_asset: asset,
    semantic_asset: semanticAsset,
  };
  const index = {
    type: "STLPreviewBuildingTileIndex" as const,
    schema_version: "1.0.0" as const,
    tile_size_m: 1000,
    coordinate_reference: {
      projected: "EPSG:6344" as const,
      units: "metres" as const,
      axis_order: ["east", "north"] as ["east", "north"],
    },
    preview_frame: {
      status: "temporary-simulation-frame-not-production-world-origin",
      anchor_projected_m: [745068, 4278870] as [number, number],
    },
    source: { provider: "Microsoft Global ML Building Footprints", license: "CDLA-Permissive-2.0" as const },
    semantic_source: { provider: "OpenStreetMap contributors", license: "ODbL-1.0" as const },
    summary: { tile_count: 1, feature_count: 1 },
    tiles: [tile],
  };
  return index;
}

async function sha256(bytes: Uint8Array): Promise<string> {
  const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}

describe("citywide building tile index loader", () => {
  it("verifies the manifest-pinned index and returns safe tile metadata", async () => {
    const index = makeIndex();
    const bytes = new TextEncoder().encode(JSON.stringify(index));
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;

    const result = await loadCitywideBuildingTileIndex();
    expect(result.tiles).toHaveLength(1);
    expect(result.tiles[0].tile_id).toBe("preview-buildings/0/0");
  });

  it("rejects an index whose bytes do not match the manifest checksum", async () => {
    const index = makeIndex();
    const bytes = new TextEncoder().encode(JSON.stringify(index));
    const manifest = { ...index, index_sha256: "0".repeat(64) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;
    await expect(loadCitywideBuildingTileIndex()).rejects.toThrow(/index checksum/);
  });

  it("rejects unsafe tile asset paths", async () => {
    const index = makeIndex("../outside.json.gz");
    const bytes = new TextEncoder().encode(JSON.stringify(index));
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;
    await expect(loadCitywideBuildingTileIndex()).rejects.toThrow(/unsafe asset/);
  });
});
