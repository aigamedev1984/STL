import { afterEach, describe, expect, it, vi } from "vitest";
import { gzipSync } from "node:zlib";
import { Mesh, PerspectiveCamera } from "three";
import { loadCitywideTerrain } from "../../src/world/citywideAssets";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function makePackage() {
  const values = new Float32Array([0, 1, 2, 3]);
  const raw = new Uint8Array(values.buffer);
  const compressed = new Uint8Array(gzipSync(raw));
  const digest = async (bytes: Uint8Array): Promise<string> => {
    const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
    const hash = await crypto.subtle.digest("SHA-256", buffer);
    return Array.from(new Uint8Array(hash), value => value.toString(16).padStart(2, "0")).join("");
  };
  return { values, raw, compressed, digest };
}

describe("citywide terrain asset loader", () => {
  it("verifies both payload hashes and returns a renderable terrain grid", async () => {
    const fixture = makePackage();
    const header = {
      type: "STLCitywideTerrainGrid",
      schema_version: "1.0.0",
      width: 2,
      height: 2,
      origin_east: 0,
      origin_north: 1,
      spacing_east: 1,
      spacing_north: 1,
      anchor_elevation_metres: 100,
      data_bytes: fixture.raw.byteLength,
      data_sha256: await fixture.digest(fixture.raw),
      data_gzip_bytes: fixture.compressed.byteLength,
      data_gzip_sha256: await fixture.digest(fixture.compressed),
      no_data_count: 0,
      elevation_min_relative_metres: 0,
      elevation_max_relative_metres: 3,
      preview_frame: {
        status: "provisional_not_production_world_origin",
        anchor_easting: 745068,
        anchor_northing: 4278870,
      },
      coordinate_reference: { horizontal: "EPSG:6344", vertical: "EPSG:5703" },
      vertical_base: "relative_to_provisional_preview_anchor",
      data_encoding: "gzip-compressed little-endian float32 row-major",
      source: {
        provider: "U.S. Geological Survey 3D Elevation Program",
        license: "US Government Public Domain",
        vertical_datums: ["North American Vertical Datum of 1988 (NAVD 88)"],
        catalog_intersection_candidates: [{}],
      },
    };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("terrain-citywide.json")) {
        return new Response(JSON.stringify(header), { status: 200 });
      }
      return new Response(fixture.compressed.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;

    const result = await loadCitywideTerrain();
    expect(result.header.type).toBe("STLCitywideTerrainGrid");
    expect(result.width).toBe(2);
    expect(result.sampleHeight(0.5, 0.5)).toBeCloseTo(1.5);
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.position.set(0.5, 100, -0.5);
    camera.lookAt(0.5, 0, -0.5);
    result.update(camera, 0);
    expect(result.getStats().residentTiles).toBe(1);
    expect(result.group.children[0]).toBeInstanceOf(Mesh);
    result.dispose();
  });

  it("rejects a compressed payload that does not match the header hash", async () => {
    const fixture = makePackage();
    const header = {
      type: "STLCitywideTerrainGrid",
      schema_version: "1.0.0",
      width: 2,
      height: 2,
      origin_east: 0,
      origin_north: 1,
      spacing_east: 1,
      spacing_north: 1,
      anchor_elevation_metres: 100,
      data_bytes: fixture.raw.byteLength,
      data_sha256: await fixture.digest(fixture.raw),
      data_gzip_bytes: fixture.compressed.byteLength,
      data_gzip_sha256: "0".repeat(64),
      no_data_count: 0,
      elevation_min_relative_metres: 0,
      elevation_max_relative_metres: 3,
      preview_frame: {
        status: "provisional_not_production_world_origin",
        anchor_easting: 745068,
        anchor_northing: 4278870,
      },
      coordinate_reference: { horizontal: "EPSG:6344", vertical: "EPSG:5703" },
      vertical_base: "relative_to_provisional_preview_anchor",
      data_encoding: "gzip-compressed little-endian float32 row-major",
      source: {
        provider: "U.S. Geological Survey 3D Elevation Program",
        license: "US Government Public Domain",
        vertical_datums: ["NAVD88"],
        catalog_intersection_candidates: [{}],
      },
    };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      return String(input).includes("terrain-citywide.json")
        ? new Response(JSON.stringify(header), { status: 200 })
        : new Response(fixture.compressed.buffer as ArrayBuffer, { status: 200 });
    }) as typeof fetch;
    await expect(loadCitywideTerrain()).rejects.toThrow(/compressed integrity/);
  });
});
