import type { WorldIdentityRegistry } from "./mapAssets";

export type PersistentIdentityId = string & { readonly __persistentIdentityId: unique symbol };
export type WorldEntityType = "building" | "road" | "connector" | "block" | "entrance" | "intersection" | "place" | "water" | "vegetation" | "landmark" | "terrain";
export type WorldIdentityStatus = "active" | "retired" | "merged" | "split";

export interface WorldIdentityEntry {
  identity_id: string;
  entity_type: WorldEntityType;
  status: WorldIdentityStatus;
  canonical_source: Readonly<Record<string, string>>;
  source_aliases: ReadonlyArray<Readonly<Record<string, string>>>;
  successor_identity_ids?: ReadonlyArray<string>;
}
export interface WorldIdentityIndex {
  readonly size: number;
  resolveFeature(featureId: string): PersistentIdentityId;
  get(identityId: string): Readonly<WorldIdentityEntry> | undefined;
  has(identityId: string): boolean;
}

const ID_PATTERN = /^stl:([a-z]+):[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const ENTITY_TYPES = new Set<WorldEntityType>(["building","road","connector","block","entrance","intersection","place","water","vegetation","landmark","terrain"]);
const STATUSES = new Set<WorldIdentityStatus>(["active","retired","merged","split"]);
const ENTITY_TYPES_BY_SCHEMA: Record<WorldIdentityRegistry["schema_version"], ReadonlySet<WorldEntityType>> = {
  "1.1.0": new Set(["building","road","block","entrance","intersection","water","vegetation","landmark","terrain"]),
  "1.2.0": new Set(["building","road","connector","block","entrance","intersection","water","vegetation","landmark","terrain"]),
  "1.3.0": ENTITY_TYPES,
};
function requiredText(value: unknown, label: string): string {
  if (typeof value !== "string" || !value.trim()) throw new Error("Persistent identity " + label + " must be a non-empty string.");
  return value.trim();
}
function aliasKey(value: Record<string, string>): string {
  const key = [
    requiredText(value.provider, "source provider").toLowerCase(),
    requiredText(value.dataset, "source dataset").toLowerCase(),
    requiredText(value.source_id, "source ID"),
  ].join("|");
  requiredText(value.license, "source license");
  return key;
}

export function createWorldIdentityIndex(registry: WorldIdentityRegistry): WorldIdentityIndex {
  if (!registry || registry.type !== "STLWorldIdentityRegistry" || registry.registry_id !== "stl:saint-louis" || !["1.1.0","1.2.0","1.3.0"].includes(registry.schema_version)) {
    throw new Error("Unsupported persistent world identity registry.");
  }
  requiredText(registry.release_id, "release ID");
  if (!Array.isArray(registry.entries) || !Array.isArray(registry.feature_bindings)) {
    throw new Error("Persistent world identity registry is missing entries or feature bindings.");
  }
  const allowedTypes = ENTITY_TYPES_BY_SCHEMA[registry.schema_version];
  const entries = new Map<string, Readonly<WorldIdentityEntry>>();
  const aliasOwners = new Map<string, string>();
  for (const entry of registry.entries) {
    const match = typeof entry.identity_id === "string" ? ID_PATTERN.exec(entry.identity_id) : null;
    if (!match || match[1] !== entry.entity_type || !ENTITY_TYPES.has(entry.entity_type as WorldEntityType) || !allowedTypes.has(entry.entity_type as WorldEntityType)) {
      throw new Error("Persistent identity has an invalid ID or entity type.");
    }
    if (!STATUSES.has(entry.status as WorldIdentityStatus)) {
      throw new Error("Persistent identity has an unsupported lifecycle status.");
    }
    if (entry.successor_identity_ids !== undefined && !Array.isArray(entry.successor_identity_ids)) {
      throw new Error("Persistent identity has invalid lifecycle successors.");
    }
    const successors = entry.successor_identity_ids ?? [];
    if (!Array.isArray(successors) || successors.some(id => typeof id !== "string" || !id.trim()) ||
        ((entry.status === "merged" || entry.status === "split") && successors.length === 0) ||
        successors.includes(entry.identity_id) || new Set(successors).size !== successors.length) {
      throw new Error("Persistent identity has invalid lifecycle successors.");
    }
    if (entries.has(entry.identity_id)) throw new Error("Persistent identity registry contains duplicate IDs.");
    if (!entry.canonical_source || !Array.isArray(entry.source_aliases) || entry.source_aliases.length === 0) {
      throw new Error("Persistent identity is missing canonical source provenance.");
    }
    const canonicalKey = aliasKey(entry.canonical_source);
    const sourceKeys = new Set<string>();
    for (const alias of entry.source_aliases) {
      if (!alias || typeof alias !== "object") throw new Error("Persistent identity contains an invalid source alias.");
      const key = aliasKey(alias);
      sourceKeys.add(key);
      const owner = aliasOwners.get(key);
      if (owner && owner !== entry.identity_id) throw new Error("Persistent source alias maps to multiple identities.");
      aliasOwners.set(key, entry.identity_id);
    }
    if (!sourceKeys.has(canonicalKey)) throw new Error("Persistent identity canonical source is not included in its source aliases.");
    const immutableEntry = Object.freeze({
      ...entry,
      canonical_source: Object.freeze({ ...entry.canonical_source }),
      source_aliases: Object.freeze(entry.source_aliases.map(alias => Object.freeze({ ...alias }))),
      successor_identity_ids: entry.successor_identity_ids ? Object.freeze([...entry.successor_identity_ids]) : undefined,
    }) as Readonly<WorldIdentityEntry>;
    entries.set(entry.identity_id, immutableEntry);
  }
  for (const entry of entries.values()) {
    for (const successor of entry.successor_identity_ids ?? []) {
      if (!entries.has(successor)) throw new Error("Persistent identity references an unknown lifecycle successor.");
    }
  }
  const bindings = new Map<string, PersistentIdentityId>();
  for (const binding of registry.feature_bindings) {
    const featureId = requiredText(binding?.feature_id, "feature binding ID");
    const identityId = requiredText(binding?.identity_id, "feature binding identity ID");
    if (bindings.has(featureId)) throw new Error("Persistent identity registry contains duplicate feature bindings.");
    const entry = entries.get(identityId);
    if (!entry) throw new Error("Persistent identity feature binding references an unknown identity.");
    const expectedType = featureId.split(":", 1)[0];
    if (ENTITY_TYPES.has(expectedType as WorldEntityType) && expectedType !== entry.entity_type) {
      throw new Error("Persistent identity feature binding has a mismatched entity type.");
    }
    bindings.set(featureId, identityId as PersistentIdentityId);
  }
  return Object.freeze({
    size: entries.size,
    resolveFeature(featureId: string): PersistentIdentityId {
      const identity = bindings.get(featureId);
      if (!identity) throw new Error("No persistent identity is registered for feature: " + featureId);
      return identity;
    },
    get(identityId: string): Readonly<WorldIdentityEntry> | undefined {
      return entries.get(identityId);
    },
    has(identityId: string): boolean {
      return entries.has(identityId);
    },
  });
}

export function assertPersistentIdentity(index: WorldIdentityIndex, identityId: string): PersistentIdentityId {
  if (!index.has(identityId)) throw new Error("Unknown persistent world identity: " + identityId);
  return identityId as PersistentIdentityId;
}
