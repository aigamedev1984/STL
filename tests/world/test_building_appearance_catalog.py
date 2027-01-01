from __future__ import annotations

import unittest

from scripts.world.semantic_identity import build_identity_registry
from scripts.world.building_appearance_catalog import (
    BuildingAppearanceError,
    build_building_appearance_catalog,
    validate_building_appearance_catalog,
)


DEFINITIONS = {
    "archetypes": ["stl:appearance:archetype:residential-detached", "stl:appearance:archetype:commercial-midrise"],
    "roofs": ["stl:appearance:roof:pitched", "stl:appearance:roof:flat"],
    "facades": ["stl:appearance:facade:brick", "stl:appearance:facade:glass"],
    "material_palettes": ["stl:appearance:palette:stl-brick"],
    "frontages": ["stl:appearance:frontage:rowhouse"],
    "landmarks": ["stl:appearance:landmark:gateway-arch"],
}


def sample_registry():
    features = [
        {"id": "building-a", "kind": "building", "provenance": [{"provider": "test", "dataset": "buildings", "source_id": "b-a", "license": "CC0-1.0"}]},
        {"id": "building-b", "kind": "building", "provenance": [{"provider": "test", "dataset": "buildings", "source_id": "b-b", "license": "CC0-1.0"}]},
        {"id": "place-a", "kind": "place", "provenance": [{"provider": "test", "dataset": "places", "source_id": "p-a", "license": "CC0-1.0"}]},
    ]
    registry = build_identity_registry(features, release_id="appearance-test-release")
    ids = {entry["canonical_source"]["source_id"]: entry["identity_id"] for entry in registry["entries"]}
    return registry, ids


def measured_profile(world_id):
    return {
        "stable_key": "building-a",
        "world_identity_id": world_id,
        "appearance_evidence_status": "authored",
        "height_evidence_status": "source_verified",
        "height_provenance": [{"provider": "survey", "dataset": "building-heights", "source_id": "height-1", "method": "reviewed_measurement"}],
        "archetype_id": "stl:appearance:archetype:residential-detached",
        "height_basis": "accepted_measurement",
        "height_confidence": "high",
        "height_m": 12.5,
        "height_uncertainty_m": [12.0, 13.0],
        "roof_profile_id": "stl:appearance:roof:pitched",
        "facade_profile_id": "stl:appearance:facade:brick",
        "material_palette_id": "stl:appearance:palette:stl-brick",
        "frontage_profile_id": "stl:appearance:frontage:rowhouse",
    }


class BuildingAppearanceCatalogTests(unittest.TestCase):
    def test_build_is_deterministic_and_release_bound(self):
        registry, ids = sample_registry()
        first = build_building_appearance_catalog(
            registry, release_id="release-a", catalog_key="stl-base",
            definitions=DEFINITIONS, profiles=[measured_profile(ids["b-a"])],
        )
        second = build_building_appearance_catalog(
            registry, release_id="release-a", catalog_key="stl-base",
            definitions=DEFINITIONS, profiles=[measured_profile(ids["b-a"])],
        )
        self.assertEqual(first, second)
        report = validate_building_appearance_catalog(first, registry, expected_release_id="release-a")
        self.assertEqual(report["profile_count"], 1)
        self.assertEqual(report["source_verified_count"], 1)
        self.assertEqual(report["appearance_source_verified_count"], 0)
        self.assertEqual(report["height_source_verified_count"], 1)
        with self.assertRaisesRegex(BuildingAppearanceError, "release_id"):
            validate_building_appearance_catalog(first, registry, expected_release_id="release-b")

    def test_variant_seed_is_deterministic_and_catalog_domains_are_independent(self):
        registry, ids = sample_registry()
        profile = measured_profile(ids["b-a"])
        first = build_building_appearance_catalog(registry, release_id="r1", catalog_key="district-a", definitions=DEFINITIONS, profiles=[profile])
        second = build_building_appearance_catalog(registry, release_id="r1", catalog_key="district-b", definitions=DEFINITIONS, profiles=[profile])
        self.assertNotEqual(first["catalog_id"], second["catalog_id"])
        self.assertNotEqual(first["profiles"][0]["profile_id"], second["profiles"][0]["profile_id"])
        self.assertEqual(first["profiles"][0]["variant_seed"], second["profiles"][0]["variant_seed"])

    def test_contextual_massing_is_explicitly_low_confidence(self):
        registry, ids = sample_registry()
        profile = {
            "stable_key": "building-b",
            "world_identity_id": ids["b-b"],
            "appearance_evidence_status": "inferred",
            "height_evidence_status": "inferred",
            "archetype_id": "stl:appearance:archetype:commercial-midrise",
            "height_basis": "contextual_massing",
            "height_confidence": "low",
            "height_m": 18.0,
        }
        catalog = build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])
        report = validate_building_appearance_catalog(catalog, registry)
        self.assertEqual(report["contextual_massing_count"], 1)

    def test_floor_count_estimate_retains_its_source_count(self):
        registry, ids = sample_registry()
        profile = {
            "stable_key": "building-b",
            "world_identity_id": ids["b-b"],
            "appearance_evidence_status": "authored",
            "height_evidence_status": "inferred",
            "height_provenance": [{"provider": "osm", "dataset": "building-levels", "source_id": "way-2", "method": "tagged_levels"}],
            "archetype_id": "stl:appearance:archetype:commercial-midrise",
            "height_basis": "floor_count_estimate",
            "height_confidence": "medium",
            "height_m": 15.0,
            "floor_count_estimate": 4,
        }
        catalog = build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])
        self.assertEqual(catalog["profiles"][0]["floor_count_estimate"], 4)
        profile.pop("floor_count_estimate")
        with self.assertRaisesRegex(BuildingAppearanceError, "floor_count_estimate must be an integer"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])

    def test_unknown_height_has_no_numeric_value(self):
        registry, ids = sample_registry()
        profile = {
            "stable_key": "building-a",
            "world_identity_id": ids["b-a"],
            "appearance_evidence_status": "inferred",
            "height_evidence_status": "unknown",
            "archetype_id": "stl:appearance:archetype:residential-detached",
            "height_basis": "unknown",
            "height_confidence": "unknown",
        }
        catalog = build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])
        self.assertEqual(validate_building_appearance_catalog(catalog, registry)["unknown_height_count"], 1)

    def test_unknown_height_defaults_to_unknown_evidence(self):
        registry, ids = sample_registry()
        profile = {
            "stable_key": "unknown-building",
            "world_identity_id": ids["b-a"],
            "archetype_id": "stl:appearance:archetype:residential-detached",
        }
        catalog = build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])
        self.assertEqual(catalog["profiles"][0]["appearance_evidence_status"], "authored")
        self.assertEqual(catalog["profiles"][0]["height_evidence_status"], "unknown")
        self.assertEqual(catalog["profiles"][0]["height_basis"], "unknown")
        self.assertEqual(catalog["profiles"][0]["height_confidence"], "unknown")

    def test_rejects_non_building_identity(self):
        registry, ids = sample_registry()
        profile = measured_profile(ids["p-a"])
        with self.assertRaisesRegex(BuildingAppearanceError, "must reference a building"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])

    def test_source_verified_appearance_requires_its_own_provenance(self):
        registry, ids = sample_registry()
        profile = measured_profile(ids["b-a"])
        profile["appearance_evidence_status"] = "source_verified"
        profile["appearance_provenance"] = []
        with self.assertRaisesRegex(BuildingAppearanceError, "appearance_provenance"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])

    def test_rejects_missing_catalog_definition(self):
        registry, ids = sample_registry()
        profile = measured_profile(ids["b-a"])
        profile["roof_profile_id"] = "stl:appearance:roof:unknown"
        with self.assertRaisesRegex(BuildingAppearanceError, "does not resolve"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])

    def test_rejects_gameplay_state_in_appearance_profile(self):
        registry, ids = sample_registry()
        profile = measured_profile(ids["b-a"])
        profile["enterability"] = "enterable"
        with self.assertRaisesRegex(BuildingAppearanceError, "unsupported fields"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])

    def test_rejects_unvalidated_height_with_high_confidence(self):
        registry, ids = sample_registry()
        profile = measured_profile(ids["b-a"])
        profile.update({
            "height_basis": "unvalidated_source_tag",
            "height_confidence": "high",
        })
        with self.assertRaisesRegex(BuildingAppearanceError, "unvalidated_source_tag"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])

    def test_rejects_source_height_without_provenance(self):
        registry, ids = sample_registry()
        profile = measured_profile(ids["b-a"])
        profile["height_provenance"] = []
        with self.assertRaisesRegex(BuildingAppearanceError, "height_provenance"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])

    def test_rejects_duplicate_building_profiles(self):
        registry, ids = sample_registry()
        a = measured_profile(ids["b-a"])
        b = {**measured_profile(ids["b-a"]), "stable_key": "duplicate"}
        with self.assertRaisesRegex(BuildingAppearanceError, "multiple active appearance profiles"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[a, b])

    def test_rejects_invalid_height_uncertainty_and_non_finite_values(self):
        registry, ids = sample_registry()
        profile = measured_profile(ids["b-a"])
        profile["height_uncertainty_m"] = [13.0, 12.0]
        with self.assertRaisesRegex(BuildingAppearanceError, "must contain height_m"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])
        profile = measured_profile(ids["b-a"])
        profile["height_m"] = float("nan")
        with self.assertRaisesRegex(BuildingAppearanceError, "finite number"):
            build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[profile])

    def test_rejects_modified_catalog_content_hash(self):
        registry, ids = sample_registry()
        catalog = build_building_appearance_catalog(registry, release_id="r1", catalog_key="stl-base", definitions=DEFINITIONS, profiles=[measured_profile(ids["b-a"])])
        catalog["profiles"][0]["height_m"] = 12.8
        with self.assertRaisesRegex(BuildingAppearanceError, "build_id"):
            validate_building_appearance_catalog(catalog, registry)


if __name__ == "__main__":
    unittest.main()
