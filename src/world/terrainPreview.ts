import {
  BufferGeometry, type Camera, Float32BufferAttribute, Group, Mesh, MeshStandardMaterial, Uint32BufferAttribute,
} from "three";

export interface PreviewTerrainHeader {
  type: "STLPreviewTerrainGrid" | "STLCitywideTerrainGrid";
  schema_version: string;
  width: number;
  height: number;
  origin_east: number;
  origin_north: number;
  spacing_east: number;
  spacing_north: number;
  data_bytes: number;
  data_sha256: string;
  anchor_elevation_metres: number;
  no_data_count: number;
  elevation_min_relative_metres: number;
  elevation_max_relative_metres: number;
}
export type TerrainHeightSampler = (east: number, north: number) => number | null;
export interface TerrainPreviewResult {
  group: Group;
  sampleHeight: TerrainHeightSampler;
  width: number;
  height: number;
  minElevation: number;
  maxElevation: number;
  noDataCount: number;
}
export interface TerrainStreamOptions {
  tileCellSize?: number;
  maxResidentTiles?: number;
  maxDistanceM?: number;
  maxTilesBuiltPerUpdate?: number;
  updateIntervalMs?: number;
}
export interface TerrainStreamStats {
  residentTiles: number;
  residentMeshes: number;
  residentTriangles: number;
  residentVertices: number;
  totalTiles: number;
}
export interface StreamedTerrainPreviewResult extends TerrainPreviewResult {
  update(camera: Camera, now: number): void;
  getStats(): TerrainStreamStats;
  dispose(): void;
}

interface PreparedTerrainGrid {
  width: number;
  height: number;
  originEast: number;
  originNorth: number;
  spacingEast: number;
  spacingNorth: number;
  baseY: number;
  elevations: Float32Array;
  sampleHeight: TerrainHeightSampler;
  noDataCount: number;
  minElevation: number;
  maxElevation: number;
}

interface ResidentTerrainTile {
  mesh: Mesh | null;
  triangles: number;
  vertices: number;
}

interface TerrainTileCandidate {
  key: string;
  tileCol: number;
  tileRow: number;
  distanceSq: number;
}

function finite(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) throw new Error("Terrain preview " + label + " must be finite.");
  return value;
}

function prepareTerrainGrid(
  header: PreviewTerrainHeader,
  elevations: Float32Array,
  baseY: number,
): PreparedTerrainGrid {
  if (header.type !== "STLPreviewTerrainGrid" && header.type !== "STLCitywideTerrainGrid") {
    throw new Error("Unsupported terrain preview grid.");
  }
  const width = header.width, height = header.height;
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 2 || height < 2
      || width > 2048 || height > 2048 || elevations.length !== width * height) {
    throw new Error("Terrain preview dimensions or elevation count are invalid.");
  }
  finite(header.anchor_elevation_metres, "anchor elevation");
  const originEast = finite(header.origin_east, "origin east");
  const originNorth = finite(header.origin_north, "origin north");
  const spacingEast = finite(header.spacing_east, "east spacing");
  const spacingNorth = finite(header.spacing_north, "north spacing");
  if (spacingEast <= 0 || spacingNorth <= 0 || !Number.isFinite(baseY)) {
    throw new Error("Terrain preview spacing and base elevation must be valid.");
  }
  let noDataCount = 0;
  for (const value of elevations) {
    if (Number.isNaN(value)) noDataCount += 1;
    else finite(value, "sample");
  }
  if (header.no_data_count !== noDataCount) throw new Error("Terrain preview NoData count does not match its header.");
  if (header.data_bytes !== elevations.length * Float32Array.BYTES_PER_ELEMENT) {
    throw new Error("Terrain preview binary byte count does not match its header.");
  }

  const sampleHeight: TerrainHeightSampler = (east, north) => {
    const col = (finite(east, "sample easting") - originEast) / spacingEast;
    const row = (originNorth - finite(north, "sample northing")) / spacingNorth;
    if (col < -0.51 || row < -0.51 || col > width - 0.49 || row > height - 0.49) {
      throw new Error("Terrain sample lies outside the preview grid.");
    }
    const x = Math.max(0, Math.min(width - 1, col));
    const y = Math.max(0, Math.min(height - 1, row));
    const x0 = Math.floor(x), y0 = Math.floor(y);
    const x1 = Math.min(width - 1, x0 + 1), y1 = Math.min(height - 1, y0 + 1);
    const fx = x - x0, fy = y - y0;
    const a = elevations[y0 * width + x0], b = elevations[y0 * width + x1];
    const c = elevations[y1 * width + x0], d = elevations[y1 * width + x1];
    // Match the exact diagonal used by both full and streamed terrain meshes.
    if (![a, b, c, d].every(Number.isFinite)) return null;
    if (fx + fy <= 1) return a * (1 - fx - fy) + b * fx + c * fy;
    return b * (1 - fy) + c * (1 - fx) + d * (fx + fy - 1);
  };

  return {
    width, height, originEast, originNorth, spacingEast, spacingNorth, baseY,
    elevations, sampleHeight, noDataCount,
    minElevation: finite(header.elevation_min_relative_metres, "minimum elevation"),
    maxElevation: finite(header.elevation_max_relative_metres, "maximum elevation"),
  };
}

function createFullTerrainMesh(grid: PreparedTerrainGrid): { group: Group; mesh: Mesh } {
  const { width, height, originEast, originNorth, spacingEast, spacingNorth, baseY, elevations } = grid;
  const positions = new Float32Array(width * height * 3);
  for (let row = 0; row < height; row += 1) {
    const north = originNorth - row * spacingNorth;
    for (let col = 0; col < width; col += 1) {
      const index = row * width + col;
      positions[index * 3] = originEast + col * spacingEast;
      positions[index * 3 + 1] = baseY + (Number.isFinite(elevations[index]) ? elevations[index] : 0);
      positions[index * 3 + 2] = -north;
    }
  }
  const indices = new Uint32Array((width - 1) * (height - 1) * 6);
  let indexCount = 0;
  for (let row = 0; row < height - 1; row += 1) {
    for (let col = 0; col < width - 1; col += 1) {
      const topLeft = row * width + col;
      const topRight = topLeft + 1;
      const bottomLeft = topLeft + width;
      const bottomRight = bottomLeft + 1;
      if (![elevations[topLeft], elevations[bottomLeft], elevations[topRight], elevations[bottomRight]].every(Number.isFinite)) continue;
      indices[indexCount++] = topLeft;
      indices[indexCount++] = bottomLeft;
      indices[indexCount++] = topRight;
      indices[indexCount++] = topRight;
      indices[indexCount++] = bottomLeft;
      indices[indexCount++] = bottomRight;
    }
  }
  if (indexCount === 0) throw new Error("Terrain preview contains no complete valid mesh cells.");
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
  geometry.setIndex(new Uint32BufferAttribute(indices.subarray(0, indexCount), 1));
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  const material = new MeshStandardMaterial({ color: 0x64725d, roughness: 0.98, metalness: 0 });
  const mesh = new Mesh(geometry, material);
  mesh.name = "usgs-bare-earth-terrain-preview";
  mesh.frustumCulled = true;
  const group = new Group();
  group.name = "usgs-terrain-preview";
  group.add(mesh);
  return { group, mesh };
}

function createTerrainChunkMesh(
  grid: PreparedTerrainGrid,
  tileCol: number,
  tileRow: number,
  tileCellSize: number,
  material: MeshStandardMaterial,
): ResidentTerrainTile {
  const {
    width, height, originEast, originNorth, spacingEast, spacingNorth, baseY, elevations,
  } = grid;
  const startCol = tileCol * tileCellSize;
  const startRow = tileRow * tileCellSize;
  const endCol = Math.min(width - 1, startCol + tileCellSize);
  const endRow = Math.min(height - 1, startRow + tileCellSize);
  const chunkWidth = endCol - startCol + 1;
  const chunkHeight = endRow - startRow + 1;
  const vertexCount = chunkWidth * chunkHeight;
  const positions = new Float32Array(vertexCount * 3);
  const normals = new Float32Array(vertexCount * 3);

  const elevationAt = (row: number, col: number): number | null => {
    if (row < 0 || row >= height || col < 0 || col >= width) return null;
    const value = elevations[row * width + col];
    return Number.isFinite(value) ? value : null;
  };
  const derivative = (before: number | null, center: number | null, after: number | null, spacing: number): number => {
    if (center === null) return 0;
    if (before !== null && after !== null) return (after - before) / (2 * spacing);
    if (after !== null) return (after - center) / spacing;
    if (before !== null) return (center - before) / spacing;
    return 0;
  };

  for (let localRow = 0; localRow < chunkHeight; localRow += 1) {
    const row = startRow + localRow;
    const north = originNorth - row * spacingNorth;
    for (let localCol = 0; localCol < chunkWidth; localCol += 1) {
      const col = startCol + localCol;
      const vertex = localRow * chunkWidth + localCol;
      const base = vertex * 3;
      const value = elevationAt(row, col);
      positions[base] = originEast + col * spacingEast;
      positions[base + 1] = baseY + (value ?? 0);
      positions[base + 2] = -north;

      const dHeightEast = derivative(
        elevationAt(row, col - 1), value, elevationAt(row, col + 1), spacingEast,
      );
      const dHeightNorth = derivative(
        elevationAt(row + 1, col), value, elevationAt(row - 1, col), spacingNorth,
      );
      const nx = -dHeightEast, ny = 1, nz = dHeightNorth;
      const normalLength = Math.hypot(nx, ny, nz);
      normals[base] = nx / normalLength;
      normals[base + 1] = ny / normalLength;
      normals[base + 2] = nz / normalLength;
    }
  }

  const indices = new Uint32Array((chunkWidth - 1) * (chunkHeight - 1) * 6);
  let indexCount = 0;
  for (let localRow = 0; localRow < chunkHeight - 1; localRow += 1) {
    const row = startRow + localRow;
    for (let localCol = 0; localCol < chunkWidth - 1; localCol += 1) {
      const col = startCol + localCol;
      const topLeftGlobal = row * width + col;
      const topRightGlobal = topLeftGlobal + 1;
      const bottomLeftGlobal = topLeftGlobal + width;
      const bottomRightGlobal = bottomLeftGlobal + 1;
      if (
        !Number.isFinite(elevations[topLeftGlobal])
        || !Number.isFinite(elevations[bottomLeftGlobal])
        || !Number.isFinite(elevations[topRightGlobal])
        || !Number.isFinite(elevations[bottomRightGlobal])
      ) continue;
      const topLeft = localRow * chunkWidth + localCol;
      const topRight = topLeft + 1;
      const bottomLeft = topLeft + chunkWidth;
      const bottomRight = bottomLeft + 1;
      indices[indexCount++] = topLeft;
      indices[indexCount++] = bottomLeft;
      indices[indexCount++] = topRight;
      indices[indexCount++] = topRight;
      indices[indexCount++] = bottomLeft;
      indices[indexCount++] = bottomRight;
    }
  }

  if (indexCount === 0) return { mesh: null, triangles: 0, vertices: vertexCount };
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
  geometry.setAttribute("normal", new Float32BufferAttribute(normals, 3));
  geometry.setIndex(new Uint32BufferAttribute(indices.subarray(0, indexCount), 1));
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  const mesh = new Mesh(geometry, material);
  mesh.name = "citywide-terrain-chunk-" + tileCol + "-" + tileRow;
  mesh.frustumCulled = true;
  mesh.userData.terrainTile = { tileCol, tileRow, startCol, startRow, endCol, endRow };
  return { mesh, triangles: indexCount / 3, vertices: vertexCount };
}

export function createTerrainPreview(
  header: PreviewTerrainHeader,
  elevations: Float32Array,
  baseY = -8.5,
): TerrainPreviewResult {
  const grid = prepareTerrainGrid(header, elevations, baseY);
  const terrain = createFullTerrainMesh(grid);
  return {
    group: terrain.group,
    sampleHeight: grid.sampleHeight,
    width: grid.width,
    height: grid.height,
    minElevation: grid.minElevation,
    maxElevation: grid.maxElevation,
    noDataCount: grid.noDataCount,
  };
}

export function createStreamedTerrainPreview(
  header: PreviewTerrainHeader,
  elevations: Float32Array,
  baseY = -8.5,
  options: TerrainStreamOptions = {},
): StreamedTerrainPreviewResult {
  const grid = prepareTerrainGrid(header, elevations, baseY);
  const tileCellSize = options.tileCellSize ?? 64;
  const maxResidentTiles = options.maxResidentTiles ?? 64;
  const maxDistanceM = options.maxDistanceM ?? 8000;
  const maxTilesBuiltPerUpdate = options.maxTilesBuiltPerUpdate ?? 4;
  const updateIntervalMs = options.updateIntervalMs ?? 100;
  if (!Number.isInteger(tileCellSize) || tileCellSize < 8 || tileCellSize > 256
      || !Number.isInteger(maxResidentTiles) || maxResidentTiles < 1 || maxResidentTiles > 512
      || !Number.isFinite(maxDistanceM) || maxDistanceM <= 0 || maxDistanceM > 50000
      || !Number.isInteger(maxTilesBuiltPerUpdate) || maxTilesBuiltPerUpdate < 1 || maxTilesBuiltPerUpdate > 64
      || !Number.isFinite(updateIntervalMs) || updateIntervalMs < 0 || updateIntervalMs > 5000) {
    throw new Error("Terrain streaming options are invalid.");
  }

  const tileColumns = Math.ceil((grid.width - 1) / tileCellSize);
  const tileRows = Math.ceil((grid.height - 1) / tileCellSize);
  const material = new MeshStandardMaterial({ color: 0x64725d, roughness: 0.98, metalness: 0 });
  const group = new Group();
  group.name = "citywide-terrain-streamed-preview";
  const resident = new Map<string, ResidentTerrainTile>();
  let lastUpdate = Number.NEGATIVE_INFINITY;

  const update = (camera: Camera, now: number): void => {
    if (!Number.isFinite(now)) return;
    if (now - lastUpdate < updateIntervalMs) return;
    lastUpdate = now;
    const cameraEast = camera.position.x;
    const cameraNorthWorld = camera.position.z;
    const candidates: TerrainTileCandidate[] = [];
    for (let tileRow = 0; tileRow < tileRows; tileRow += 1) {
      const startRow = tileRow * tileCellSize;
      const endRow = Math.min(grid.height - 1, startRow + tileCellSize);
      const northMax = grid.originNorth - startRow * grid.spacingNorth;
      const northMin = grid.originNorth - endRow * grid.spacingNorth;
      const worldMinZ = -northMax;
      const worldMaxZ = -northMin;
      const dz = Math.max(worldMinZ - cameraNorthWorld, 0, cameraNorthWorld - worldMaxZ);
      for (let tileCol = 0; tileCol < tileColumns; tileCol += 1) {
        const startCol = tileCol * tileCellSize;
        const endCol = Math.min(grid.width - 1, startCol + tileCellSize);
        const eastMin = grid.originEast + startCol * grid.spacingEast;
        const eastMax = grid.originEast + endCol * grid.spacingEast;
        const dx = Math.max(eastMin - cameraEast, 0, cameraEast - eastMax);
        const distanceSq = dx * dx + dz * dz;
        if (distanceSq > maxDistanceM * maxDistanceM) continue;
        candidates.push({
          key: tileCol + ":" + tileRow,
          tileCol,
          tileRow,
          distanceSq,
        });
      }
    }
    candidates.sort((a, b) => a.distanceSq - b.distanceSq || a.tileRow - b.tileRow || a.tileCol - b.tileCol);
    const selected = candidates.slice(0, maxResidentTiles);
    const desired = new Set(selected.map(candidate => candidate.key));

    for (const [key, tile] of resident) {
      if (desired.has(key)) continue;
      if (tile.mesh) {
        group.remove(tile.mesh);
        tile.mesh.geometry.dispose();
      }
      resident.delete(key);
    }

    let built = 0;
    for (const candidate of selected) {
      if (resident.has(candidate.key)) continue;
      const tile = createTerrainChunkMesh(
        grid, candidate.tileCol, candidate.tileRow, tileCellSize, material,
      );
      resident.set(candidate.key, tile);
      if (tile.mesh) group.add(tile.mesh);
      built += 1;
      if (built >= maxTilesBuiltPerUpdate) break;
    }
  };

  const getStats = (): TerrainStreamStats => {
    let residentTriangles = 0;
    let residentVertices = 0;
    let residentMeshes = 0;
    for (const tile of resident.values()) {
      residentTriangles += tile.triangles;
      residentVertices += tile.vertices;
      if (tile.mesh) residentMeshes += 1;
    }
    return {
      residentTiles: resident.size,
      residentMeshes,
      residentTriangles,
      residentVertices,
      totalTiles: tileColumns * tileRows,
    };
  };

  const dispose = (): void => {
    for (const tile of resident.values()) {
      if (tile.mesh) {
        group.remove(tile.mesh);
        tile.mesh.geometry.dispose();
      }
    }
    resident.clear();
    group.clear();
    material.dispose();
  };

  return {
    group,
    sampleHeight: grid.sampleHeight,
    width: grid.width,
    height: grid.height,
    minElevation: grid.minElevation,
    maxElevation: grid.maxElevation,
    noDataCount: grid.noDataCount,
    update,
    getStats,
    dispose,
  };
}
