import type { TerrainHeightSampler } from "./terrainPreview";

function finite(value: number, label: string): number {
  if (!Number.isFinite(value)) throw new Error(label + " must be finite.");
  return value;
}

/**
 * Compose terrain samplers that store elevations relative to different
 * vertical anchors. The returned sampler always uses the citywide anchor
 * frame, so roads and buildings can share one stable baseY.
 */
export function createCompositeTerrainSampler(
  downtown: TerrainHeightSampler,
  citywide: TerrainHeightSampler | null,
  downtownAnchorElevation: number,
  citywideAnchorElevation: number | null,
): TerrainHeightSampler {
  finite(downtownAnchorElevation, "Downtown terrain anchor elevation");
  if (citywide && citywideAnchorElevation === null) {
    throw new Error("Citywide terrain requires its vertical anchor elevation.");
  }
  const downtownToCitywideOffset = citywide
    ? downtownAnchorElevation - finite(citywideAnchorElevation as number, "Citywide terrain anchor elevation")
    : 0;
  const outside = (error: unknown): boolean =>
    error instanceof Error && error.message.includes("outside the preview grid");

  return (east, north) => {
    try {
      const highResolution = downtown(east, north);
      if (highResolution !== null) return highResolution + downtownToCitywideOffset;
    } catch (error) {
      if (!outside(error)) throw error;
    }
    if (!citywide) return null;
    try {
      return citywide(east, north);
    } catch (error) {
      if (outside(error)) return null;
      throw error;
    }
  };
}

/**
 * Position a high-resolution overlay in the citywide vertical frame. The
 * clearance is applied after anchor normalization, avoiding an unintended
 * step caused by independently normalized DEMs.
 */
export function getTerrainOverlayBaseY(
  baseY: number,
  downtownAnchorElevation: number,
  citywideAnchorElevation: number,
  clearanceMetres = 0.05,
): number {
  finite(baseY, "Terrain baseY");
  finite(downtownAnchorElevation, "Downtown terrain anchor elevation");
  finite(citywideAnchorElevation, "Citywide terrain anchor elevation");
  finite(clearanceMetres, "Terrain overlay clearance");
  if (clearanceMetres < 0 || clearanceMetres > 1) {
    throw new Error("Terrain overlay clearance must be between 0 and 1 metre.");
  }
  return baseY + downtownAnchorElevation - citywideAnchorElevation + clearanceMetres;
}
