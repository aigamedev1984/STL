import { describe, expect, it } from "vitest";
import { LineSegments, Mesh } from "three";
import { createBuildingPreview, type PreviewBuildingLayer } from "../../src/world/buildingPreview";

const polygon = {
  type: "Polygon" as const,
  coordinates: [[[-10, -10], [10, -10], [10, 10], [-10, 10], [-10, -10]]],
};

describe("downtown building preview geometry", () => {
  it("extrudes only explicitly tagged display heights and retains unknown footprints", () => {
    const layer: PreviewBuildingLayer = {
      type: "STLPreviewBuildingLayer",
      schema_version: "0.1.0",
      feature_count: 2,
      features: [
        { id: "known", geometry: polygon, height_m: 12.5, height_status: "source_tagged_unvalidated" },
        { id: "unknown", geometry: polygon, height_m: null, height_status: "unknown" },
      ],
    };
    const result = createBuildingPreview(layer, -8.5);
    expect(result.footprintCount).toBe(2);
    expect(result.extrudedBuildingCount).toBe(1);
    expect(result.group.children).toHaveLength(2);
    const buildingMesh = result.group.children[0] as import("three").Mesh;
    buildingMesh.geometry.computeBoundingBox();
    expect(buildingMesh.geometry.boundingBox?.min.y).toBeCloseTo(-8.5);
    expect(buildingMesh.geometry.boundingBox?.max.y).toBeCloseTo(4);
    result.group.traverse((object) => {
      if (object instanceof Mesh) {
        object.geometry.dispose();
        if (Array.isArray(object.material)) object.material.forEach((material) => material.dispose());
        else object.material.dispose();
      }
      if (object instanceof LineSegments) {
        object.geometry.dispose();
        object.material.dispose();
      }
    });
  });

  it("extrudes bounded low-confidence residential estimates in a distinct layer", () => {
    const layer: PreviewBuildingLayer = {
      type: "STLPreviewBuildingLayer",
      schema_version: "0.1.0",
      feature_count: 1,
      source: { kind: "estimated_residential", attribution: "FEMA / ORNL USA Structures; ODbL-1.0" },
      features: [{ id: "estimate:1", geometry: polygon, height_m: 5.2, height_status: "estimated_residential" }],
    };
    const result = createBuildingPreview(layer, -8.5);
    expect(result.extrudedBuildingCount).toBe(1);
    expect(result.group.children[0].name).toBe("estimated-residential-building-massing");
    result.group.traverse((object) => {
      if (object instanceof Mesh) {
        object.geometry.dispose();
        if (Array.isArray(object.material)) object.material.forEach((material) => material.dispose());
        else object.material.dispose();
      }
      if (object instanceof LineSegments) {
        object.geometry.dispose();
        object.material.dispose();
      }
    });
  });

  it("renders legacy unverified residential estimates with a softer visual treatment", () => {
    const layer: PreviewBuildingLayer = {
      type: "STLPreviewBuildingLayer",
      schema_version: "0.1.0",
      feature_count: 1,
      source: { kind: "estimated_residential_legacy", attribution: "NGA / FEMA; ODbL-1.0" },
      features: [{ id: "estimate:legacy:1", geometry: polygon, height_m: 5.0, height_status: "estimated_residential" }],
    };
    const result = createBuildingPreview(layer, -8.5);
    expect(result.extrudedBuildingCount).toBe(1);
    expect(result.group.children[0].name).toBe("legacy-estimated-residential-building-massing");
    result.group.traverse((object) => {
      if (object instanceof Mesh) {
        object.geometry.dispose();
        if (Array.isArray(object.material)) object.material.forEach((material) => material.dispose());
        else object.material.dispose();
      }
      if (object instanceof LineSegments) {
        object.geometry.dispose();
        object.material.dispose();
      }
    });
  });

  it("drapes building bases and footprint outlines to sampled terrain", () => {
    const layer:PreviewBuildingLayer={type:"STLPreviewBuildingLayer",schema_version:"0.1.0",feature_count:1,
      features:[{id:"slope",geometry:polygon,height_m:12.5,height_status:"source_tagged_unvalidated"}]};
    const result=createBuildingPreview(layer,-8.5,()=>3);
    const building=result.group.children[0] as Mesh;
    building.geometry.computeBoundingBox();
    expect(building.geometry.boundingBox?.min.y).toBeCloseTo(-5.5);
    expect(building.geometry.boundingBox?.max.y).toBeCloseTo(7);
    result.group.traverse(object=>{if(object instanceof Mesh){object.geometry.dispose();(object.material as import("three").Material).dispose();}
      if(object instanceof LineSegments){object.geometry.dispose();object.material.dispose();}});
  });

  it("creates distinct gameplay-scale massing for residential, commercial, and civic buildings without reliable heights", () => {
    const layer: PreviewBuildingLayer = {
      type: "STLPreviewBuildingLayer", schema_version: "1.0.0", feature_count: 3,
      features: [
        { id: "home", geometry: polygon, height_m: null, height_status: "unknown", semantic_class: "residential" },
        { id: "shop", geometry: polygon, height_m: null, height_status: "unknown", semantic_class: "non_residential", game_category: "retail" },
        { id: "school", geometry: polygon, height_m: null, height_status: "unknown", semantic_class: "non_residential", game_category: "education" },
      ],
    };
    const result = createBuildingPreview(layer, -8.5);
    expect(result.extrudedBuildingCount).toBe(3);
    expect(result.group.children.map(child => child.name).sort()).toEqual([
      "citywide-civic-building-massing", "citywide-commercial-building-massing",
      "citywide-residential-building-massing", "overture-building-footprint-outlines",
    ].sort());
    result.group.traverse(object => {
      if (object instanceof Mesh) { object.geometry.dispose(); (object.material as import("three").Material).dispose(); }
      if (object instanceof LineSegments) { object.geometry.dispose(); object.material.dispose(); }
    });
  });

  it("rejects duplicate feature IDs and open polygon rings", () => {
    const duplicate: PreviewBuildingLayer = {
      type: "STLPreviewBuildingLayer", schema_version: "0.1.0", feature_count: 2,
      features: [
        { id: "same", geometry: polygon, height_m: null, height_status: "unknown" },
        { id: "same", geometry: polygon, height_m: null, height_status: "unknown" },
      ],
    };
    expect(() => createBuildingPreview(duplicate)).toThrow(/unique/);
    const open = structuredClone(duplicate);
    open.features = [{ id: "open", geometry: { type: "Polygon", coordinates: [[[-1, -1], [1, -1], [1, 1], [-1, 1]]] }, height_m: null, height_status: "unknown" }];
    expect(() => createBuildingPreview(open)).toThrow(/closed/);
  });

  it("quarantines invalid source height states instead of extruding them", () => {
    const layer: PreviewBuildingLayer = {
      type: "STLPreviewBuildingLayer", schema_version: "0.1.0", feature_count: 1,
      features: [{ id: "bad", geometry: polygon, height_m: 192, height_status: "quarantined_outlier" }],
    };
    const result = createBuildingPreview(layer);
    expect(result.extrudedBuildingCount).toBe(0);
    expect(result.quarantinedHeightCount).toBe(1);
    expect(result.group.children).toHaveLength(1);
  });
});
