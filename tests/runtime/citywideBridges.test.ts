import { describe, expect, it } from "vitest";
import { bridgeRoadWidth, requiredBridgeRise } from "../../src/world/citywideBridges";

describe("citywide beam bridge dimensions", () => {
  it("uses wider decks for higher-capacity road classes", () => {
    expect(bridgeRoadWidth("motorway")).toBeGreaterThan(bridgeRoadWidth("primary"));
    expect(bridgeRoadWidth("primary")).toBeGreaterThan(bridgeRoadWidth("residential"));
    expect(bridgeRoadWidth("residential")).toBeGreaterThan(bridgeRoadWidth("service"));
    expect(bridgeRoadWidth("residential")).toBeGreaterThan(bridgeRoadWidth("footway"));
    expect(bridgeRoadWidth("footway")).toBe(2);
    expect(bridgeRoadWidth("cycleway")).toBe(2.5);
    expect(bridgeRoadWidth("steps")).toBe(1.5);
  });

  it("provides a conservative default for unclassified bridge roads", () => {
    expect(bridgeRoadWidth(null)).toBe(5.5);
    expect(bridgeRoadWidth("unmapped_class")).toBe(5.5);
  });
});

describe("beam bridge water clearance", () => {
  it("raises the deck so every sampled crossing point clears the highest water surface", () => {
    const startY = 2;
    const endY = 3;
    const total = 100;
    const samples = [{ distance: 25, elevation: 5 }, { distance: 50, elevation: 7 }, { distance: 75, elevation: 4 }];
    const rise = requiredBridgeRise(startY, endY, total, samples, 0.75);
    for (const sample of samples) {
      const t = sample.distance / total;
      const deckY = startY + (endY - startY) * t + rise * 4 * t * (1 - t);
      expect(deckY).toBeGreaterThanOrEqual(sample.elevation + 0.75 - 1e-9);
    }
  });

  it("raises the deck above terrain that rises beneath the bridge span", () => {
    const samples = [{ distance: 50, elevation: 8, clearance: 0.4 }];
    const rise = requiredBridgeRise(2, 2, 100, samples);
    const deckY = 2 + rise;
    expect(deckY).toBeGreaterThanOrEqual(8.4 - 1e-9);
  });

  it("retains the minimum design camber when no water is crossed", () => {
    expect(requiredBridgeRise(2, 3, 40, [])).toBe(1.35);
  });
});
