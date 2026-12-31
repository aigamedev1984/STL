import { afterEach, describe, expect, it, vi } from "vitest";
import { gzipSync } from "node:zlib";
import {
  fetchCitywideBusinessSemanticTile,
  loadCitywideBusinessSemanticIndex,
  type CitywideBusinessSemanticIndex,
} from "../../src/world/citywideBusinessSemantics";

const originalFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

async function sha256(bytes: Uint8Array): Promise<string> {
  const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}

function makeManifest(tileFile = "tiles/business_0_0.json.gz"): CitywideBusinessSemanticIndex {
  return {
    type: "STLCitywideBusinessSemanticIndex",
    schema_version: "1.0.0",
    coordinate_reference: {
      projected: "EPSG:6344",
      units: "metres",
      axis_order: ["east", "north"],
      preview_anchor_projected_m: [745068, 4278870],
    },
    index_sha256: "a".repeat(64),
    source: { building_tile_index_sha256: "b".repeat(64) },
    assets: {
      tiles: [{
        tile_id: "preview-buildings/0/0",
        tile_x: 0,
        tile_y: 0,
        bounds_local_m: [0, 0, 500, 500],
        feature_count: 1,
        asset: {
          file: tileFile,
          sha256: "c".repeat(64),
          bytes: 100,
          uncompressed_bytes: 500,
          uncompressed_sha256: "d".repeat(64),
          compression: "gzip",
        },
      }],
    },
    summary: {
      city_building_count: 100,
      tile_count: 1,
      building_primary_category_counts: { retail: 1 },
      buildings_with_zoning: 1,
      buildings_with_commercial_zoning: 1,
      buildings_with_industrial_zoning: 0,
    },
  };
}

describe("citywide business semantic index loader", () => {
  it("validates the city frame, source building index hash, and tile index", async () => {
    const manifest = makeManifest();
    const index = {
      type: manifest.type,
      schema_version: manifest.schema_version,
      coordinate_reference: manifest.coordinate_reference,
      summary: manifest.summary,
      tiles: manifest.assets.tiles,
    };
    const indexBytes = new TextEncoder().encode(JSON.stringify(index));
    manifest.index_sha256 = await sha256(indexBytes);
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(indexBytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;

    const result = await loadCitywideBusinessSemanticIndex();
    expect(result.assets.tiles).toHaveLength(1);
    expect(result.source.building_tile_index_sha256).toBe("b".repeat(64));
  });

  it("rejects a business tile index that uses an unsafe asset path", async () => {
    const manifest = makeManifest("../outside.json.gz");
    const index = {
      type: manifest.type,
      schema_version: manifest.schema_version,
      coordinate_reference: manifest.coordinate_reference,
      summary: manifest.summary,
      tiles: manifest.assets.tiles,
    };
    const indexBytes = new TextEncoder().encode(JSON.stringify(index));
    manifest.index_sha256 = await sha256(indexBytes);
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).endsWith("manifest.json")
        ? new Response(JSON.stringify(manifest), { status: 200 })
        : new Response(indexBytes.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;

    await expect(loadCitywideBusinessSemanticIndex()).rejects.toThrow(/unsafe asset/);
  });

  it("loads a compressed tile only when both integrity hashes match", async () => {
    const payload = {
      type: "STLCitywideBusinessSemanticTile",
      schema_version: "1.0.0",
      tile_id: "preview-buildings/0/0",
      feature_count: 1,
      features: [{
        id: "microsoft:global:fixture",
        primary_game_category: "retail",
        game_categories: ["retail"],
        semantic_class: "non_residential",
        places: [],
        zoning_primary_category: "commercial_zoning",
        zoning_categories: ["commercial_zoning"],
        zoning_districts: [{
          field: "ZONING1",
          code: "F",
          district_name: "Neighborhood Commercial District",
          zoning_category: "commercial_zoning",
        }],
        assessor_game_categories: ["retail"],
        source_conflict: false,
      }],
    };
    const raw = new TextEncoder().encode(JSON.stringify(payload));
    const compressed = new Uint8Array(gzipSync(raw));
    const entry = makeManifest().assets.tiles[0];
    entry.asset.bytes = compressed.byteLength;
    entry.asset.sha256 = await sha256(compressed);
    entry.asset.uncompressed_bytes = raw.byteLength;
    entry.asset.uncompressed_sha256 = await sha256(raw);
    globalThis.fetch = vi.fn(async () => new Response(compressed, { status: 200 })) as typeof fetch;

    const result = await fetchCitywideBusinessSemanticTile(entry, new AbortController().signal);
    expect(result.features[0].primary_game_category).toBe("retail");
    expect(result.features[0].zoning_primary_category).toBe("commercial_zoning");
  });

  it("rejects compressed tiles with a checksum mismatch", async () => {
    const compressed = new Uint8Array(gzipSync(new TextEncoder().encode("{}")));
    const entry = makeManifest().assets.tiles[0];
    entry.asset.bytes = compressed.byteLength;
    entry.asset.sha256 = "0".repeat(64);
    globalThis.fetch = vi.fn(async () => new Response(compressed, { status: 200 })) as typeof fetch;

    await expect(fetchCitywideBusinessSemanticTile(entry, new AbortController().signal))
      .rejects.toThrow(/compressed integrity/);
  });
});
