import { describe, expect, it } from "vitest";
import { constrainWaterElevationToShoreline } from "../../src/world/citywideWaterTiles";

describe("citywide water shoreline elevation", () => {
  it("keeps water below the lowest adjacent shoreline sample", () => {
    expect(constrainWaterElevationToShoreline([4.2, 5.1, 4.8], null)).toBeCloseTo(3.85);
  });

  it("clamps tagged water elevations that would flood adjacent land", () => {
    expect(constrainWaterElevationToShoreline([4.2, 5.1, 4.8], 9)).toBeCloseTo(3.85);
  });

  it("preserves lower defensible tagged water elevations", () => {
    expect(constrainWaterElevationToShoreline([4.2, 5.1, 4.8], 2.7)).toBe(2.7);
  });

  it("does not invent a water level when shoreline samples are unavailable", () => {
    expect(constrainWaterElevationToShoreline([null, Number.NaN], null)).toBeNull();
  });
});
