import { describe, expect, it, vi } from "vitest";
import {
  geocodeStLouisAddress,
  parseAddressQuery,
  projectWgs84ToLocalFrame,
  projectWgs84ToUtm15N,
  type AddressSearchIndexRecord,
} from "../../src/world/addressNavigation";

async function sha256(value: string | Uint8Array): Promise<string> {
  const bytes = typeof value === "string" ? new TextEncoder().encode(value) : value;
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}

function addressRecord(
  baseHash: string,
  sourceFeatureId: string,
  longitude: number,
  latitude: number,
  options: Partial<AddressSearchIndexRecord> = {},
): AddressSearchIndexRecord {
  return {
    base_key_sha256: baseHash,
    unit_key_sha256: null,
    source_feature_id: sourceFeatureId,
    geometry_role: "area",
    boundary_relation: "inside",
    longitude,
    latitude,
    ...options,
  };
}

async function makeStaticAddressFetcher(records: AddressSearchIndexRecord[]) {
  const source = {
    provider: "OpenStreetMap",
    source_snapshot_sha256: "a".repeat(64),
    osm_manifest_sha256: "b".repeat(64),
    license: "ODbL-1.0",
    attribution: "© OpenStreetMap contributors",
  };
  const index = {
    type: "STLCitywideAddressSearchIndex",
    schema_version: "1.0.0",
    source,
    coordinate_reference: { coordinates: "OGC:CRS84", axis_order: ["longitude", "latitude"] },
    summary: { record_count: records.length },
    records,
  };
  const indexBytes = new TextEncoder().encode(JSON.stringify(index));
  const manifest = {
    type: "STLCitywideAddressSearchPackage",
    schema_version: "1.0.0",
    source,
    coordinate_reference: { coordinates: "OGC:CRS84", axis_order: ["longitude", "latitude"] },
    summary: { record_count: records.length },
    assets: {
      index: {
        file: "address-search-index.json",
        bytes: indexBytes.byteLength,
        sha256: await sha256(indexBytes),
      },
    },
    privacy_policy: { raw_addresses_included: false },
  };
  const fetcher = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(new Response(JSON.stringify(manifest), { status: 200 }))
    .mockResolvedValueOnce(new Response(indexBytes, { status: 200 }));
  return fetcher;
}

describe("STL address navigation coordinates", () => {
  it("projects the provisional Arch locator into EPSG:6344 / UTM zone 15N", () => {
    const projected = projectWgs84ToUtm15N(-90.184914, 38.624523);
    expect(projected.east).toBeCloseTo(745068.2997, 2);
    expect(projected.north).toBeCloseTo(4278870.5585, 2);
  });

  it("converts projected coordinates into the preview's anchor-relative frame", () => {
    const anchor = projectWgs84ToUtm15N(-90.184914, 38.624523);
    const local = projectWgs84ToLocalFrame(
      -90.184914, 38.624523, anchor.east, anchor.north,
    );
    expect(local.east).toBeCloseTo(0, 8);
    expect(local.north).toBeCloseTo(0, 8);
  });

  it("rejects invalid coordinate inputs and anchors", () => {
    expect(() => projectWgs84ToUtm15N(Number.NaN, 38.6)).toThrow(RangeError);
    expect(() => projectWgs84ToUtm15N(-90.2, 89)).toThrow(RangeError);
    expect(() => projectWgs84ToLocalFrame(-90.2, 38.6, Infinity, 0)).toThrow(RangeError);
  });
});

describe("provider-independent Saint Louis address lookup", () => {
  it("normalizes the same house-number and street key as the offline OSM compiler", async () => {
    const parsed = parseAddressQuery("2185 Clifton Ave St Louis MO 63139");
    expect(parsed.houseNumber).toBe("2185");
    expect(parsed.street).toBe("CLIFTON AVE");
    expect(parsed.baseKey).toBe("2185|CLIFTON AVE");
    expect(await sha256(parsed.baseKey)).toBe("3a591d74b9bb2afa4dd483da691543eb442ec6083997e91f556f416805ee687e");
    expect(parsed.unit).toBeNull();
    expect(parsed.unitKey).toBeNull();
  });

  it("strips the Saint Louis locality spelling from an unpunctuated query", () => {
    const parsed = parseAddressQuery("2185 Clifton Avenue Saint Louis Missouri 63139");
    expect(parsed.baseKey).toBe("2185|CLIFTON AVE");
  });

  it("extracts and normalizes unit numbers", async () => {
    const parsed = parseAddressQuery("100 Market Street Apt 2B, St. Louis, MO 63101");
    expect(parsed.baseKey).toBe("100|MARKET ST");
    expect(parsed.unit).toBe("2B");
    expect(parsed.unitKey).toBe("100|MARKET ST|2B");
    expect(await sha256(parsed.unitKey!)).toBe("42aedba5d3806ebe65ff120e7ca4c8864dad6264375862c2242fc683b5bb8743");
  });

  it("uses only same-origin static files and prefers a building footprint over a nearby address point", async () => {
    const baseHash = await sha256("2185|CLIFTON AVE");
    const fetcher = await makeStaticAddressFetcher([
      addressRecord(baseHash, "osm:node:100", -90.20001, 38.60001, { geometry_role: "point" }),
      addressRecord(baseHash, "osm:way:200", -90.20000, 38.60000, { geometry_role: "area" }),
    ]);

    const result = await geocodeStLouisAddress("2185 Clifton Ave, St. Louis, MO 63139", fetcher);
    expect(result.source).toBe("Bundled OpenStreetMap address index");
    expect(result.sourceFeatureId).toBe("osm:way:200");
    expect(result.latitude).toBeCloseTo(38.6, 5);
    expect(result.longitude).toBeCloseTo(-90.2, 5);
    expect(result.unitMatched).toBe(true);
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(String(fetcher.mock.calls[0][0])).toBe("./data/citywide-address-search/manifest.json");
    expect(String(fetcher.mock.calls[1][0])).toBe("./data/citywide-address-search/address-search-index.json?sha256=" + await sha256(JSON.stringify({
      type: "STLCitywideAddressSearchIndex",
      schema_version: "1.0.0",
      source: {
        provider: "OpenStreetMap",
        source_snapshot_sha256: "a".repeat(64),
        osm_manifest_sha256: "b".repeat(64),
        license: "ODbL-1.0",
        attribution: "© OpenStreetMap contributors",
      },
      coordinate_reference: { coordinates: "OGC:CRS84", axis_order: ["longitude", "latitude"] },
      summary: { record_count: 2 },
      records: [
        addressRecord(await sha256("2185|CLIFTON AVE"), "osm:node:100", -90.20001, 38.60001, { geometry_role: "point" }),
        addressRecord(await sha256("2185|CLIFTON AVE"), "osm:way:200", -90.2, 38.6, { geometry_role: "area" }),
      ],
    })));
    expect(fetcher.mock.calls.every(([url]) => !String(url).startsWith("http"))).toBe(true);
  });

  it("uses a supplied unit hash to disambiguate identical base addresses", async () => {
    const baseHash = await sha256("100|MARKET ST");
    const unit2B = await sha256("100|MARKET ST|2B");
    const unit3A = await sha256("100|MARKET ST|3A");
    const fetcher = await makeStaticAddressFetcher([
      addressRecord(baseHash, "osm:way:2b", -90.20, 38.60, { unit_key_sha256: unit2B }),
      addressRecord(baseHash, "osm:way:3a", -90.22, 38.62, { unit_key_sha256: unit3A }),
    ]);

    const result = await geocodeStLouisAddress("100 Market St Unit 2B, St Louis, MO", fetcher);
    expect(result.sourceFeatureId).toBe("osm:way:2b");
    expect(result.unitMatched).toBe(true);
  });

  it("reports ambiguous base addresses when multiple distant locations share a key", async () => {
    const baseHash = await sha256("100|MARKET ST");
    const fetcher = await makeStaticAddressFetcher([
      addressRecord(baseHash, "osm:way:1", -90.20, 38.60),
      addressRecord(baseHash, "osm:way:2", -90.22, 38.62),
    ]);
    await expect(geocodeStLouisAddress("100 Market St, St Louis, MO", fetcher))
      .rejects.toThrow("More than one mapped location");
  });

  it("returns a clear local no-match message without trying an external provider", async () => {
    const fetcher = await makeStaticAddressFetcher([]);
    await expect(geocodeStLouisAddress("99999 Unknown Rd, St Louis, MO", fetcher))
      .rejects.toThrow("No exact match was found in the bundled Saint Louis address index");
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("rejects raw address strings in the static index", async () => {
    const baseHash = await sha256("100|MARKET ST");
    const unsafeRecord = {
      ...addressRecord(baseHash, "osm:way:unsafe", -90.2, 38.6),
      street: "Market St",
    } as AddressSearchIndexRecord;
    const fetcher = await makeStaticAddressFetcher([unsafeRecord]);
    await expect(geocodeStLouisAddress("100 Market St, St Louis, MO", fetcher))
      .rejects.toThrow("bundled address index payload is invalid");
  });

  it("rejects an address index whose checksum does not match its manifest", async () => {
    const source = {
      provider: "OpenStreetMap",
      source_snapshot_sha256: "a".repeat(64),
      osm_manifest_sha256: "b".repeat(64),
      license: "ODbL-1.0",
      attribution: "© OpenStreetMap contributors",
    };
    const index = {
      type: "STLCitywideAddressSearchIndex",
      schema_version: "1.0.0",
      source,
      coordinate_reference: { coordinates: "OGC:CRS84", axis_order: ["longitude", "latitude"] },
      summary: { record_count: 0 },
      records: [],
    };
    const manifest = {
      type: "STLCitywideAddressSearchPackage",
      schema_version: "1.0.0",
      source,
      coordinate_reference: { coordinates: "OGC:CRS84", axis_order: ["longitude", "latitude"] },
      summary: { record_count: 0 },
      assets: { index: { file: "address-search-index.json", bytes: 0, sha256: "0".repeat(64) } },
      privacy_policy: { raw_addresses_included: false },
    };
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify(manifest), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(index), { status: 200 }));
    await expect(geocodeStLouisAddress("100 Market St, St Louis, MO", fetcher))
      .rejects.toThrow("failed its SHA-256 integrity check");
  });
});
