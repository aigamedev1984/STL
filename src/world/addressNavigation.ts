/**
 * Provider-independent Saint Louis address navigation.
 *
 * The static index contains only SHA-256 keys derived from public OSM address tags,
 * source feature IDs, and coordinates. Raw address strings are not published. The
 * browser normalizes and hashes the submitted query locally, then searches same-origin
 * static assets. No geocoder or external network provider is contacted.
 *
 * WGS84 coordinates are projected only for camera navigation. This GRS80 UTM
 * approximation must never be used to compile or modify authoritative world geometry.
 */

const SEMI_MAJOR_AXIS_M = 6_378_137;
const INVERSE_FLATTENING = 298.257222101;
const SCALE_FACTOR = 0.9996;
const CENTRAL_MERIDIAN_RAD = (-93 * Math.PI) / 180;
const FALSE_EASTING_M = 500_000;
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
  source: string;
  sourceFeatureId: string;
  unitMatched: boolean;
}

export interface AddressSearchIndexRecord {
  base_key_sha256: string;
  unit_key_sha256: string | null;
  source_feature_id: string;
  geometry_role: "area" | "point";
  boundary_relation: "inside" | "crosses";
  longitude: number;
  latitude: number;
}

interface AddressSearchIndexManifest {
  type: string;
  schema_version: string;
  source: { license: string; [key: string]: unknown };
  assets: { index: { file: string; bytes: number; sha256: string } };
  coordinate_reference: { coordinates: string; axis_order: string[] };
  summary: { record_count: number };
  privacy_policy: { raw_addresses_included: boolean };
}

interface AddressSearchIndexPayload {
  type: string;
  schema_version: string;
  source: { license: string; [key: string]: unknown };
  coordinate_reference: { coordinates: string; axis_order: string[] };
  summary: { record_count: number };
  records: AddressSearchIndexRecord[];
}

const addressIndexCache = new WeakMap<typeof fetch, Promise<Map<string, AddressSearchIndexRecord[]>>>();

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

const STREET_SUFFIXES: Record<string, string> = {
  AVENUE: "AVE", AVE: "AVE",
  BOULEVARD: "BLVD", BLVD: "BLVD",
  CIRCLE: "CIR", CIR: "CIR",
  COURT: "CT", CT: "CT",
  DRIVE: "DR", DR: "DR",
  HIGHWAY: "HWY", HWY: "HWY",
  LANE: "LN", LN: "LN",
  PARKWAY: "PKWY", PKWY: "PKWY",
  PLACE: "PL", PL: "PL",
  ROAD: "RD", RD: "RD",
  STREET: "ST", ST: "ST",
  TERRACE: "TER", TER: "TER",
  TRAIL: "TRL", TRL: "TRL",
  WAY: "WAY",
  SQUARE: "SQ", SQ: "SQ",
  CRESCENT: "CRES", CRES: "CRES",
  PIKE: "PIKE",
  ALLEY: "ALY", ALY: "ALY",
  EXPRESSWAY: "EXPY", EXPY: "EXPY",
  FREEWAY: "FWY", FWY: "FWY",
  TURNPIKE: "TPKE", TPKE: "TPKE",
};

const DIRECTIONS: Record<string, string> = {
  NORTH: "N", N: "N",
  SOUTH: "S", S: "S",
  EAST: "E", E: "E",
  WEST: "W", W: "W",
  NORTHEAST: "NE", NE: "NE",
  NORTHWEST: "NW", NW: "NW",
  SOUTHEAST: "SE", SE: "SE",
  SOUTHWEST: "SW", SW: "SW",
};

function normalizeHouseNumber(value: string): string {
  return value.toUpperCase().replace(/[^A-Z0-9-]/g, "");
}

function normalizeStreet(value: string): string {
  return value.toUpperCase()
    .replace(/[^A-Z0-9]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map(token => DIRECTIONS[token] ?? STREET_SUFFIXES[token] ?? token)
    .join(" ");
}

function normalizeUnit(value: string): string {
  return value.toUpperCase()
    .replace(/\b(?:APT|APARTMENT|UNIT|SUITE|STE|FL|FLOOR|ROOM|RM)\b/g, " ")
    .match(/[A-Z0-9]+/g)?.join("") ?? "";
}

export interface ParsedAddressQuery {
  houseNumber: string;
  street: string;
  unit: string | null;
  baseKey: string;
  unitKey: string | null;
}

function removeTrailingLocality(tokens: string[]): string[] {
  const result = [...tokens];
  while (result.length && ["USA", "US"].includes(result[result.length - 1])) result.pop();
  if (result.length >= 2 && result[result.length - 2] === "UNITED" && result[result.length - 1] === "STATES") {
    result.splice(-2, 2);
  }
  if (result.length && /^\d{5}(?:-\d{4})?$/.test(result[result.length - 1])) result.pop();
  if (result.length && ["MO", "MISSOURI"].includes(result[result.length - 1])) result.pop();
  if (result.length >= 4
      && result[result.length - 4] === "CITY"
      && result[result.length - 3] === "OF"
      && result[result.length - 2] === "ST"
      && result[result.length - 1] === "LOUIS") {
    result.splice(-4, 4);
  } else if (result.length >= 3
      && result[result.length - 2] === "SAINT"
      && result[result.length - 1] === "LOUIS") {
    result.splice(-2, 2);
  } else if (result.length >= 3
      && result[result.length - 2] === "ST"
      && result[result.length - 1] === "LOUIS") {
    result.splice(-2, 2);
  }
  return result;
}

export function parseAddressQuery(query: string): ParsedAddressQuery {
  const normalized = query.trim().replace(/\s+/g, " ");
  if (normalized.length < 5 || normalized.length > 180) {
    throw new Error("Enter a complete Saint Louis street address (5–180 characters).");
  }
  const firstPart = normalized.includes(",") ? normalized.split(",")[0] : normalized;
  const addressPart = removeTrailingLocality(
    firstPart.toUpperCase().replace(/[.,]/g, " ").split(/\s+/).filter(Boolean),
  ).join(" ");
  const unitMatch = addressPart.match(/\s+(?:APT|APARTMENT|UNIT|SUITE|STE|FL|FLOOR|ROOM|RM|#)\s*(.+)\s*$/i);
  const unit = unitMatch ? normalizeUnit(unitMatch[1]) : "";
  const withoutUnit = unitMatch ? addressPart.slice(0, unitMatch.index).trim() : addressPart;
  const houseMatch = withoutUnit.match(/^([A-Z0-9]+(?:\/[A-Z0-9]+)?(?:\s+\d+\/\d+)?(?:-[A-Z0-9]+)?)\s+(.+)$/i);
  if (!houseMatch) {
    throw new Error("Enter the street number and street name, for example: 100 Market St, St. Louis, MO.");
  }
  const houseNumber = normalizeHouseNumber(houseMatch[1]);
  const street = normalizeStreet(houseMatch[2]);
  if (!houseNumber || !street) {
    throw new Error("The address needs both a street number and street name.");
  }
  const baseKey = houseNumber + "|" + street;
  return {
    houseNumber,
    street,
    unit: unit || null,
    baseKey,
    unitKey: unit ? baseKey + "|" + unit : null,
  };
}

async function sha256Hex(value: string | ArrayBuffer): Promise<string> {
  const cryptoApi = globalThis.crypto?.subtle;
  if (!cryptoApi) {
    throw new Error("Local address search requires a secure browser context with Web Crypto (HTTPS).");
  }
  const bytes = typeof value === "string" ? new TextEncoder().encode(value) : value;
  const digest = await cryptoApi.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}

function validateAddressRecord(value: unknown): value is AddressSearchIndexRecord {
  if (!value || typeof value !== "object") return false;
  const rawAddressFields = [
    "address", "street", "house_number", "name", "phone", "email",
    "owner", "owner_name", "username", "user_id", "changeset_id",
  ];
  if (rawAddressFields.some(field => field in value)) return false;
  const record = value as Partial<AddressSearchIndexRecord>;
  return typeof record.base_key_sha256 === "string"
    && /^[0-9a-f]{64}$/.test(record.base_key_sha256)
    && (record.unit_key_sha256 === null
      || (typeof record.unit_key_sha256 === "string" && /^[0-9a-f]{64}$/.test(record.unit_key_sha256)))
    && typeof record.source_feature_id === "string"
    && record.source_feature_id.startsWith("osm:")
    && (record.geometry_role === "area" || record.geometry_role === "point")
    && (record.boundary_relation === "inside" || record.boundary_relation === "crosses")
    && typeof record.longitude === "number" && Number.isFinite(record.longitude)
    && typeof record.latitude === "number" && Number.isFinite(record.latitude)
    && record.longitude >= ST_LOUIS_VIEWBOX.west && record.longitude <= ST_LOUIS_VIEWBOX.east
    && record.latitude >= ST_LOUIS_VIEWBOX.south && record.latitude <= ST_LOUIS_VIEWBOX.north;
}

export async function loadStaticAddressSearchIndex(
  fetcher: typeof fetch = fetch,
): Promise<Map<string, AddressSearchIndexRecord[]>> {
  const cached = addressIndexCache.get(fetcher);
  if (cached) return cached;
  const pending = (async () => {
    const manifestResponse = await fetcher("./data/citywide-address-search/manifest.json", {
      credentials: "same-origin",
      cache: "no-cache",
    });
    if (!manifestResponse.ok) throw new Error("Local address index manifest returned HTTP " + manifestResponse.status + ".");
    const manifest = await manifestResponse.json() as AddressSearchIndexManifest;
    if (manifest.type !== "STLCitywideAddressSearchPackage"
        || manifest.schema_version !== "1.0.0"
        || manifest.source?.license !== "ODbL-1.0"
        || manifest.privacy_policy?.raw_addresses_included !== false
        || manifest.coordinate_reference?.coordinates !== "OGC:CRS84"
        || JSON.stringify(manifest.coordinate_reference?.axis_order) !== JSON.stringify(["longitude", "latitude"])
        || !manifest.assets?.index?.file
        || !/^[A-Za-z0-9._-]+$/.test(manifest.assets.index.file)) {
      throw new Error("The bundled address index manifest is invalid or violates its privacy contract.");
    }

    const indexResponse = await fetcher("./data/citywide-address-search/" + manifest.assets.index.file
      + "?sha256=" + manifest.assets.index.sha256, {
      credentials: "same-origin",
      cache: "force-cache",
    });
    if (!indexResponse.ok) throw new Error("Local address index returned HTTP " + indexResponse.status + ".");
    const bytes = await indexResponse.arrayBuffer();
    if (bytes.byteLength !== manifest.assets.index.bytes || await sha256Hex(bytes) !== manifest.assets.index.sha256) {
      throw new Error("The bundled address index failed its SHA-256 integrity check.");
    }
    const index = JSON.parse(new TextDecoder().decode(bytes)) as AddressSearchIndexPayload;
    if (index.type !== "STLCitywideAddressSearchIndex"
        || index.schema_version !== "1.0.0"
        || JSON.stringify(index.source) !== JSON.stringify(manifest.source)
        || JSON.stringify(index.coordinate_reference) !== JSON.stringify(manifest.coordinate_reference)
        || index.summary?.record_count !== manifest.summary.record_count
        || !Array.isArray(index.records)
        || index.records.length !== manifest.summary.record_count
        || !index.records.every(validateAddressRecord)) {
      throw new Error("The bundled address index payload is invalid.");
    }
    const byBaseKey = new Map<string, AddressSearchIndexRecord[]>();
    for (const record of index.records) {
      const group = byBaseKey.get(record.base_key_sha256) ?? [];
      group.push(record);
      byBaseKey.set(record.base_key_sha256, group);
    }
    return byBaseKey;
  })();
  addressIndexCache.set(fetcher, pending);
  try {
    return await pending;
  } catch (error) {
    addressIndexCache.delete(fetcher);
    throw error;
  }
}

function distanceMeters(a: AddressSearchIndexRecord, b: AddressSearchIndexRecord): number {
  const radians = Math.PI / 180;
  const lat1 = a.latitude * radians;
  const lat2 = b.latitude * radians;
  const deltaLat = (b.latitude - a.latitude) * radians;
  const deltaLon = (b.longitude - a.longitude) * radians;
  const h = Math.sin(deltaLat / 2) ** 2
    + Math.cos(lat1) * Math.cos(lat2) * Math.sin(deltaLon / 2) ** 2;
  return 6_371_000 * 2 * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
}

function spatialClusters(records: AddressSearchIndexRecord[]): AddressSearchIndexRecord[][] {
  const clusters: AddressSearchIndexRecord[][] = [];
  for (const record of records) {
    const cluster = clusters.find(group => group.some(other => distanceMeters(record, other) <= 30));
    if (cluster) cluster.push(record);
    else clusters.push([record]);
  }
  return clusters;
}

function chooseBestRecord(records: AddressSearchIndexRecord[]): AddressSearchIndexRecord {
  return [...records].sort((a, b) => {
    const roleRank = (a.geometry_role === "area" ? 0 : 1) - (b.geometry_role === "area" ? 0 : 1);
    if (roleRank !== 0) return roleRank;
    const boundaryRank = (a.boundary_relation === "inside" ? 0 : 1) - (b.boundary_relation === "inside" ? 0 : 1);
    if (boundaryRank !== 0) return boundaryRank;
    return a.source_feature_id.localeCompare(b.source_feature_id);
  })[0];
}

/** Resolve one explicitly submitted address against the bundled local index. */
export async function geocodeStLouisAddress(
  query: string,
  fetcher: typeof fetch = fetch,
): Promise<GeocodedAddress> {
  const parsed = parseAddressQuery(query);
  const baseHash = await sha256Hex(parsed.baseKey);
  const index = await loadStaticAddressSearchIndex(fetcher);
  const candidates = index.get(baseHash) ?? [];
  if (!candidates.length) {
    throw new Error("No exact match was found in the bundled Saint Louis address index. The address may not be mapped in this OpenStreetMap snapshot.");
  }

  const unitHash = parsed.unitKey ? await sha256Hex(parsed.unitKey) : null;
  const unitMatches = unitHash
    ? candidates.filter(record => record.unit_key_sha256 === unitHash)
    : [];
  const selected = unitMatches.length ? unitMatches : candidates;
  const clusters = spatialClusters(selected);
  if (clusters.length > 1) {
    throw new Error("More than one mapped location shares this street number and name. Include the apartment or unit number if one is available.");
  }
  const best = chooseBestRecord(clusters[0]);
  return {
    displayName: query.trim().replace(/\s+/g, " "),
    latitude: best.latitude,
    longitude: best.longitude,
    category: "building",
    type: "address",
    source: "Bundled OpenStreetMap address index",
    sourceFeatureId: best.source_feature_id,
    unitMatched: !parsed.unitKey || unitMatches.length > 0,
  };
}
