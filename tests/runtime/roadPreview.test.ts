import { describe, expect, it } from "vitest";
import { Mesh } from "three";
import { createRoadPreview, type PreviewRoadLayer } from "../../src/world/roadPreview";

const line = { type: "LineString" as const, coordinates: [[-20,-10],[0,0],[20,10]] };
describe("downtown road preview geometry", () => {
  it("creates batched class-styled ribbons from local-metre centerlines", () => {
    const layer: PreviewRoadLayer = { type:"STLPreviewRoadLayer",schema_version:"0.1.0",feature_count:2,
      features:[{id:"primary",geometry:line,road_class:"primary"},
        {id:"residential",geometry:{type:"LineString",coordinates:[[0,-10],[0,10]]},road_class:"residential"}] };
    const result=createRoadPreview(layer,-8.5);
    expect(result.roadCount).toBe(2); expect(result.pathCount).toBe(2);
    expect(result.group.children).toHaveLength(2);
    expect(result.classCounts).toEqual({primary:1,residential:1});
    const mesh=result.group.children.find(child=>child.name==="overture-road-class-primary") as Mesh;
    mesh.geometry.computeBoundingBox();
    expect(mesh.geometry.boundingBox?.max.y).toBeCloseTo(-8.26);
    expect(mesh.geometry.getIndex()?.count).toBe(12);
    expect(mesh.geometry.getAttribute("normal").getY(0)).toBeGreaterThan(0.99);
    result.group.traverse(object=>{if(object instanceof Mesh){object.geometry.dispose();(object.material as import("three").Material).dispose();}});
  });
  it("omits road edges that cross terrain NoData", () => {
    const layer:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"0.1.0",feature_count:1,
      features:[{id:"water-bridge",geometry:{type:"LineString",coordinates:[[0,0],[10,0]]},road_class:"primary"}]};
    const result=createRoadPreview(layer,-8.5,()=>null);
    expect(result.roadCount).toBe(1); expect(result.skippedEdgeCount).toBe(1);
    expect(result.group.children).toHaveLength(0);
  });
  it("skips road edges beyond the terrain grid instead of aborting the layer", () => {
    const layer:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"0.1.0",feature_count:1,
      features:[{id:"outside",geometry:{type:"LineString",coordinates:[[0,0],[10,0]]},road_class:"primary"}]};
    const result=createRoadPreview(layer,-8.5,()=>{throw new Error("Terrain sample lies outside the preview grid.");});
    expect(result.roadCount).toBe(1); expect(result.skippedEdgeCount).toBe(1);
    expect(result.group.children).toHaveLength(0);
  });
  it("supports MultiLineString and skips zero-length edges", () => {
    const layer:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"0.1.0",feature_count:1,
      features:[{id:"multi",geometry:{type:"MultiLineString",coordinates:[[[0,0],[0,0],[10,0]],[[20,0],[20,10]]]},road_class:"footway"}]};
    const result=createRoadPreview(layer); expect(result.pathCount).toBe(2); expect(result.group.children).toHaveLength(1);
    const mesh=result.group.children[0] as Mesh; expect(mesh.geometry.getIndex()?.count).toBe(12);
    mesh.geometry.dispose(); (mesh.material as import("three").Material).dispose();
  });
  it("rejects duplicate IDs, short lines, and non-finite coordinates", () => {
    const layer:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"0.1.0",feature_count:2,
      features:[{id:"same",geometry:line,road_class:"primary"},{id:"same",geometry:line,road_class:"primary"}]};
    expect(()=>createRoadPreview(layer)).toThrow(/unique/);
    const short=structuredClone(layer); short.features=[{id:"short",geometry:{type:"LineString",coordinates:[[0,0]]},road_class:"primary"}];
    expect(()=>createRoadPreview(short)).toThrow(/two points/);
    const invalid=structuredClone(layer); invalid.features=[{id:"bad",geometry:{type:"LineString",coordinates:[[0,0],[Number.NaN,1]]},road_class:"primary"}];
    expect(()=>createRoadPreview(invalid)).toThrow(/finite/);
  });
});
