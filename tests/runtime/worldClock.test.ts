import { describe, expect, it } from "vitest";
import { worldLightingAt } from "../../src/world/WorldClock";

describe("world lighting clock", () => {
  it("normalizes the day and wraps across midnight", () => {
    expect(worldLightingAt(1440).minuteOfDay).toBe(0);
    expect(worldLightingAt(-1).minuteOfDay).toBe(1439);
    expect(worldLightingAt(1500).minuteOfDay).toBe(60);
  });

  it("produces brighter daylight than midnight", () => {
    const midnight = worldLightingAt(0);
    const noon = worldLightingAt(720);
    expect(noon.daylight).toBeGreaterThan(midnight.daylight);
    expect(noon.directionalIntensity).toBeGreaterThan(midnight.directionalIntensity);
  });

  it("rejects non-finite time values", () => {
    expect(() => worldLightingAt(Number.NaN)).toThrow(RangeError);
  });
});
