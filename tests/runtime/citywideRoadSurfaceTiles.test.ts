import { afterEach, describe, expect, it, vi } from "vitest";
import { loadCitywideRoadSurfaceTileIndex } from "../../src/world/citywideRoadSurfaceTiles";

const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; vi.restoreAllMocks(); });

function makeIndex(assetFile = "tile-0-0.json.gz") {
  const asset = { file: assetFile, sha256: "a".repeat(64), bytes: 100, uncompressed_bytes: 500,
    uncompressed_sha256: "b".repeat(64), compression: "gzip" as const };
  return {
    type: "STLCitywideRoadSurfaceTileIndex" as const, schema_version: "1.0.0" as const, tile_size_m: 500,
    coordinate_reference: { projected: "EPSG:6344" as const, units: "metres" as const,
      axis_order: ["east", "north"] as ["east", "north"], vertical: "NAVD88 metres relative to the project anchor elevation" },
    preview_frame: { status: "temporary-simulation-frame-not-production-world-origin",
      anchor_projected_m: [745068.2996751404, 4278870.558401982] as [number, number] },
    source: { provider: "OpenStreetMap contributors" as const, license: "ODbL-1.0" as const,
      conformance_manifest_sha256: "c".repeat(64), terrain_header_sha256: "d".repeat(64), terrain_binary_gzip_sha256: "e".repeat(64) },
    summary: { tile_count: 1, surface_count: 1, triangle_count: 2, vertex_count: 6,
      source_corridor_count: 1, rendered_source_corridor_count: 1, source_ground_surface_count: 1,
      omitted_ground_surface_count: 0, omitted_ground_source_corridor_count: 0, omitted_ground_area_m2: 0,
      source_ground_area_m2: 100, emitted_ground_area_m2: 100, max_tile_triangle_count: 2,
      ground_coverage_complete: true, outside_terrain_grid_omitted_area_m2: 0 },
    tiles: [{ tile_id: "road-surfaces/0/0", tile_x: 0, tile_y: 0,
      bounds_local_m: [0, 0, 500, 500] as [number, number, number, number],
      surface_count: 1, triangle_count: 2, vertex_count: 6, geometry_asset: asset }],
  };
}
async function sha256(bytes: Uint8Array): Promise<string> {
  const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}
async function gzipBytes(bytes: Uint8Array): Promise<Uint8Array> {
  const compressed = await new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream("gzip"))).arrayBuffer();
  return new Uint8Array(compressed);
}
function omittedRecord(area: number) {
  return { surface_id: "tile:0:0/component:osm:way:2/part:0", tile_id: "0:0", grade_group_key: "ground:0",
    grade_classification: "ground", source_corridor_ids: ["osm:way:2"], status: "omitted_by_terrain_coverage",
    source_triangle_count: 1, emitted_triangle_count: 0, source_area_m2: area, emitted_area_m2: 0,
    no_data_omitted_area_m2: 0, outside_grid_omitted_area_m2: area, area_balance_error_m2: 0, triangles: [] };
}
async function installFetch(index: ReturnType<typeof makeIndex>, records: Array<ReturnType<typeof omittedRecord>> = []) {
  const indexBytes = new TextEncoder().encode(JSON.stringify(index) + "\n");
  const rawSidecar = new TextEncoder().encode(records.map(record => JSON.stringify(record)).join("\n") + (records.length ? "\n" : ""));
  const compressedSidecar = await gzipBytes(rawSidecar);
  const omittedAsset = { file: "omitted-ground-surfaces.jsonl.gz", sha256: await sha256(compressedSidecar),
    bytes: compressedSidecar.byteLength, uncompressed_bytes: rawSidecar.byteLength,
    uncompressed_sha256: await sha256(rawSidecar), compression: "gzip" as const,
    media_type: "application/gzip", record_count: records.length };
  const manifest = { ...index, index_sha256: await sha256(indexBytes), omitted_ground_asset: omittedAsset };
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("manifest.json")) return new Response(JSON.stringify(manifest), { status: 200 });
    if (url.includes("omitted-ground-surfaces.jsonl.gz")) {
      return new Response(compressedSidecar.buffer.slice(compressedSidecar.byteOffset,
        compressedSidecar.byteOffset + compressedSidecar.byteLength) as ArrayBuffer, { status: 200 });
    }
    return new Response(indexBytes.buffer.slice(indexBytes.byteOffset, indexBytes.byteOffset + indexBytes.byteLength) as ArrayBuffer, { status: 200 });
  });
  globalThis.fetch = fetchMock as typeof fetch;
  return fetchMock;
}
function applyOmission(index: ReturnType<typeof makeIndex>, area: number) {
  index.summary.source_corridor_count = 2;
  index.summary.source_ground_surface_count = 2;
  index.summary.omitted_ground_surface_count = 1;
  index.summary.omitted_ground_source_corridor_count = 1;
  index.summary.omitted_ground_area_m2 = area;
  index.summary.source_ground_area_m2 = 100;
  index.summary.emitted_ground_area_m2 = 100 - area;
  index.summary.ground_coverage_complete = false;
  index.summary.outside_terrain_grid_omitted_area_m2 = area;
}

describe("citywide terrain-conformed road surface tile index", () => {
  it("verifies the manifest, index, and empty omission sidecar", async () => {
    const fetchMock = await installFetch(makeIndex());
    const result = await loadCitywideRoadSurfaceTileIndex();
    expect(result.tiles).toHaveLength(1);
    expect(result.tiles[0].tile_id).toBe("road-surfaces/0/0");
    expect(result.summary.triangle_count).toBe(2);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
  it("accepts a small, explicitly audited terrain-edge omission", async () => {
    const index = makeIndex(); applyOmission(index, 0.2);
    await installFetch(index, [omittedRecord(0.2)]);
    const result = await loadCitywideRoadSurfaceTileIndex();
    expect(result.summary.ground_coverage_complete).toBe(false);
    expect(result.summary.omitted_ground_area_m2 / result.summary.source_ground_area_m2).toBeCloseTo(0.002);
  });
  it("rejects terrain omission above the reviewed 0.5 percent limit", async () => {
    const index = makeIndex(); applyOmission(index, 0.6);
    const fetchMock = await installFetch(index, [omittedRecord(0.6)]);
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/Unsupported or inconsistent/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it("rejects omitted-ground sidecar accounting that differs from the manifest", async () => {
    const index = makeIndex(); applyOmission(index, 0.2);
    await installFetch(index, [omittedRecord(0.1)]);
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/sidecar accounting/);
  });
  it("rejects a tile that exceeds the runtime resident triangle budget", async () => {
    const index = makeIndex(); index.summary.max_tile_triangle_count = 650001;
    const fetchMock = await installFetch(index);
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/Unsupported or inconsistent/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it("rejects an index whose bytes do not match the manifest checksum", async () => {
    const index = makeIndex();
    const indexBytes = new TextEncoder().encode(JSON.stringify(index) + "\n");
    const manifest = { ...index, index_sha256: "0".repeat(64), omitted_ground_asset: {
      file: "omitted-ground-surfaces.jsonl.gz", sha256: "a".repeat(64), bytes: 20,
      uncompressed_bytes: 0, uncompressed_sha256: "b".repeat(64), compression: "gzip", record_count: 0 } };
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => String(input).endsWith("manifest.json")
      ? new Response(JSON.stringify(manifest), { status: 200 })
      : new Response(indexBytes.buffer as ArrayBuffer, { status: 200 })) as typeof fetch;
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/index checksum/);
  });
  it("rejects unsafe tile asset paths", async () => {
    const fetchMock = await installFetch(makeIndex("../outside.json.gz"));
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/unsafe asset/);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  it("rejects tile entries whose triangle and vertex counts disagree", async () => {
    const index = makeIndex(); index.tiles[0].vertex_count = 5;
    const fetchMock = await installFetch(index);
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/invalid tile entry/);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  it("rejects aggregate index counts that do not match tile entries", async () => {
    const index = makeIndex(); index.summary.triangle_count = 3; index.summary.vertex_count = 9;
    const fetchMock = await installFetch(index);
    await expect(loadCitywideRoadSurfaceTileIndex()).rejects.toThrow(/aggregate counts/);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
