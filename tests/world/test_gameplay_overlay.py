from __future__ import annotations

import unittest

from scripts.world.semantic_identity import build_identity_registry
from scripts.world.gameplay_overlay import (
    GameplayOverlayError,
    build_gameplay_overlay,
    validate_gameplay_overlay,
    _record_id,
)


def sample_registry():
    features = [
        {"id": "building-a", "kind": "building", "provenance": [{"provider": "test", "dataset": "buildings", "source_id": "b-a", "license": "CC0-1.0"}]},
        {"id": "building-b", "kind": "building", "provenance": [{"provider": "test", "dataset": "buildings", "source_id": "b-b", "license": "CC0-1.0"}]},
        {"id": "place-a", "kind": "place", "provenance": [{"provider": "test", "dataset": "places", "source_id": "p-a", "license": "CC0-1.0"}]},
        {"id": "vegetation-a", "kind": "vegetation", "provenance": [{"provider": "test", "dataset": "vegetation", "source_id": "v-a", "license": "CC0-1.0"}]},
        {"id": "road-a", "kind": "road", "provenance": [{"provider": "test", "dataset": "roads", "source_id": "r-a", "license": "CC0-1.0"}]},
    ]
    registry = build_identity_registry(features, release_id="overlay-test-release")
    ids = {entry["canonical_source"]["source_id"]: entry["identity_id"] for entry in registry["entries"]}
    return registry, ids


def sample_records(ids):
    return [
        {
            "stable_key": "building-a-profile",
            "record_type": "building_profile",
            "world_identity_id": ids["b-a"],
            "evidence_status": "authored",
            "payload": {"archetype_id": "stl:building:residential:detached", "enterability": "unknown"},
        },
        {
            "stable_key": "building-a-front-door",
            "record_type": "entrance",
            "world_identity_id": ids["b-a"],
            "parent_record_id": _record_id("building_profile", "profile-a"),
            "evidence_status": "inferred",
            "payload": {"anchor_enu_m": [12.5, -8.0, 0.0], "yaw_degrees": 90, "accessibility": "unknown"},
        },
    ]


class GameplayOverlayTests(unittest.TestCase):
    def test_build_is_deterministic_and_release_bound(self):
        registry, ids = sample_registry()
        records = [{
            "stable_key": "building-a-profile",
            "record_type": "building_profile",
            "world_identity_id": ids["b-a"],
            "payload": {"archetype_id": "stl:building:residential:detached", "enterability": "unknown"},
        }]
        first = build_gameplay_overlay(registry, release_id="release-a", records=records)
        second = build_gameplay_overlay(registry, release_id="release-a", records=records)
        self.assertEqual(first, second)
        self.assertEqual(validate_gameplay_overlay(first, registry, expected_release_id="release-a")["record_count"], 1)
        with self.assertRaisesRegex(GameplayOverlayError, "release_id"):
            validate_gameplay_overlay(first, registry, expected_release_id="release-b")

    def test_overlay_domains_are_independently_namespaced(self):
        registry, ids = sample_registry()
        records = [{
            "stable_key": "building-a-profile",
            "record_type": "building_profile",
            "world_identity_id": ids["b-a"],
            "payload": {"archetype_id": "residential", "enterability": "unknown"},
        }]
        buildings = build_gameplay_overlay(registry, release_id="release-a", records=records, overlay_key="buildings")
        interiors = build_gameplay_overlay(registry, release_id="release-a", records=records, overlay_key="interiors")
        self.assertNotEqual(buildings["overlay_id"], interiors["overlay_id"])
        self.assertNotEqual(buildings["records"][0]["record_id"], interiors["records"][0]["record_id"])
        self.assertEqual(buildings["overlay_key"], "buildings")
        self.assertEqual(interiors["overlay_key"], "interiors")

    def test_provenance_order_is_canonical_and_duplicates_are_rejected(self):
        registry, ids = sample_registry()
        provenance = [
            {"provider": "z-provider", "dataset": "buildings", "source_id": "z-1", "method": "review"},
            {"provider": "a-provider", "dataset": "buildings", "source_id": "a-1", "method": "review"},
        ]
        record = {
            "stable_key": "verified-building",
            "record_type": "building_profile",
            "world_identity_id": ids["b-a"],
            "evidence_status": "source_verified",
            "provenance": provenance,
            "payload": {"archetype_id": "residential", "enterability": "unknown"},
        }
        first = build_gameplay_overlay(registry, release_id="release-a", records=[record])
        second = build_gameplay_overlay(registry, release_id="release-a", records=[{
            **record, "provenance": list(reversed(provenance))
        }])
        self.assertEqual(first, second)
        with self.assertRaisesRegex(GameplayOverlayError, "duplicate provenance"):
            build_gameplay_overlay(registry, release_id="release-a", records=[{
                **record, "provenance": [provenance[0], provenance[0]]
            }])

    def test_validator_rejects_noncanonical_record_order(self):
        registry, ids = sample_registry()
        overlay = build_gameplay_overlay(registry, release_id="release-a", records=[
            {
                "stable_key": "profile-a",
                "record_type": "building_profile",
                "world_identity_id": ids["b-a"],
                "payload": {"archetype_id": "residential", "enterability": "unknown"},
            },
            {
                "stable_key": "profile-b",
                "record_type": "building_profile",
                "world_identity_id": ids["b-b"],
                "payload": {"archetype_id": "residential", "enterability": "unknown"},
            },
        ])
        overlay["records"].reverse()
        with self.assertRaisesRegex(GameplayOverlayError, "sorted by record_id"):
            validate_gameplay_overlay(overlay, registry)

    def test_rejects_identity_from_wrong_entity_type(self):
        registry, ids = sample_registry()
        records = [{
            "stable_key": "bad-entrance",
            "record_type": "entrance",
            "world_identity_id": ids["p-a"],
            "payload": {"anchor_enu_m": [0, 0, 0], "yaw_degrees": 0, "accessibility": "unknown"},
        }]
        with self.assertRaisesRegex(GameplayOverlayError, "incompatible world identity"):
            build_gameplay_overlay(registry, release_id="release-a", records=records)

    def test_rejects_unknown_world_identity(self):
        registry, _ = sample_registry()
        records = [{
            "stable_key": "bad-profile",
            "record_type": "building_profile",
            "world_identity_id": "stl:building:00000000-0000-5000-8000-000000000000",
            "payload": {"archetype_id": "residential", "enterability": "unknown"},
        }]
        with self.assertRaisesRegex(GameplayOverlayError, "unknown world identity"):
            build_gameplay_overlay(registry, release_id="release-a", records=records)

    def test_rejects_duplicate_stable_authoring_keys(self):
        registry, ids = sample_registry()
        record = {
            "stable_key": "same",
            "record_type": "building_profile",
            "world_identity_id": ids["b-a"],
            "payload": {"archetype_id": "residential", "enterability": "unknown"},
        }
        with self.assertRaisesRegex(GameplayOverlayError, "duplicate stable authoring key"):
            build_gameplay_overlay(registry, release_id="release-a", records=[record, record])

    def test_rejects_modified_content_hash(self):
        registry, ids = sample_registry()
        overlay = build_gameplay_overlay(registry, release_id="release-a", records=[{
            "stable_key": "building-a-profile",
            "record_type": "building_profile",
            "world_identity_id": ids["b-a"],
            "payload": {"archetype_id": "residential", "enterability": "unknown"},
        }])
        overlay["records"][0]["payload"]["enterability"] = "enterable"
        with self.assertRaisesRegex(GameplayOverlayError, "build_id"):
            validate_gameplay_overlay(overlay, registry)

    def test_rejects_source_verified_record_without_provenance(self):
        registry, ids = sample_registry()
        records = [{
            "stable_key": "verified-profile",
            "record_type": "building_profile",
            "world_identity_id": ids["b-a"],
            "evidence_status": "source_verified",
            "payload": {"archetype_id": "residential", "enterability": "unknown"},
        }]
        with self.assertRaisesRegex(GameplayOverlayError, "requires provenance"):
            build_gameplay_overlay(registry, release_id="release-a", records=records)

    def test_rejects_non_finite_and_boolean_coordinates(self):
        registry, ids = sample_registry()
        for coordinate in (float("nan"), True):
            with self.subTest(coordinate=coordinate):
                records = [{
                    "stable_key": "bad-resource",
                    "record_type": "resource_node",
                    "world_identity_id": ids["b-a"],
                    "payload": {"definition_id": "resource:wood", "anchor_enu_m": [0, coordinate, 0], "respawn_policy": "none"},
                }]
                with self.assertRaisesRegex(GameplayOverlayError, "finite number"):
                    build_gameplay_overlay(registry, release_id="release-a", records=records)

    def test_rejects_unsupported_root_fields(self):
        registry, ids = sample_registry()
        overlay = build_gameplay_overlay(registry, release_id="release-a", records=[{
            "stable_key": "profile",
            "record_type": "building_profile",
            "world_identity_id": ids["b-a"],
            "payload": {"archetype_id": "residential", "enterability": "unknown"},
        }])
        overlay["debug"] = True
        with self.assertRaisesRegex(GameplayOverlayError, "unsupported root fields"):
            validate_gameplay_overlay(overlay, registry)

    def test_rejects_parent_from_different_building(self):
        registry, ids = sample_registry()
        records = [
            {
                "stable_key": "profile-a",
                "record_type": "building_profile",
                "world_identity_id": ids["b-a"],
                "payload": {"archetype_id": "residential", "enterability": "unknown"},
            },
            {
                "stable_key": "entrance-b",
                "record_type": "entrance",
                "world_identity_id": ids["b-b"],
                "parent_record_id": _record_id("building_profile", "profile-a"),
                "payload": {"anchor_enu_m": [0, 0, 0], "yaw_degrees": 0, "accessibility": "unknown"},
            },
        ]
        with self.assertRaisesRegex(GameplayOverlayError, "same world identity"):
            build_gameplay_overlay(registry, release_id="release-a", records=records)

    def test_rejects_unsupported_parent_type(self):
        registry, ids = sample_registry()
        records = [
            {
                "stable_key": "parent-entrance",
                "record_type": "entrance",
                "world_identity_id": ids["b-a"],
                "payload": {"anchor_enu_m": [0, 0, 0], "yaw_degrees": 0, "accessibility": "unknown"},
            },
            {
                "stable_key": "entrance",
                "record_type": "entrance",
                "world_identity_id": ids["b-a"],
                "parent_record_id": _record_id("entrance", "parent-entrance"),
                "payload": {"anchor_enu_m": [1, 0, 0], "yaw_degrees": 90, "accessibility": "unknown"},
            },
        ]
        with self.assertRaisesRegex(GameplayOverlayError, "incompatible parent record type"):
            build_gameplay_overlay(registry, release_id="release-a", records=records)


if __name__ == "__main__":
    unittest.main()
