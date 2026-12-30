import { describe, expect, it } from "vitest";
import { bridgeRoadWidth } from "../../src/world/citywideBridges";

describe("citywide beam bridge dimensions", () => {
  it("uses wider decks for higher-capacity road classes", () => {
    expect(bridgeRoadWidth("motorway")).toBeGreaterThan(bridgeRoadWidth("primary"));
    expect(bridgeRoadWidth("primary")).toBeGreaterThan(bridgeRoadWidth("residential"));
    expect(bridgeRoadWidth("residential")).toBeGreaterThan(bridgeRoadWidth("service"));
  });

  it("provides a conservative default for unclassified bridge roads", () => {
    expect(bridgeRoadWidth(null)).toBe(5.5);
    expect(bridgeRoadWidth("unmapped_class")).toBe(5.5);
  });
});
