import { afterEach, describe, expect, it, vi } from "vitest";
import { loadCitywideRoadSurfaceTileIndex } from "../../src/world/citywideRoadSurfaceTiles";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function makeIndex(assetFile = "tile-0-0.json.gz") {
  const asset = {
    file: assetFile,
    sha256: "a".repeat(64),
    bytes: 100,
    uncompressed_bytes: 500,
    uncompressed_sha256: "b".repeat(64),
    compression: "gzip" as const,
  };
  return {
    type: "STLCitywideRoadSurfaceTileIndex" as const,
    schema_version: "1.0.0" as const,
    tile_size_m: 500,
    coordinate_reference: {
      projected: "EPSG:6344" as const,
      units: "metres" as const,
      axis_order: ["east", "north"] as ["east", "north"],
      vertical: "NAVD88 metres relative to the project anchor elevation",
    },
    preview_frame: {
      status: "temporary-simulation-frame-not-production-world-origin",
      anchor_projected_m: [745068.2996751404, 4278870.558401982] as [number, number],
    },
    source: {
      provider: "OpenStreetMap contributors" as const,
      license: "ODbL-1.0" as const,
      conformance_manifest_sha256: "c".repeat(64),
      terrain_header_sha256: "d".repeat(64),
      terrain_binary_gzip_sha256: "e".repeat(64),
    },
    summary: {
      tile_count: 1,
      surface_count: 1,
      triangle_count: 2,
      vertex_count: 6,
      source_corridor_count: 1,
      rendered_source_corridor_count: 1,
      source_ground_surface_count: 1,
      omitted_ground_surface_count: 0,
      omitted_ground_source_corridor_count: 0,
      omitted_ground_area_m2: 0,
      max_tile_triangle_count: 2,
      ground_coverage_complete: true,
      outside_terrain_grid_omitted_area_m2: 0,
    },
    tiles: [{
      tile_id: "road-surfaces/0/0",
      tile_x: 0,
      tile_y: 0,
      bounds_local_m: [0, 0, 500, 500] as [number, number, number, number],
      surface_count: 1,
      triangle_count: 2,
      vertex_count: 6,
      geometry_asset: asset,
    }],
  };
}

async function sha256(bytes: Uint8Array): Promise<string> {
  const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}

describe("citywide terrain-conformed road surface tile index", () => {
  it("verifies the manifest-pinned index and returns tile metadata", async () => {
    const index = makeIndex();
    const bytes = new TextEncoder().encode(JSON.stringify(index) + "\n");
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;

    const result = await loadCitywideRoadSurfaceTileIndex();
    expect(result.tiles).toHaveLength(1);
    expect(result.tiles[0].tile_id).toBe("road-surfaces/0/0");
    expect(result.summary.triangle_count).toBe(2);
  });

  it("rejects road packages with incomplete terrain coverage", async () => {
    const index = makeIndex();
    index.summary.ground_coverage_complete = false;
    const manifest = { ...index, index_sha256: "a".repeat(64) };
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(manifest), { status: 200 }));
    globalThis.fetch = fetchMock as typeof fetch;
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/Unsupported or inconsistent/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("rejects a tile that exceeds the runtime resident triangle budget", async () => {
    const index = makeIndex();
    index.summary.max_tile_triangle_count = 650001;
    const manifest = { ...index, index_sha256: "a".repeat(64) };
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify(manifest), { status: 200 })) as typeof fetch;
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/Unsupported or inconsistent/);
  });

  it("rejects an index whose bytes do not match the manifest checksum", async () => {
    const index = makeIndex();
    const bytes = new TextEncoder().encode(JSON.stringify(index) + "\n");
    const manifest = { ...index, index_sha256: "0".repeat(64) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/index checksum/);
  });

  it("rejects unsafe tile asset paths", async () => {
    const index = makeIndex("../outside.json.gz");
    const bytes = new TextEncoder().encode(JSON.stringify(index) + "\n");
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/unsafe asset/);
  });

  it("rejects tile entries whose triangle and vertex counts disagree", async () => {
    const index = makeIndex();
    index.tiles[0].vertex_count = 5;
    const bytes = new TextEncoder().encode(JSON.stringify(index) + "\n");
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/invalid tile entry/);
  });

  it("rejects aggregate index counts that do not match tile entries", async () => {
    const index = makeIndex();
    index.summary.triangle_count = 3;
    index.summary.vertex_count = 9;
    const bytes = new TextEncoder().encode(JSON.stringify(index) + "\n");
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/aggregate counts/);
  });
});
