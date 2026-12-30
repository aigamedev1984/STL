import { afterEach, describe, expect, it, vi } from "vitest";
import {
  createGreenSpaceTilePreview,
  loadCitywideGreenSpaceTileIndex,
  type GreenSpaceFeature,
} from "../../src/world/citywideGreenSpaceTiles";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function greenFeature(category: GreenSpaceFeature["category"] = "park", id = "1"): GreenSpaceFeature {
  return {
    fragment_id: "osm:way:" + id + "@0/0/0",
    source_feature_id: "osm:way:" + id,
    category,
    name: "Sample Park",
    tags: { leisure: "park" },
    geometry: {
      type: "Polygon",
      coordinates: [[
        [0, 0], [20, 0], [20, 20], [0, 20], [0, 0],
      ]],
    },
  };
}

async function sha256(bytes: Uint8Array): Promise<string> {
  const view = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", view);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}

describe("citywide green-space tile renderer", () => {
  it("renders polygon overlays using terrain elevations and category materials", () => {
    const preview = createGreenSpaceTilePreview([greenFeature("park", "1"), greenFeature("woodland", "2")], () => 6, -8.5);
    expect(preview.renderedPolygonCount).toBe(2);
    expect(preview.skippedTerrainPolygonCount).toBe(0);
    expect(preview.categoryCounts).toEqual({ park: 1, woodland: 1 });
    expect(preview.group.children.map(child => child.name).sort()).toEqual([
      "green-space-park", "green-space-woodland",
    ]);
    const parkMesh = preview.group.children.find(child => child.name === "green-space-park");
    expect(parkMesh?.userData.sourceFeatureRanges).toEqual([{
      firstTriangle: 0,
      triangleCount: expect.any(Number),
      sourceFeatureId: "osm:way:1",
      fragmentId: "osm:way:1@0/0/0",
    }]);
  });

  it("skips polygons when terrain coverage is unavailable", () => {
    const preview = createGreenSpaceTilePreview([greenFeature()], () => null);
    expect(preview.renderedPolygonCount).toBe(0);
    expect(preview.skippedTerrainPolygonCount).toBe(1);
    expect(preview.group.children).toHaveLength(0);
  });

  it("verifies the manifest-pinned citywide green-space index", async () => {
    const asset = {
      file: "tiles/green_space_0_0.json.gz",
      sha256: "a".repeat(64),
      bytes: 100,
      uncompressed_bytes: 500,
      uncompressed_sha256: "b".repeat(64),
      compression: "gzip" as const,
    };
    const tile = {
      tile_id: "green-space/0/0",
      tile_x: 0,
      tile_y: 0,
      bounds_local_m: [0, 0, 500, 500] as [number, number, number, number],
      feature_count: 1,
      asset,
    };
    const index = {
      type: "STLCitywideGreenSpaceTileIndex" as const,
      schema_version: "1.0.0" as const,
      tile_size_m: 500,
      coordinate_reference: {
        projected: "EPSG:6344" as const,
        units: "metres" as const,
        axis_order: ["east", "north"] as ["east", "north"],
      },
      preview_frame: {
        status: "temporary-simulation-frame-not-production-world-origin",
        anchor_projected_m: [745068, 4278870] as [number, number],
      },
      source: {
        provider: "OpenStreetMap contributors" as const,
        license: "ODbL-1.0" as const,
        attribution: "© OpenStreetMap contributors",
      },
      summary: { source_feature_count: 1, fragment_count: 1, tile_count: 1 },
      tiles: [tile],
    };
    const bytes = new TextEncoder().encode(JSON.stringify(index));
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;

    const result = await loadCitywideGreenSpaceTileIndex();
    expect(result.tiles).toHaveLength(1);
    expect(result.tiles[0].tile_id).toBe("green-space/0/0");
  });

  it("rejects an index with an invalid asset path", async () => {
    const asset = {
      file: "../outside.json.gz",
      sha256: "a".repeat(64),
      bytes: 100,
      uncompressed_bytes: 500,
      uncompressed_sha256: "b".repeat(64),
      compression: "gzip" as const,
    };
    const index = {
      type: "STLCitywideGreenSpaceTileIndex" as const,
      schema_version: "1.0.0" as const,
      tile_size_m: 500,
      coordinate_reference: {
        projected: "EPSG:6344" as const,
        units: "metres" as const,
        axis_order: ["east", "north"] as ["east", "north"],
      },
      preview_frame: {
        status: "temporary-simulation-frame-not-production-world-origin",
        anchor_projected_m: [745068, 4278870] as [number, number],
      },
      source: {
        provider: "OpenStreetMap contributors" as const,
        license: "ODbL-1.0" as const,
        attribution: "© OpenStreetMap contributors",
      },
      summary: { source_feature_count: 1, fragment_count: 1, tile_count: 1 },
      tiles: [{
        tile_id: "green-space/0/0",
        tile_x: 0,
        tile_y: 0,
        bounds_local_m: [0, 0, 500, 500] as [number, number, number, number],
        feature_count: 1,
        asset,
      }],
    };
    const bytes = new TextEncoder().encode(JSON.stringify(index));
    const manifest = { ...index, index_sha256: await sha256(bytes) };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(bytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;

    await expect(loadCitywideGreenSpaceTileIndex()).rejects.toThrow(/unsafe integrity metadata/);
  });
});
