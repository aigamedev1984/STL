/**
 * Development-only address navigation for validating the STL geographic preview.
 *
 * Address lookup is an explicit, user-submitted Nominatim request (never autocomplete).
 * The endpoint is overridable at runtime through ?geocoder=https://.../search so the
 * provider can be switched without changing the navigation implementation.
 *
 * Nominatim returns WGS84 longitude/latitude. The map uses NAD83(2011) / UTM 15N
 * (EPSG:6344). For camera navigation only, this module projects with the GRS80 UTM
 * equations and treats WGS84 and NAD83(2011) as coincident. This is a navigation
 * approximation, not a source-data transformation and must never be used to compile
 * or modify authoritative world geometry.
 */

export const DEFAULT_GEOCODER_ENDPOINT = "https://nominatim.openstreetmap.org/search";

const SEMI_MAJOR_AXIS_M = 6_378_137;
const INVERSE_FLATTENING = 298.257222101;
const SCALE_FACTOR = 0.9996;
const CENTRAL_MERIDIAN_RAD = (-93 * Math.PI) / 180;
const FALSE_EASTING_M = 500_000;
const MAX_REQUESTS_PER_SECOND = 1;
const MIN_REQUEST_INTERVAL_MS = 1000;
const ST_LOUIS_VIEWBOX = {
  west: -90.36,
  south: 38.50,
  east: -90.13,
  north: 38.80,
};

export interface LocalMapCoordinate {
  east: number;
  north: number;
}

export interface GeocodedAddress {
  displayName: string;
  latitude: number;
  longitude: number;
  category: string;
  type: string;
}

interface NominatimResult {
  lat?: string;
  lon?: string;
  display_name?: string;
  category?: string;
  type?: string;
}

const responseCache = new Map<string, GeocodedAddress>();
let lastRequestStartedAt = -Infinity;

function finite(value: number, label: string): number {
  if (!Number.isFinite(value)) throw new RangeError(label + " must be finite.");
  return value;
}

/** Project WGS84 longitude/latitude into the STL preview's UTM Zone 15N frame. */
export function projectWgs84ToUtm15N(longitude: number, latitude: number): LocalMapCoordinate {
  finite(longitude, "Longitude");
  finite(latitude, "Latitude");
  if (longitude < -180 || longitude > 180 || latitude < -80 || latitude > 84) {
    throw new RangeError("Longitude/latitude are outside the supported UTM domain.");
  }

  const flattening = 1 / INVERSE_FLATTENING;
  const eccentricitySquared = flattening * (2 - flattening);
  const secondEccentricitySquared = eccentricitySquared / (1 - eccentricitySquared);
  const latitudeRad = (latitude * Math.PI) / 180;
  const longitudeRad = (longitude * Math.PI) / 180;
  const sinLatitude = Math.sin(latitudeRad);
  const cosLatitude = Math.cos(latitudeRad);
  const tanLatitude = Math.tan(latitudeRad);
  const primeVerticalRadius = SEMI_MAJOR_AXIS_M
    / Math.sqrt(1 - eccentricitySquared * sinLatitude * sinLatitude);
  const tangentSquared = tanLatitude * tanLatitude;
  const c = secondEccentricitySquared * cosLatitude * cosLatitude;
  const a = cosLatitude * (longitudeRad - CENTRAL_MERIDIAN_RAD);
  const a2 = a * a;
  const a3 = a2 * a;
  const a4 = a2 * a2;
  const a5 = a4 * a;
  const a6 = a3 * a3;

  const meridionalArc = SEMI_MAJOR_AXIS_M * (
    (1 - eccentricitySquared / 4 - 3 * eccentricitySquared ** 2 / 64
      - 5 * eccentricitySquared ** 3 / 256) * latitudeRad
    - (3 * eccentricitySquared / 8 + 3 * eccentricitySquared ** 2 / 32
      + 45 * eccentricitySquared ** 3 / 1024) * Math.sin(2 * latitudeRad)
    + (15 * eccentricitySquared ** 2 / 256
      + 45 * eccentricitySquared ** 3 / 1024) * Math.sin(4 * latitudeRad)
    - (35 * eccentricitySquared ** 3 / 3072) * Math.sin(6 * latitudeRad)
  );

  const east = FALSE_EASTING_M + SCALE_FACTOR * primeVerticalRadius * (
    a + (1 - tangentSquared + c) * a3 / 6
    + (5 - 18 * tangentSquared + tangentSquared ** 2 + 72 * c
      - 58 * secondEccentricitySquared) * a5 / 120
  );
  const north = SCALE_FACTOR * (
    meridionalArc + primeVerticalRadius * tanLatitude * (
      a2 / 2 + (5 - tangentSquared + 9 * c + 4 * c * c) * a4 / 24
      + (61 - 58 * tangentSquared + tangentSquared ** 2 + 600 * c
        - 330 * secondEccentricitySquared) * a6 / 720
    )
  );

  return { east: finite(east, "Projected easting"), north: finite(north, "Projected northing") };
}

export function projectWgs84ToLocalFrame(
  longitude: number,
  latitude: number,
  anchorEasting: number,
  anchorNorthing: number,
): LocalMapCoordinate {
  finite(anchorEasting, "Anchor easting");
  finite(anchorNorthing, "Anchor northing");
  const projected = projectWgs84ToUtm15N(longitude, latitude);
  return {
    east: projected.east - anchorEasting,
    north: projected.north - anchorNorthing,
  };
}

function normalizeEndpoint(endpoint: string): URL {
  let url: URL;
  try {
    url = new URL(endpoint);
  } catch {
    throw new Error("The configured address lookup endpoint is not a valid URL.");
  }
  if (url.protocol !== "https:") {
    throw new Error("Address lookup endpoints must use HTTPS.");
  }
  return url;
}

/**
 * Resolve one explicitly submitted Saint Louis address.
 * This intentionally has no autocomplete and requests only one best candidate.
 */
export async function geocodeStLouisAddress(
  query: string,
  endpoint = DEFAULT_GEOCODER_ENDPOINT,
  fetcher: typeof fetch = fetch,
): Promise<GeocodedAddress> {
  const normalized = query.trim().replace(/\s+/g, " ");
  if (normalized.length < 5 || normalized.length > 180) {
    throw new Error("Enter a complete Saint Louis street address (5–180 characters).");
  }

  const url = normalizeEndpoint(endpoint);
  const cacheKey = url.toString() + "|" + normalized.toLowerCase();
  const cached = responseCache.get(cacheKey);
  if (cached) return cached;

  const searchText = /st\.?\s*louis/i.test(normalized)
    ? normalized
    : normalized + ", St. Louis, Missouri, USA";
  url.searchParams.set("q", searchText);
  url.searchParams.set("format", "jsonv2");
  url.searchParams.set("limit", "1");
  url.searchParams.set("addressdetails", "1");
  url.searchParams.set("countrycodes", "us");
  url.searchParams.set("viewbox", [
    ST_LOUIS_VIEWBOX.west,
    ST_LOUIS_VIEWBOX.north,
    ST_LOUIS_VIEWBOX.east,
    ST_LOUIS_VIEWBOX.south,
  ].join(","));
  url.searchParams.set("bounded", "1");
  url.searchParams.set("accept-language", "en");

  const waitMs = Math.max(0, MIN_REQUEST_INTERVAL_MS - (Date.now() - lastRequestStartedAt));
  if (waitMs > 0) await new Promise<void>(resolve => setTimeout(resolve, waitMs));
  lastRequestStartedAt = Date.now();

  let response: Response;
  try {
    response = await fetcher(url, { headers: { Accept: "application/json" } });
  } catch (error) {
    throw new Error("Address lookup could not reach its geocoding service: " + String(error));
  }
  if (!response.ok) {
    throw new Error("Address lookup service returned HTTP " + response.status + ".");
  }

  const results = await response.json() as unknown;
  if (!Array.isArray(results) || results.length === 0) {
    throw new Error("No Saint Louis address was found. Include the street number, street name, and St. Louis, MO.");
  }

  const candidate = results[0] as NominatimResult;
  const latitude = Number(candidate.lat);
  const longitude = Number(candidate.lon);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)
      || longitude < ST_LOUIS_VIEWBOX.west || longitude > ST_LOUIS_VIEWBOX.east
      || latitude < ST_LOUIS_VIEWBOX.south || latitude > ST_LOUIS_VIEWBOX.north
      || typeof candidate.display_name !== "string" || !candidate.display_name.trim()) {
    throw new Error("The geocoder returned an invalid or out-of-area Saint Louis result.");
  }

  const result: GeocodedAddress = {
    displayName: candidate.display_name,
    latitude,
    longitude,
    category: typeof candidate.category === "string" ? candidate.category : "unknown",
    type: typeof candidate.type === "string" ? candidate.type : "unknown",
  };
  responseCache.set(cacheKey, result);
  return result;
}
