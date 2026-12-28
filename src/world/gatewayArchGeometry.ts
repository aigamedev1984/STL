import {
  BufferGeometry,
  Float32BufferAttribute,
  Uint32BufferAttribute,
} from "three";

const FEET_TO_METRES = 0.3048;
const HALF_SPAN_FT = 299.226;
const CENTROID_RISE_FT = 625.0925;
const CATENARY_A_FT = 68.7672;
const CATENARY_B_PER_FT = 0.0100333;
const APEX_AREA_FT2 = 125.1406;
const BASE_AREA_FT2 = 1262.6651;
const SQRT3 = Math.sqrt(3);

export interface ArchGeometryOptions {
  segments?: number;
}

export interface ArchDesignMetrics {
  halfSpanMetres: number;
  centerlineRiseMetres: number;
  segmentCount: number;
  sectionShape: "equilateral-triangle";
  modelStatus: "design-reference-not-as-built-survey";
}

function sectionSideFeet(dropFromApexFeet: number): number {
  const t = Math.min(1, Math.max(0, dropFromApexFeet / CENTROID_RISE_FT));
  const area = APEX_AREA_FT2 + (BASE_AREA_FT2 - APEX_AREA_FT2) * t;
  return Math.sqrt((4 * area) / SQRT3);
}

function centerline(xFeet: number): { heightFeet: number; slope: number } {
  const argument = CATENARY_B_PER_FT * xFeet;
  return {
    heightFeet: CENTROID_RISE_FT - CATENARY_A_FT * (Math.cosh(argument) - 1),
    slope: -CATENARY_A_FT * CATENARY_B_PER_FT * Math.sinh(argument),
  };
}

/**
 * Creates a closed, metre-scale sweep based on published Gateway Arch design
 * parameters. This is intentionally a renderer-neutral geometry contract at
 * the function boundary; the returned Three.js geometry belongs to the view.
 * It is not an as-built survey reconstruction.
 */
export function createGatewayArchGeometry(
  options: ArchGeometryOptions = {},
): BufferGeometry {
  const segments = options.segments ?? 142;
  if (!Number.isInteger(segments) || segments < 2 || segments > 4096) {
    throw new RangeError("segments must be an integer between 2 and 4096");
  }

  const positions: number[] = [];
  const indices: number[] = [];

  for (let i = 0; i <= segments; i += 1) {
    const xFeet = -HALF_SPAN_FT + (2 * HALF_SPAN_FT * i) / segments;
    const { heightFeet, slope } = centerline(xFeet);
    const sideFeet = sectionSideFeet(CENTROID_RISE_FT - heightFeet);
    const radius = (sideFeet / SQRT3) * FEET_TO_METRES;
    const normalLength = Math.hypot(slope, -1);
    const nx = slope / normalLength;
    const ny = -1 / normalLength;
    const centerX = xFeet * FEET_TO_METRES;
    const centerY = heightFeet * FEET_TO_METRES;

    const ring: ReadonlyArray<readonly [number, number, number]> = [
      [centerX + nx * radius, centerY + ny * radius, 0],
      [
        centerX - nx * radius * 0.5,
        centerY - ny * radius * 0.5,
        radius * SQRT3 * 0.5,
      ],
      [
        centerX - nx * radius * 0.5,
        centerY - ny * radius * 0.5,
        -radius * SQRT3 * 0.5,
      ],
    ];
    for (const vertex of ring) positions.push(...vertex);
  }

  for (let i = 0; i < segments; i += 1) {
    const a = 3 * i;
    const b = 3 * (i + 1);
    for (let j = 0; j < 3; j += 1) {
      const next = (j + 1) % 3;
      indices.push(a + j, a + next, b + next, a + j, b + next, b + j);
    }
  }

  indices.push(2, 1, 0);
  const end = 3 * segments;
  indices.push(end, end + 1, end + 2);

  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
  geometry.setIndex(new Uint32BufferAttribute(indices, 1));
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  return geometry;
}

export function gatewayArchDesignMetrics(segments = 142): ArchDesignMetrics {
  if (!Number.isInteger(segments) || segments < 2 || segments > 4096) {
    throw new RangeError("segments must be an integer between 2 and 4096");
  }
  return {
    halfSpanMetres: HALF_SPAN_FT * FEET_TO_METRES,
    centerlineRiseMetres: CENTROID_RISE_FT * FEET_TO_METRES,
    segmentCount: segments,
    sectionShape: "equilateral-triangle",
    modelStatus: "design-reference-not-as-built-survey",
  };
}
