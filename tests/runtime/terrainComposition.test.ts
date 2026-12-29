import { describe, expect, it } from "vitest";
import { createCompositeTerrainSampler, getTerrainOverlayBaseY } from "../../src/world/terrainComposition";

describe("terrain vertical-anchor composition", () => {
  it("converts downtown samples into the citywide anchor frame", () => {
    const sampler = createCompositeTerrainSampler(
      () => 5,
      () => 9,
      136.24442336694352,
      136.37397346304624,
    );
    expect(sampler(0, 0)).toBeCloseTo(4.87044990389728, 10);
  });

  it("falls back to citywide samples when downtown is outside coverage or NoData", () => {
    const sampler = createCompositeTerrainSampler(
      () => { throw new Error("Terrain sample lies outside the preview grid."); },
      () => 9,
      100,
      110,
    );
    expect(sampler(0, 0)).toBe(9);
  });

  it("preserves the downtown-only frame when no citywide base is available", () => {
    const sampler = createCompositeTerrainSampler(() => 5, null, 100, null);
    expect(sampler(0, 0)).toBe(5);
  });

  it("positions the high-resolution overlay with only the intended clearance", () => {
    const baseY = getTerrainOverlayBaseY(
      -8.5,
      136.24442336694352,
      136.37397346304624,
      0.05,
    );
    expect(baseY).toBeCloseTo(-8.57955009610272, 10);
  });

  it("rejects a citywide sampler without its anchor elevation", () => {
    expect(() => createCompositeTerrainSampler(() => 1, () => 2, 100, null))
      .toThrow(/requires its vertical anchor elevation/);
  });
});
