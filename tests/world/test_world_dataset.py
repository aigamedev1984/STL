from __future__ import annotations

import copy
import unittest

from scripts.world.validate_world_dataset import validate_dataset


def sample_dataset():
    return {
        "type": "STLWorldDataset",
        "schema_version": "1.1.0",
        "coordinate_reference": {
            "horizontal": "EPSG:6344",
            "vertical": None,
            "linear_unit": "metre",
            "axis_order": ["east", "north", "up"],
        },
        "local_origin": {
            "anchor": "Gateway Arch site-level locator (game datum)",
            "anchor_precision_class": "site_level_locator",
            "anchor_source": "Library of Congress HAER MO-40",
            "survey_control": False,
            "status": "unresolved",
            "projected_easting_northing_m": None,
            "elevation_m": None,
            "evidence": [],
        },
        "features": [
            {
                "id": "osm:way:123",
                "kind": "building",
                "geometry": {"type": "Polygon", "coordinates": [[[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0], [0, 0, 0]]]},
                "height": {"metres": None, "method": "unknown", "confidence": "unknown", "review_state": "unreviewed"},
                "provenance": [{"provider": "OpenStreetMap", "dataset": "buildings", "source_id": "way/123", "license": "ODbL-1.0"}],
            }
        ],
    }


class WorldDatasetValidationTests(unittest.TestCase):
    def test_accepts_footprint_with_unknown_height_and_unresolved_origin(self):
        report = validate_dataset(sample_dataset())
        self.assertEqual(report["feature_count"], 1)
        self.assertEqual(report["building_count"], 1)


    def test_accepts_legacy_schema_1_0_origin_contract(self):
        data = sample_dataset()
        data["schema_version"] = "1.0.0"
        origin = data["local_origin"]
        origin["anchor"] = "Gateway Arch ground-level midpoint"
        for key in ("anchor_precision_class", "anchor_source", "survey_control"):
            origin.pop(key, None)
        self.assertEqual(validate_dataset(data)["feature_count"], 1)

    def test_accepts_property_level_provenance_and_confidence(self):
        data = sample_dataset()
        data["features"][0]["provenance"][0].update({
            "property": "/properties/height",
            "confidence": 0.92,
            "update_time": "2026-12-01T00:00:00Z",
        })
        self.assertEqual(validate_dataset(data)["feature_count"], 1)

    def test_rejects_invalid_property_pointer(self):
        data = sample_dataset()
        data["features"][0]["provenance"][0]["property"] = "properties/height"
        with self.assertRaisesRegex(ValueError, "JSON Pointer"):
            validate_dataset(data)

    def test_rejects_source_confidence_outside_unit_interval(self):
        data = sample_dataset()
        data["features"][0]["provenance"][0]["confidence"] = 1.2
        with self.assertRaisesRegex(ValueError, "between 0 and 1"):
            validate_dataset(data)

    def test_rejects_guessed_origin_coordinates(self):
        data = sample_dataset()
        data["local_origin"]["projected_easting_northing_m"] = [743000, 4276000]
        with self.assertRaisesRegex(ValueError, "must not contain guessed"):
            validate_dataset(data)

    def test_accepts_resolved_origin_only_with_evidence(self):
        data = sample_dataset()
        data["local_origin"].update({
            "status": "resolved",
            "projected_easting_northing_m": [743000.0, 4276000.0],
            "elevation_m": 125.0,
            "horizontal_crs": "EPSG:6344",
            "vertical_crs": "EPSG:5703",
            "anchor_transform_accuracy_m": 2.0,
            "anchor_transform_operation": "approved NAD83(2011) to UTM zone 15N operation",
            "anchor_transform_grid_manifest_sha256": "a" * 64,
            "pyproj_version": "3.7.0",
            "evidence": ["https://www.loc.gov/item/mo1124/"],
        })
        self.assertEqual(validate_dataset(data)["feature_count"], 1)

    def test_rejects_origin_that_claims_survey_control(self):
        data = sample_dataset()
        data["local_origin"]["survey_control"] = True
        with self.assertRaisesRegex(ValueError, "not survey control"):
            validate_dataset(data)

    def test_rejects_unknown_or_weak_origin_transform(self):
        data = sample_dataset()
        data["local_origin"].update({
            "status": "resolved",
            "projected_easting_northing_m": [745068.3, 4278870.6],
            "elevation_m": 136.37,
            "horizontal_crs": "EPSG:6344",
            "vertical_crs": "EPSG:5703",
            "anchor_transform_accuracy_m": 6.0,
            "anchor_transform_operation": "approved NAD83(2011) to UTM zone 15N operation",
            "anchor_transform_grid_manifest_sha256": "a" * 64,
            "pyproj_version": "3.7.0",
            "evidence": ["https://www.loc.gov/item/mo1124/"],
        })
        with self.assertRaisesRegex(ValueError, "transform accuracy"):
            validate_dataset(data)

    def test_rejects_duplicate_ids(self):
        data = sample_dataset()
        data["features"].append(copy.deepcopy(data["features"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate feature id"):
            validate_dataset(data)

    def test_rejects_unclosed_polygon(self):
        data = sample_dataset()
        data["features"][0]["geometry"]["coordinates"][0][-1] = [1, 1, 0]
        with self.assertRaisesRegex(ValueError, "must be closed"):
            validate_dataset(data)

    def test_rejects_missing_provenance(self):
        data = sample_dataset()
        data["features"][0]["provenance"] = []
        with self.assertRaisesRegex(ValueError, "at least one source"):
            validate_dataset(data)

    def test_rejects_estimate_claiming_high_confidence(self):
        data = sample_dataset()
        data["features"][0]["height"] = {
            "metres": 12.0, "method": "floor_count_estimate",
            "confidence": "high", "review_state": "accepted",
            "method_version": "floor-model-1",
        }
        with self.assertRaisesRegex(ValueError, "cannot claim"):
            validate_dataset(data)

    def test_accepts_unreviewed_low_confidence_imagery_ml_height(self):
        data = sample_dataset()
        data["features"][0]["height"] = {
            "metres": 9.4, "method": "imagery_ml_estimate",
            "confidence": "low", "review_state": "unreviewed",
            "method_version": "microsoft-global-ml-footprints-2026-11-12",
        }
        self.assertEqual(validate_dataset(data)["building_count"], 1)

    def test_rejects_imagery_ml_height_promoted_without_independent_review(self):
        data = sample_dataset()
        data["features"][0]["height"] = {
            "metres": 9.4, "method": "imagery_ml_estimate",
            "confidence": "medium", "review_state": "accepted",
            "method_version": "microsoft-global-ml-footprints-2026-11-12",
        }
        with self.assertRaisesRegex(ValueError, "low or unknown confidence"):
            validate_dataset(data)
        data["features"][0]["height"]["confidence"] = "low"
        with self.assertRaisesRegex(ValueError, "must remain unreviewed"):
            validate_dataset(data)

    def test_rejects_non_finite_coordinates(self):
        data = sample_dataset()
        data["features"][0]["geometry"]["coordinates"][0][1][0] = float("nan")
        with self.assertRaisesRegex(ValueError, "finite number"):
            validate_dataset(data)


if __name__ == "__main__":
    unittest.main()
