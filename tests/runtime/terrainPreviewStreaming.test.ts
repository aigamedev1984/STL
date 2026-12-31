import { PerspectiveCamera, type Mesh } from "three";
import { describe, expect, it } from "vitest";
import { createStreamedTerrainPreview, createTerrainPreview, type PreviewTerrainHeader } from "../../src/world/terrainPreview";

function makeGrid(width: number, height: number, values?: Float32Array): {
  header: PreviewTerrainHeader;
  elevations: Float32Array;
} {
  const elevations = values ?? Float32Array.from(
    { length: width * height },
    (_, index) => Math.floor(index / width) * 0.5 + (index % width) * 0.25,
  );
  return {
    header: {
      type: "STLCitywideTerrainGrid",
      schema_version: "1.0.0",
      width,
      height,
      origin_east: 0,
      origin_north: height - 1,
      spacing_east: 1,
      spacing_north: 1,
      data_bytes: elevations.length * Float32Array.BYTES_PER_ELEMENT,
      data_sha256: "0".repeat(64),
      anchor_elevation_metres: 0,
      no_data_count: elevations.filter(Number.isNaN).length,
      elevation_min_relative_metres: 0,
      elevation_max_relative_metres: 100,
    },
    elevations,
  };
}

function cameraAt(east: number, north: number): PerspectiveCamera {
  const camera = new PerspectiveCamera(60, 1, 0.1, 10000);
  camera.position.set(east, 100, -north);
  camera.lookAt(east, 0, -north);
  camera.updateMatrixWorld(true);
  return camera;
}

describe("streamed citywide terrain", () => {
  it("builds only a bounded number of chunks and preserves full-grid sampling", () => {
    const { header, elevations } = makeGrid(17, 17);
    const full = createTerrainPreview(header, elevations);
    const streamed = createStreamedTerrainPreview(header, elevations, -8.5, {
      tileCellSize: 8,
      maxResidentTiles: 4,
      maxDistanceM: 1000,
      maxTilesBuiltPerUpdate: 4,
      updateIntervalMs: 0,
    });

    expect(streamed.group.children).toHaveLength(0);
    streamed.update(cameraAt(8, 8), 0);

    expect(streamed.group.children).toHaveLength(4);
    expect(streamed.getStats()).toMatchObject({
      residentTiles: 4,
      residentMeshes: 4,
      residentTriangles: 512,
      residentVertices: 324,
      totalTiles: 4,
    });
    expect(streamed.sampleHeight(8.25, 8.25)).toBeCloseTo(full.sampleHeight(8.25, 8.25) as number, 6);

    streamed.dispose();
    expect(streamed.group.children).toHaveLength(0);
    expect(streamed.getStats().residentTiles).toBe(0);
  });

  it("limits synchronous chunk construction per update", () => {
    const { header, elevations } = makeGrid(17, 17);
    const streamed = createStreamedTerrainPreview(header, elevations, -8.5, {
      tileCellSize: 8,
      maxResidentTiles: 4,
      maxDistanceM: 1000,
      maxTilesBuiltPerUpdate: 1,
      updateIntervalMs: 0,
    });
    const camera = cameraAt(8, 8);

    streamed.update(camera, 0);
    expect(streamed.getStats().residentTiles).toBe(1);
    streamed.update(camera, 1);
    expect(streamed.getStats().residentTiles).toBe(2);
    streamed.update(camera, 2);
    expect(streamed.getStats().residentTiles).toBe(3);
    streamed.update(camera, 3);
    expect(streamed.getStats().residentTiles).toBe(4);
    streamed.dispose();
  });

  it("never exceeds the resident tile budget", () => {
    const { header, elevations } = makeGrid(33, 33);
    const streamed = createStreamedTerrainPreview(header, elevations, -8.5, {
      tileCellSize: 8,
      maxResidentTiles: 3,
      maxDistanceM: 1000,
      maxTilesBuiltPerUpdate: 8,
      updateIntervalMs: 0,
    });
    streamed.update(cameraAt(16, 16), 0);
    expect(streamed.getStats().residentTiles).toBe(3);
    expect(streamed.group.children).toHaveLength(3);
    expect(streamed.getStats().residentTriangles).toBe(384);
    streamed.dispose();
  });

  it("uses identical positions and normals on shared chunk boundaries", () => {
    const { header, elevations } = makeGrid(17, 9);
    const streamed = createStreamedTerrainPreview(header, elevations, -8.5, {
      tileCellSize: 8,
      maxResidentTiles: 2,
      maxDistanceM: 1000,
      maxTilesBuiltPerUpdate: 2,
      updateIntervalMs: 0,
    });
    streamed.update(cameraAt(8, 4), 0);
    const left = streamed.group.children.find(child => child.name.endsWith("-0-0")) as Mesh | undefined;
    const right = streamed.group.children.find(child => child.name.endsWith("-1-0")) as Mesh | undefined;
    expect(left).toBeDefined();
    expect(right).toBeDefined();

    const findVertex = (object: Mesh | undefined) => {
      const position = object!.geometry.getAttribute("position");
      const normal = object!.geometry.getAttribute("normal");
      for (let index = 0; index < position.count; index += 1) {
        if (Math.abs(position.getX(index) - 8) < 1e-6 && Math.abs(position.getZ(index) + 4) < 1e-6) {
          return {
            position: [position.getX(index), position.getY(index), position.getZ(index)],
            normal: [normal.getX(index), normal.getY(index), normal.getZ(index)],
          };
        }
      }
      return null;
    };
    expect(findVertex(left)).toEqual(findVertex(right));
    streamed.dispose();
  });

  it("keeps NoData cells out of the streamed mesh", () => {
    const values = new Float32Array([1, Number.NaN, 2, 3]);
    const { header, elevations } = makeGrid(2, 2, values);
    const streamed = createStreamedTerrainPreview(header, elevations, -8.5, {
      tileCellSize: 8,
      maxResidentTiles: 1,
      maxDistanceM: 100,
      maxTilesBuiltPerUpdate: 1,
      updateIntervalMs: 0,
    });
    streamed.update(cameraAt(0.5, 0.5), 0);
    expect(streamed.getStats()).toMatchObject({
      residentTiles: 1,
      residentMeshes: 0,
      residentTriangles: 0,
    });
    streamed.dispose();
  });
});
