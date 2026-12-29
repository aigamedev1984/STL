import {
  BufferGeometry, Float32BufferAttribute, Group, Mesh, MeshStandardMaterial, Uint32BufferAttribute,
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

function finite(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) throw new Error(`Terrain preview ${label} must be finite.`);
  return value;
}

export function createTerrainPreview(
  header: PreviewTerrainHeader,
  elevations: Float32Array,
  baseY = -8.5,
): TerrainPreviewResult {
  if (header.type !== "STLPreviewTerrainGrid" && header.type !== "STLCitywideTerrainGrid") throw new Error("Unsupported terrain preview grid.");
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
    // Match the exact diagonal used by the rendered terrain mesh (top-right
    // to bottom-left). Bilinear interpolation would describe a different
    // surface and can place road ribbons below the actual terrain triangles.
    if (![a,b,c,d].every(Number.isFinite)) return null;
    if (fx + fy <= 1) {
      return a * (1 - fx - fy) + b * fx + c * fy;
    }
    return b * (1 - fy) + c * (1 - fx) + d * (fx + fy - 1);
  };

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
  // Preallocate the maximum index count in a typed array. A citywide 1024×768
  // grid has millions of indices; a JS number[] would add substantial transient
  // heap pressure before being copied into the GPU-ready Uint32Array.
  const indices = new Uint32Array((width - 1) * (height - 1) * 6);
  let indexCount = 0;
  for (let row = 0; row < height - 1; row += 1) {
    for (let col = 0; col < width - 1; col += 1) {
      const topLeft = row * width + col;
      const topRight = topLeft + 1;
      const bottomLeft = topLeft + width;
      const bottomRight = bottomLeft + 1;
      if (![elevations[topLeft],elevations[bottomLeft],elevations[topRight],elevations[bottomRight]].every(Number.isFinite)) continue;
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
  mesh.name = "usgs-2017-bare-earth-terrain-preview";
  const group = new Group();
  group.name = "usgs-downtown-terrain-preview";
  group.add(mesh);

  return {
    group, sampleHeight, width, height,
    minElevation: finite(header.elevation_min_relative_metres, "minimum elevation"),
    maxElevation: finite(header.elevation_max_relative_metres, "maximum elevation"),
    noDataCount,
  };
}
