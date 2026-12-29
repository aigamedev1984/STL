import { afterEach, describe, expect, it, vi } from "vitest";
import { loadCitywideRoadTileIndex } from "../../src/world/citywideRoadTiles";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function makeIndex(assetFile = "tiles/roads_0_0.json.gz") {
  const asset = {
    file: assetFile,
    sha256: "a".repeat(64),
    bytes: 100,
    uncompressed_bytes: 500,
    uncompressed_sha256: "b".repeat(64),
    compression: "gzip" as const,
  };
  const index = {
    type: "STLPreviewRoadTileIndex" as const,
    schema_version: "1.0.0" as const,
    tile_size_m: 500,
    coordinate_reference: {
      source: "OGC:CRS84",
      projected: "EPSG:6344" as const,
      units: "metres" as const,
      axis_order: ["east", "north"] as ["east", "north"],
    },
    tile_grid: { grid_id: "epsg6344-preview-anchor-500m-v1", origin_local_m: [0, 0] },
    preview_frame: {
      status: "temporary-simulation-frame-not-production-world-origin",
      anchor_projected_m: [745068.2996751404, 4278870.558401982] as [number, number],
    },
    source: { provider: "OpenStreetMap contributors", license: "ODbL-1.0" as const },
    summary: {
      source_way_count: 1,
      unique_osm_node_count: 2,
      tile_count: 1,
      fragment_count: 1,
      max_tile_fragment_count: 1,
    },
    assets: {
      topology_nodes: { ...asset, file: "topology/nodes.jsonl.gz" },
      topology_ways: { ...asset, file: "topology/ways.jsonl.gz" },
      feature_catalog: { ...asset, file: "topology/feature-catalog.jsonl.gz" },
    },
    tiles: [{
      tile_id: "preview-roads/0/0",
      tile_x: 0,
      tile_y: 0,
      bounds_local_m: [0, 0, 500, 500] as [number, number, number, number],
      source_way_count: 1,
      fragment_count: 1,
      owned_feature_count: 1,
      class_fragment_counts: { residential: 1 },
      geometry_asset: asset,
    }],
  };
  return index;
}

async function sha256(bytes: Uint8Array): Promise<string> {
  const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}

describe("citywide OSM road tile index loader", () => {
  it("verifies the manifest-pinned index and returns safe road tile metadata", async () => {
    const index = makeIndex();
    const bytes = new TextEncoder().encode(JSON.stringify(index));
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;

    const result = await loadCitywideRoadTileIndex();
    expect(result.tiles).toHaveLength(1);
    expect(result.tiles[0].tile_id).toBe("preview-roads/0/0");
    expect(result.summary.source_way_count).toBe(1);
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
    await expect(loadCitywideRoadTileIndex()).rejects.toThrow(/index checksum/);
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
    await expect(loadCitywideRoadTileIndex()).rejects.toThrow(/unsafe asset/);
  });

  it("rejects an index whose aggregate fragment count does not match its tile entries", async () => {
    const index = makeIndex();
    index.summary.fragment_count = 2;
    const bytes = new TextEncoder().encode(JSON.stringify(index));
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;
    await expect(loadCitywideRoadTileIndex()).rejects.toThrow(/aggregate counts/);
  });
});
