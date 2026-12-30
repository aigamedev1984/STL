import { describe, expect, it } from "vitest";
import {
  classifyBuildingMarkerCategory,
  createBuildingCategoryMarkers,
  type BuildingMarkerFeature,
} from "../../src/world/buildingCategoryMarkers";

function feature(
  id: string,
  semanticClass: string,
  building: string | null = null,
  buildingUse: string | null = null,
  height: number | null = null,
): BuildingMarkerFeature {
  return {
    id,
    geometry: {
      type: "Polygon",
      coordinates: [[
        [0, 0], [20, 0], [20, 10], [0, 10], [0, 0],
      ]],
    },
    height_m: height,
    semantic_class: semanticClass,
    building,
    building_use: buildingUse,
  };
}

describe("building category markers", () => {
  it("classifies only explicit residential and known non-residential OSM building uses", () => {
    expect(classifyBuildingMarkerCategory("residential", null, null)).toBe("residential");
    expect(classifyBuildingMarkerCategory("estimated_residential", null, null)).toBe("estimated_residential");
    expect(classifyBuildingMarkerCategory("non_residential", "retail", null)).toBe("commercial");
    expect(classifyBuildingMarkerCategory("non_residential", null, "office")).toBe("commercial");
    expect(classifyBuildingMarkerCategory("non_residential", "school", null)).toBe("civic");
    expect(classifyBuildingMarkerCategory("non_residential", "industrial", null)).toBe("industrial");
    expect(classifyBuildingMarkerCategory("non_residential", "garage", null)).toBeNull();
    expect(classifyBuildingMarkerCategory("unknown", null, null)).toBeNull();
  });

  it("creates compact instanced markers with stable source-ID mappings", () => {
    const result = createBuildingCategoryMarkers([
      feature("microsoft:global:res-1", "residential", null, null, 8),
      feature("fema-usa-structures:estimate-1", "estimated_residential", null, null, 6),
      feature("microsoft:global:shop-1", "non_residential", "retail", null, 12),
      feature("microsoft:global:civic-1", "non_residential", "hospital"),
      feature("microsoft:global:industrial-1", "non_residential", "industrial"),
      feature("microsoft:global:unknown-1", "unknown"),
      feature("microsoft:global:ancillary-1", "ancillary", "garage"),
    ], () => 4, -8.5);

    expect(result.counts).toEqual({
      residential: 1,
      estimated_residential: 1,
      commercial: 1,
      civic: 1,
      industrial: 1,
    });
    expect(result.group.children).toHaveLength(5);
    const categories = new Map(result.group.children.map(marker => [
      marker.userData.category as string,
      marker.userData.sourceFeatureIds as string[],
    ]));
    expect(categories.get("residential")).toEqual(["microsoft:global:res-1"]);
    expect(categories.get("estimated_residential")).toEqual(["fema-usa-structures:estimate-1"]);
    expect(categories.get("commercial")).toEqual(["microsoft:global:shop-1"]);
    expect(categories.get("civic")).toEqual(["microsoft:global:civic-1"]);
    expect(categories.get("industrial")).toEqual(["microsoft:global:industrial-1"]);
  });

  it("omits markers where the terrain sample is unavailable", () => {
    const result = createBuildingCategoryMarkers([
      feature("microsoft:global:res-1", "residential"),
    ], () => null);
    expect(result.counts.residential).toBe(0);
    expect(result.group.children).toHaveLength(0);
  });
});
