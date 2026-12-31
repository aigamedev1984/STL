from __future__ import annotations
import copy
import unittest
from scripts.world.semantic_identity import IdentityError,build_identity_registry,validate_identity_registry
def feature(kind="building",source_id="way/123",extra=None):
    p=[{"provider":"OpenStreetMap","dataset":"buildings","source_id":source_id,"license":"ODbL-1.0"}]
    if extra:p.extend(extra)
    return {"id":"osm:"+source_id,"kind":kind,"provenance":p}
class PersistentIdentityTests(unittest.TestCase):
    def test_deterministic(self):
        a=build_identity_registry([feature()],release_id="snapshot-a"); b=build_identity_registry([feature()],release_id="snapshot-a")
        self.assertEqual(a["entries"],b["entries"]); self.assertEqual(validate_identity_registry(a)["unique_identity_count"],1)
    def test_geometry_and_transient_id_not_used(self):
        f=feature(); a=build_identity_registry([f],release_id="a"); f["id"]="mesh-index-42"; f["geometry"]={"type":"Polygon","coordinates":[]}
        b=build_identity_registry([f],release_id="b"); self.assertEqual(a["entries"][0]["identity_id"],b["entries"][0]["identity_id"])
    def test_alias_preserves_existing_identity(self):
        a=build_identity_registry([feature()],release_id="a")
        f=feature("building","way/999",[{"provider":"OpenStreetMap","dataset":"buildings","source_id":"way/123","license":"ODbL-1.0"}])
        b=build_identity_registry([f],release_id="b",previous_registry=a)
        self.assertEqual(a["entries"][0]["identity_id"],b["entries"][0]["identity_id"]); self.assertEqual(len(b["entries"][0]["source_aliases"]),2)
    def test_feature_bindings_resolve_source_features_to_persistent_ids(self):
        registry = build_identity_registry([feature()], release_id="snapshot-a")
        self.assertEqual(registry["feature_bindings"], [{
            "feature_id": "osm:way/123",
            "identity_id": registry["entries"][0]["identity_id"],
        }])

    def test_duplicate_feature_ids_fail(self):
        duplicate = feature(source_id="way/456"); duplicate["id"] = feature()["id"]
        with self.assertRaisesRegex(IdentityError, "duplicate current feature id"):
            build_identity_registry([feature(), duplicate], release_id="snapshot-a")

    def test_partial_refresh_does_not_retire_missing_entities(self):
        a=build_identity_registry([feature(),feature(source_id="way/456")],release_id="a"); b=build_identity_registry([feature()],release_id="partial",previous_registry=a)
        self.assertEqual(len(b["entries"]),2); self.assertTrue(all(e["status"]=="active" for e in b["entries"]))
    def test_ambiguous_merge_fails_closed(self):
        a=build_identity_registry([feature(source_id="way/123"),feature(source_id="way/456")],release_id="a")
        f=feature(source_id="way/789",extra=[{"provider":"OpenStreetMap","dataset":"buildings","source_id":s,"license":"ODbL-1.0"} for s in ("way/123","way/456")])
        with self.assertRaisesRegex(IdentityError,"multiple prior identities"): build_identity_registry([f],release_id="b",previous_registry=a)
    def test_duplicate_current_alias_fails(self):
        duplicate=feature(); duplicate["id"]="second-feature"
        with self.assertRaisesRegex(IdentityError,"multiple features"): build_identity_registry([feature(),duplicate],release_id="a")
    def test_entity_type_change_fails(self):
        a=build_identity_registry([feature()],release_id="a")
        with self.assertRaisesRegex(IdentityError,"changes entity type"): build_identity_registry([feature("landmark")],release_id="b",previous_registry=a)
    def test_invalid_identity_fails(self):
        a=build_identity_registry([feature()],release_id="a"); a["entries"][0]["identity_id"]="mesh-index:42"
        with self.assertRaisesRegex(IdentityError,"valid STL identity"): validate_identity_registry(a)
    def test_binding_to_unknown_identity_fails_validation(self):
        registry = build_identity_registry([feature()], release_id="snapshot-a")
        registry["feature_bindings"][0]["identity_id"] = "stl:building:00000000-0000-5000-8000-000000000000"
        with self.assertRaisesRegex(IdentityError, "unknown identity"):
            validate_identity_registry(registry)

    def test_connector_entity_has_deterministic_persistent_identity(self):
        connector={"id":"connector:c1","kind":"connector","provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation_connectors","source_id":"c1","license":"ODbL-1.0"}]}
        registry=build_identity_registry([connector],release_id="snapshot-a")
        self.assertEqual(registry["entries"][0]["entity_type"],"connector")
        self.assertEqual(registry["feature_bindings"][0]["feature_id"],"connector:c1")

    def test_previous_schema_1_1_registry_is_migrated_without_changing_ids(self):
        previous=build_identity_registry([feature()],release_id="snapshot-a")
        previous["schema_version"]="1.1.0"
        original_id=previous["entries"][0]["identity_id"]
        connector={"id":"connector:c1","kind":"connector","provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation_connectors","source_id":"c1","license":"ODbL-1.0"}]}
        updated=build_identity_registry([feature(),connector],release_id="snapshot-b",previous_registry=previous)
        self.assertEqual(updated["schema_version"],"1.3.0")
        self.assertIn(original_id,{entry["identity_id"] for entry in updated["entries"]})


    def test_place_entity_has_deterministic_persistent_identity(self):
        place={"id":"place:overture:abc","kind":"place","provenance":[{"provider":"Overture Maps Foundation","dataset":"places","source_id":"abc","license":"CDLA-Permissive-2.0"}]}
        registry=build_identity_registry([place],release_id="snapshot-a")
        self.assertEqual(registry["entries"][0]["entity_type"],"place")
        self.assertEqual(registry["feature_bindings"][0]["feature_id"],"place:overture:abc")

    def test_previous_schema_1_2_registry_migrates_to_1_3_without_changing_ids(self):
        previous=build_identity_registry([feature()],release_id="snapshot-a")
        previous["schema_version"]="1.2.0"
        original_id=previous["entries"][0]["identity_id"]
        place={"id":"overture-place:abc","kind":"place","provenance":[{"provider":"Overture Maps Foundation","dataset":"places","source_id":"abc","license":"CDLA-Permissive-2.0"}]}
        updated=build_identity_registry([feature(),place],release_id="snapshot-b",previous_registry=previous)
        self.assertEqual(updated["schema_version"],"1.3.0")
        self.assertIn(original_id,{entry["identity_id"] for entry in updated["entries"]})

    def test_place_cannot_reuse_a_building_source_alias(self):
        previous=build_identity_registry([feature("building","shared-source")],release_id="snapshot-a")
        place={"id":"place:shared-source","kind":"place","provenance":[{"provider":"OpenStreetMap","dataset":"buildings","source_id":"shared-source","license":"ODbL-1.0"}]}
        with self.assertRaisesRegex(IdentityError,"changes entity type"):
            build_identity_registry([place],release_id="snapshot-b",previous_registry=previous)


    def test_legacy_schema_1_2_accepts_connectors_but_not_places(self):
        previous=build_identity_registry([feature()],release_id="snapshot-a")
        previous["schema_version"]="1.2.0"
        connector={"id":"connector:c1","kind":"connector","provenance":[{"provider":"Overture Maps Foundation","dataset":"transportation_connectors","source_id":"c1","license":"ODbL-1.0"}]}
        previous=build_identity_registry([feature(),connector],release_id="snapshot-b",previous_registry=previous)
        previous["schema_version"]="1.2.0"
        self.assertEqual(validate_identity_registry(previous)["connector_count"],1)
        previous["entries"].append({"identity_id":"stl:place:123e4567-e89b-52d3-a456-426614174003","entity_type":"place","canonical_source":{"provider":"test","dataset":"places","source_id":"p1","license":"CC0"},"source_aliases":[{"provider":"test","dataset":"places","source_id":"p1","license":"CC0"}],"status":"active","successor_identity_ids":[],"created_in":"snapshot-b","last_seen_in":"snapshot-b"})
        with self.assertRaisesRegex(IdentityError,"unsupported for registry schema 1.2.0"):
            validate_identity_registry(previous)

    def test_previous_schema_1_2_with_place_is_rejected_before_migration(self):
        previous=build_identity_registry([feature()],release_id="snapshot-a")
        place=build_identity_registry([{
            "id":"place:overture:p1","kind":"place",
            "provenance":[{"provider":"Overture Maps Foundation","dataset":"places","source_id":"p1","license":"CDLA-Permissive-2.0"}]
        }],release_id="snapshot-a")
        previous["entries"].extend(place["entries"])
        previous["schema_version"]="1.2.0"
        with self.assertRaisesRegex(IdentityError,"unsupported for registry schema 1.2.0"):
            build_identity_registry([feature()],release_id="snapshot-b",previous_registry=previous)

    def test_typed_feature_binding_must_match_identity_type(self):
        registry=build_identity_registry([feature()],release_id="snapshot-a")
        registry["feature_bindings"][0]["feature_id"]="place:overture:p1"
        with self.assertRaisesRegex(IdentityError,"entity type mismatch"):
            validate_identity_registry(registry)

    def test_merged_requires_successor(self):
        a=build_identity_registry([feature()],release_id="a"); a["entries"][0]["status"]="merged"
        with self.assertRaisesRegex(IdentityError,"requires explicit"): validate_identity_registry(a)
if __name__=="__main__": unittest.main()
