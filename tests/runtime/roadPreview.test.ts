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
    const mesh=result.group.children.find(child=>child.name==="road-class-primary") as Mesh;
    mesh.geometry.computeBoundingBox();
    expect(mesh.geometry.boundingBox?.max.y).toBeCloseTo(-8.2);
    expect(mesh.geometry.getIndex()?.count).toBe(48);
    expect(mesh.geometry.getAttribute("normal").getY(0)).toBeGreaterThan(0.99);
    result.group.traverse(object=>{if(object instanceof Mesh){object.geometry.dispose();(object.material as import("three").Material).dispose();}});
  });
  it("subdivides long road edges and follows intermediate terrain elevations", () => {
    const layer:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"1.0.0",feature_count:1,
      features:[{id:"graded-road",geometry:{type:"LineString",coordinates:[[0,0],[12,0]]},road_class:"residential"}]};
    let samples=0;
    const result=createRoadPreview(layer,-8.5,(east)=>{samples+=1;return east*0.1;});
    const mesh=result.group.children[0] as Mesh;
    const positions=mesh.geometry.getAttribute("position");
    expect(positions.count).toBe(8);
    expect(samples).toBe(6);
    expect(positions.getY(0)).toBeCloseTo(-8.2);
    expect(positions.getY(2)).toBeCloseTo(-7.6);
    expect(positions.getY(4)).toBeCloseTo(-7.6);
    expect(positions.getY(6)).toBeCloseTo(-7.0);
    mesh.geometry.dispose(); (mesh.material as import("three").Material).dispose();
  });
  it("shares mitered corner vertices so bent roads have no open seams or spikes", () => {
    const layer: PreviewRoadLayer = {
      type: "STLPreviewRoadLayer", schema_version: "1.0.0", feature_count: 1,
      features: [{ id: "right-angle", geometry: { type: "LineString", coordinates: [[0, 0], [10, 0], [10, 10]] }, road_class: "residential" }],
    };
    const result = createRoadPreview(layer);
    const mesh = result.group.children[0] as Mesh;
    const positions = mesh.geometry.getAttribute("position");
    // The incoming and outgoing ribbons reuse the exact same mitered edge
    // coordinates at the bend, instead of leaving butt-cap gaps.
    expect(positions.getX(6)).toBeCloseTo(positions.getX(8));
    expect(positions.getY(6)).toBeCloseTo(positions.getY(8));
    expect(positions.getZ(6)).toBeCloseTo(positions.getZ(8));
    expect(positions.getX(7)).toBeCloseTo(positions.getX(9));
    expect(positions.getZ(7)).toBeCloseTo(positions.getZ(9));
    expect(positions.getX(6)).toBeCloseTo(12);
    expect(positions.getZ(6)).toBeCloseTo(2);
    mesh.geometry.dispose();
    (mesh.material as import("three").Material).dispose();
  });
  it("renders a terrain-draped polygon fitted to connected road widths instead of a circular cap", () => {
    const layer: PreviewRoadLayer = {
      type: "STLPreviewRoadLayer", schema_version: "1.0.0", feature_count: 2,
      features: [
        { id: "north-south", geometry: { type: "LineString", coordinates: [[0, -12], [0, 12]] }, road_class: "residential" },
        { id: "east-west", geometry: { type: "LineString", coordinates: [[-12, 0], [12, 0]] }, road_class: "service" },
      ],
      junctions: [{
        id: "osm:junction:42", position_local_m: [0, 0], polygon_local_m: [[-2, 0], [0, -2], [2, 0], [0, 2]],
        road_class: "residential", source_node_id: 42, connecting_way_count: 3,
      }],
    };
    const result = createRoadPreview(layer, -8.5, () => 2);
    const junction = result.group.children.find(child => child.name === "road-junctions-residential") as Mesh;
    expect(junction).toBeDefined();
    expect(junction.renderOrder).toBe(100);
    expect(junction.geometry.getAttribute("position").count).toBe(4);
    expect(junction.geometry.getIndex()?.count).toBe(6);
    expect(junction.geometry.getAttribute("position").getY(0)).toBeCloseTo(-6.185);
    expect(junction.geometry.getAttribute("position").getX(0)).toBeCloseTo(-2);
    result.group.traverse(object => {
      if (object instanceof Mesh) {
        object.geometry.dispose();
        (object.material as import("three").Material).dispose();
      }
    });
  });

  it("uses mapped width and lane metadata before class defaults", () => {
    const explicit:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"1.0.0",feature_count:1,
      features:[{id:"wide",geometry:{type:"LineString",coordinates:[[0,0],[0,10]]},road_class:"residential",width:"12 m"}]};
    const explicitResult=createRoadPreview(explicit);
    const explicitMesh=explicitResult.group.children[0] as Mesh;
    explicitMesh.geometry.computeBoundingBox();
    expect(explicitMesh.geometry.boundingBox?.max.x).toBeCloseTo(6);
    expect(explicitMesh.geometry.boundingBox?.min.x).toBeCloseTo(-6);
    explicitMesh.geometry.dispose(); (explicitMesh.material as import("three").Material).dispose();

    const lanes:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"1.0.0",feature_count:1,
      features:[{id:"lanes",geometry:{type:"LineString",coordinates:[[0,0],[0,10]]},road_class:"residential",lanes:"2"}]};
    const lanesResult=createRoadPreview(lanes);
    const lanesMesh=lanesResult.group.children[0] as Mesh;
    lanesMesh.geometry.computeBoundingBox();
    expect(lanesMesh.geometry.boundingBox?.max.x).toBeCloseTo(3.2);
    expect(lanesMesh.geometry.boundingBox?.min.x).toBeCloseTo(-3.2);
    lanesMesh.geometry.dispose(); (lanesMesh.material as import("three").Material).dispose();
  });
  it("omits road edges that cross terrain NoData", () => {
    const layer:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"0.1.0",feature_count:1,
      features:[{id:"water-bridge",geometry:{type:"LineString",coordinates:[[0,0],[10,0]]},road_class:"primary"}]};
    const result=createRoadPreview(layer,-8.5,()=>null);
    expect(result.roadCount).toBe(1); expect(result.skippedEdgeCount).toBe(2);
    expect(result.group.children).toHaveLength(0);
  });
  it("skips road edges beyond the terrain grid instead of aborting the layer", () => {
    const layer:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"0.1.0",feature_count:1,
      features:[{id:"outside",geometry:{type:"LineString",coordinates:[[0,0],[10,0]]},road_class:"primary"}]};
    const result=createRoadPreview(layer,-8.5,()=>{throw new Error("Terrain sample lies outside the preview grid.");});
    expect(result.roadCount).toBe(1); expect(result.skippedEdgeCount).toBe(2);
    expect(result.group.children).toHaveLength(0);
  });
  it("supports MultiLineString and skips zero-length edges", () => {
    const layer:PreviewRoadLayer={type:"STLPreviewRoadLayer",schema_version:"0.1.0",feature_count:1,
      features:[{id:"multi",geometry:{type:"MultiLineString",coordinates:[[[0,0],[0,0],[10,0]],[[20,0],[20,10]]]},road_class:"footway"}]};
    const result=createRoadPreview(layer); expect(result.pathCount).toBe(2); expect(result.group.children).toHaveLength(1);
    const mesh=result.group.children[0] as Mesh; expect(mesh.geometry.getIndex()?.count).toBe(24);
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
