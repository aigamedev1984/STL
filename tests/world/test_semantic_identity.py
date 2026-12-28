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

    def test_merged_requires_successor(self):
        a=build_identity_registry([feature()],release_id="a"); a["entries"][0]["status"]="merged"
        with self.assertRaisesRegex(IdentityError,"requires explicit"): validate_identity_registry(a)
if __name__=="__main__": unittest.main()
