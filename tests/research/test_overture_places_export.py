import tempfile
import unittest
from pathlib import Path

from shapely.geometry import Point

from scripts.research.export_citywide_overture_places import (
    _clean_place,
    _copy_required_licenses,
    _source_license,
)


class OverturePlacesExportTests(unittest.TestCase):
    def setUp(self):
        self.aoi = Point(0, 0).buffer(1)

    def record(self, **overrides):
        record = {
            "id": "gers:place:123",
            "geometry": Point(0.25, 0.25),
            "names": {"primary": "Example Market"},
            "basic_category": "grocery_store",
            "taxonomy": {
                "primary": "grocery_store",
                "hierarchy": ["shopping", "food_and_beverage_store", "grocery_store"],
                "alternates": [],
            },
            "operating_status": "open",
            "confidence": 0.98,
            "addresses": [{"freeform": "100 Example St", "locality": "St. Louis", "country": "US"}],
            "brand": {"names": {"primary": "Example"}},
            "sources": [{"dataset": "Meta", "record_id": "meta-1", "property": "/categories"}],
            "phones": ["555-0100"],
            "emails": ["private@example.test"],
        }
        record.update(overrides)
        return record

    def test_provider_license_mapping_is_explicit_and_fail_closed(self):
        self.assertEqual(_source_license("Foursquare"), "Apache-2.0")
        self.assertEqual(_source_license("AllThePlaces"), "CC0-1.0")
        self.assertEqual(_source_license("Meta"), "CDLA-Permissive-2.0")
        self.assertIsNone(_source_license("Unlisted Provider"))

    def test_exports_taxonomy_operating_status_and_provenance(self):
        clean, reason = _clean_place(self.record(), self.aoi)
        self.assertIsNone(reason)
        self.assertEqual(clean["id"], "gers:place:123")
        self.assertEqual(clean["basic_category"], "grocery_store")
        self.assertEqual(clean["taxonomy"]["hierarchy"][-1], "grocery_store")
        self.assertEqual(clean["operating_status"], "open")
        self.assertEqual(clean["sources"][0]["license"], "CDLA-Permissive-2.0")
        self.assertEqual(clean["addresses"][0]["freeform"], "100 Example St")
        self.assertNotIn("phones", clean)
        self.assertNotIn("emails", clean)

    def test_overture_source_labels_require_and_use_declared_license(self):
        record = self.record(sources=[
            {"dataset": "Overture", "license": "CDLA-Permissive-2.0", "record_id": "overture-1"},
            {"dataset": "Overture-signals", "license": "CDLA-Permissive-2.0", "record_id": "signal-1"},
            {"dataset": "Meta", "record_id": "meta-1"},
        ])
        clean, reason = _clean_place(record, self.aoi)
        self.assertIsNone(reason)
        self.assertEqual(
            {source["license"] for source in clean["sources"]},
            {"CDLA-Permissive-2.0"},
        )
        record["sources"] = [{"dataset": "Overture", "record_id": "overture-only"}]
        clean, reason = _clean_place(record, self.aoi)
        self.assertIsNone(clean)
        self.assertEqual(reason, "unverified_source_license")

    def test_unknown_source_license_is_quarantined(self):
        record = self.record(sources=[{"dataset": "UnknownVendor", "record_id": "x"}])
        clean, reason = _clean_place(record, self.aoi)
        self.assertIsNone(clean)
        self.assertEqual(reason, "unverified_source_license")

    def test_outside_context_and_invalid_confidence_are_rejected(self):
        clean, reason = _clean_place(self.record(geometry=Point(2, 2)), self.aoi)
        self.assertIsNone(clean)
        self.assertEqual(reason, "outside_city_context")
        clean, reason = _clean_place(self.record(confidence=1.5), self.aoi)
        self.assertIsNone(clean)
        self.assertEqual(reason, "invalid_confidence")

    def test_foursquare_records_package_required_apache_license_and_notice(self):
        records = [{
            "sources": [{"license": "Apache-2.0"}],
        }]
        with tempfile.TemporaryDirectory() as directory:
            assets = _copy_required_licenses(Path(directory), records)
            self.assertEqual(set(assets), {"APACHE-2.0.txt", "Foursquare-OS-Places-NOTICE.txt"})
            for asset in assets.values():
                path = Path(directory) / asset["file"]
                self.assertEqual(path.stat().st_size, asset["bytes"])
            notice = (Path(directory) / assets["Foursquare-OS-Places-NOTICE.txt"]["file"]).read_text()
            self.assertIn("© 2026 Foursquare Labs, Inc.", notice)
            self.assertIn("NOTICE OF CHANGES", notice)

    def test_non_foursquare_records_do_not_add_unneeded_apache_files(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(_copy_required_licenses(Path(directory), [{"sources": [{"license": "CDLA-Permissive-2.0"}]}]), {})

    def test_nonpoint_geometry_is_rejected(self):
        clean, reason = _clean_place(
            self.record(geometry={"type": "LineString", "coordinates": [[0, 0], [1, 1]]}),
            self.aoi,
        )
        self.assertIsNone(clean)
        self.assertEqual(reason, "invalid_or_nonpoint_geometry")


if __name__ == "__main__":
    unittest.main()
