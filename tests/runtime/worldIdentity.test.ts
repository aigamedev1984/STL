import { describe, expect, it } from "vitest";
import { assertPersistentIdentity, createWorldIdentityIndex } from "../../src/world/worldIdentity";
import type { WorldIdentityRegistry } from "../../src/world/mapAssets";

const buildingId = "stl:building:123e4567-e89b-52d3-a456-426614174000";
const roadId = "stl:road:123e4567-e89b-52d3-a456-426614174001";
const connectorId = "stl:connector:123e4567-e89b-52d3-a456-426614174002";
const placeId = "stl:place:123e4567-e89b-52d3-a456-426614174003";
function registry(): WorldIdentityRegistry {
  return {
    type: "STLWorldIdentityRegistry", schema_version: "1.2.0", registry_id: "stl:saint-louis", release_id: "test",
    entries: [
      { identity_id: buildingId, entity_type: "building", status: "active", canonical_source: {provider:"test",dataset:"buildings",source_id:"b1",license:"CC0"}, source_aliases: [{provider:"test",dataset:"buildings",source_id:"b1",license:"CC0"}] },
      { identity_id: roadId, entity_type: "road", status: "active", canonical_source: {provider:"test",dataset:"roads",source_id:"r1",license:"CC0"}, source_aliases: [{provider:"test",dataset:"roads",source_id:"r1",license:"CC0"}] },
      { identity_id: connectorId, entity_type: "connector", status: "active", canonical_source: {provider:"test",dataset:"connectors",source_id:"c1",license:"CC0"}, source_aliases: [{provider:"test",dataset:"connectors",source_id:"c1",license:"CC0"}] },
    ],
    feature_bindings: [{feature_id:"building:b1",identity_id:buildingId},{feature_id:"road:r1",identity_id:roadId},{feature_id:"connector:c1",identity_id:connectorId}],
  };
}
describe("persistent world identity index", () => {
  it("resolves source feature IDs to geometry-independent persistent IDs", () => {
    const index = createWorldIdentityIndex(registry());
    expect(index.resolveFeature("building:b1")).toBe(buildingId);
    expect(index.resolveFeature("road:r1")).toBe(roadId);
    expect(index.resolveFeature("connector:c1")).toBe(connectorId);
    expect(index.size).toBe(3);
  });
  it("does not resolve unknown features by geometry or guesswork", () => {
    const index = createWorldIdentityIndex(registry());
    expect(() => index.resolveFeature("building:unknown")).toThrow(/No persistent identity/);
  });
  it("rejects duplicate feature bindings", () => {
    const value = registry();
    value.feature_bindings.push(value.feature_bindings[0]);
    expect(() => createWorldIdentityIndex(value)).toThrow(/duplicate feature bindings/);
  });
  it("rejects mismatched entity types", () => {
    const value = registry();
    value.feature_bindings[0].identity_id = roadId;
    expect(() => createWorldIdentityIndex(value)).toThrow(/mismatched entity type/);
  });
  it("rejects dangling identity references", () => {
    const value = registry();
    value.feature_bindings[0].identity_id = "stl:building:123e4567-e89b-52d3-a456-426614174099";
    expect(() => createWorldIdentityIndex(value)).toThrow(/unknown identity/);
  });

  it("resolves source place IDs in registry schema 1.3.0 without conflating buildings", () => {
    const value = registry();
    value.schema_version = "1.3.0";
    value.entries.push({
      identity_id: placeId, entity_type: "place", status: "active",
      canonical_source: {provider:"overture maps foundation",dataset:"places",source_id:"p1",license:"CDLA-Permissive-2.0"},
      source_aliases: [{provider:"overture maps foundation",dataset:"places",source_id:"p1",license:"CDLA-Permissive-2.0"}],
    });
    value.feature_bindings.push({feature_id:"place:overture:p1",identity_id:placeId});
    const index = createWorldIdentityIndex(value);
    expect(index.resolveFeature("place:overture:p1")).toBe(placeId);
    expect(index.resolveFeature("building:b1")).toBe(buildingId);
    expect(placeId).not.toBe(buildingId);
  });

  it("rejects place identities in schema 1.2.0", () => {
    const value = registry();
    value.entries.push({
      identity_id: placeId, entity_type: "place", status: "active",
      canonical_source: {provider:"overture maps foundation",dataset:"places",source_id:"p1",license:"CDLA-Permissive-2.0"},
      source_aliases: [{provider:"overture maps foundation",dataset:"places",source_id:"p1",license:"CDLA-Permissive-2.0"}],
    });
    value.feature_bindings.push({feature_id:"place:overture:p1",identity_id:placeId});
    expect(() => createWorldIdentityIndex(value)).toThrow(/invalid ID or entity type/);
  });

  it("rejects source aliases shared by different identities", () => {
    const value = registry();
    value.entries[1].source_aliases = [value.entries[0].source_aliases[0]];
    expect(() => createWorldIdentityIndex(value)).toThrow(/maps to multiple identities/);
  });

  it("rejects merged or split identities without explicit successors", () => {
    const value = registry();
    value.entries[0].status = "merged";
    expect(() => createWorldIdentityIndex(value)).toThrow(/invalid lifecycle successors/);
  });

  it("rejects lifecycle successors that are not present in the registry", () => {
    const value = registry();
    value.entries[0].status = "retired";
    value.entries[0].successor_identity_ids = ["stl:building:123e4567-e89b-52d3-a456-426614174099"];
    expect(() => createWorldIdentityIndex(value)).toThrow(/unknown lifecycle successor/);
  });

  it("validates identity IDs before save/gameplay code accepts them", () => {
    const index = createWorldIdentityIndex(registry());
    expect(assertPersistentIdentity(index, buildingId)).toBe(buildingId);
    expect(() => assertPersistentIdentity(index, "stl:building:missing")).toThrow(/Unknown persistent/);
  });
});
