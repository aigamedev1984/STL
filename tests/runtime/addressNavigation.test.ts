import { describe, expect, it, vi } from "vitest";
import {
  geocodeStLouisAddress,
  projectWgs84ToLocalFrame,
  projectWgs84ToUtm15N,
} from "../../src/world/addressNavigation";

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

describe("explicit Saint Louis address lookup", () => {
  it("requests one bounded Saint Louis result and caches the response", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify([{
      lat: "38.624523",
      lon: "-90.184914",
      display_name: "Gateway Arch, St. Louis, Missouri, United States",
      category: "tourism",
      type: "attraction",
    }]), { status: 200, headers: { "Content-Type": "application/json" } }));

    const first = await geocodeStLouisAddress(
      "  Gateway Arch  ",
      "https://nominatim.openstreetmap.org/search",
      fetcher,
    );
    const second = await geocodeStLouisAddress(
      "Gateway Arch",
      "https://nominatim.openstreetmap.org/search",
      fetcher,
    );

    expect(first).toEqual(second);
    expect(fetcher).toHaveBeenCalledTimes(1);
    const requestedUrl = new URL(String(fetcher.mock.calls[0][0]));
    expect(requestedUrl.searchParams.get("format")).toBe("jsonv2");
    expect(requestedUrl.searchParams.get("limit")).toBe("1");
    expect(requestedUrl.searchParams.get("bounded")).toBe("1");
    expect(requestedUrl.searchParams.get("countrycodes")).toBe("us");
    expect(requestedUrl.searchParams.get("q")).toContain("St. Louis, Missouri, USA");
  });

  it("rejects non-HTTPS providers", async () => {
    await expect(geocodeStLouisAddress(
      "Gateway Arch",
      "http://nominatim.openstreetmap.org/search",
      vi.fn<typeof fetch>(),
    )).rejects.toThrow("must use HTTPS");
  });

  it("rejects geocoder results outside the Saint Louis search bounds", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify([{
      lat: "39.1",
      lon: "-90.2",
      display_name: "Outside Saint Louis",
    }]), { status: 200 }));
    await expect(geocodeStLouisAddress(
      "123 Example Street",
      "https://nominatim.openstreetmap.org/search",
      fetcher,
    )).rejects.toThrow("out-of-area");
  });
});
