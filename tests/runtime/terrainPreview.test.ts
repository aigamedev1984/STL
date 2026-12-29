import { describe, expect, it } from "vitest";
import { Mesh } from "three";
import { createTerrainPreview, type PreviewTerrainHeader } from "../../src/world/terrainPreview";

const header: PreviewTerrainHeader = {
  type:"STLPreviewTerrainGrid",schema_version:"0.1.0",width:3,height:3,
  origin_east:100,origin_north:200,spacing_east:4,spacing_north:4,
  data_bytes:36,data_sha256:"test",anchor_elevation_metres:100,no_data_count:0,
  elevation_min_relative_metres:0,elevation_max_relative_metres:8,
};
describe("USGS terrain preview mesh", () => {
  it("accepts the citywide terrain schema through the shared sampler", () => {
    const citywideHeader: PreviewTerrainHeader = {
      ...header, type: "STLCitywideTerrainGrid", schema_version: "1.0.0",
    };
    const result = createTerrainPreview(citywideHeader, new Float32Array([0,1,2,3,4,5,6,7,8]), -8.5);
    expect(result.sampleHeight(104, 196)).toBe(4);
    expect(result.group.children).toHaveLength(1);
    result.group.traverse(object => {
      if (object instanceof Mesh) {
        object.geometry.dispose();
        (object.material as import("three").Material).dispose();
      }
    });
  });

  it("builds upward-facing terrain triangles and samples the rendered triangle planes", () => {
    const values=new Float32Array([0,1,2,3,4,5,6,7,8]);
    const result=createTerrainPreview(header,values,-8.5);
    expect(result.width).toBe(3); expect(result.height).toBe(3);
    expect(result.sampleHeight(104,196)).toBe(4);
    expect(result.sampleHeight(102,198)).toBe(2);
    const mesh=result.group.children[0] as Mesh;
    expect(mesh.geometry.getIndex()?.count).toBe(24);
    expect(mesh.geometry.getAttribute("normal").getY(4)).toBeGreaterThan(0.7);
    expect(mesh.geometry.getAttribute("position").getY(4)).toBe(-4.5);
    mesh.geometry.dispose(); (mesh.material as import("three").Material).dispose();
  });
  it("uses the same top-right to bottom-left diagonal as the terrain mesh", () => {
    const diagonalHeader:PreviewTerrainHeader={...header,width:2,height:2,data_bytes:16,no_data_count:0,
      elevation_min_relative_metres:0,elevation_max_relative_metres:10};
    // TL, TR, BL are level; BR is elevated. At (0.75, 0.75), the
    // rendered second triangle is halfway from its shared diagonal to BR.
    const result=createTerrainPreview(diagonalHeader,new Float32Array([0,0,0,10]));
    expect(result.sampleHeight(103,197)).toBeCloseTo(5);
    result.group.traverse(object=>{if(object instanceof Mesh){object.geometry.dispose();(object.material as import("three").Material).dispose();}});
  });
  it("omits cells covered by NoData and refuses to sample across them", () => {
    const values=new Float32Array([0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15]);
    values[5]=Number.NaN;
    const noDataHeader:PreviewTerrainHeader={...header,width:4,height:4,data_bytes:64,no_data_count:1,
      elevation_min_relative_metres:0,elevation_max_relative_metres:15};
    const result=createTerrainPreview(noDataHeader,values);
    expect(result.noDataCount).toBe(1);
    expect(result.sampleHeight(104,196)).toBeNull();
    const mesh=result.group.children[0] as Mesh;
    expect(mesh.geometry.getIndex()?.count).toBe(30);
    mesh.geometry.dispose(); (mesh.material as import("three").Material).dispose();
  });
  it("rejects mismatched data and out-of-grid samples", () => {
    expect(()=>createTerrainPreview({...header,data_bytes:4},new Float32Array(9))).toThrow(/byte count/);
    const result=createTerrainPreview(header,new Float32Array(9));
    expect(()=>result.sampleHeight(1000,1000)).toThrow(/outside/);
    result.group.traverse(object=>{if(object instanceof Mesh){object.geometry.dispose();(object.material as import("three").Material).dispose();}});
  });
});
