import gzip
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.estimate_residential_building_attributes import estimate_attributes, run


class ResidentialAttributeEstimateTests(unittest.TestCase):
    def feature(self, feature_id="source:1", occupancy="Single Family Dwelling", area=90):
        return {
            "type": "Feature",
            "id": feature_id,
            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [0.001, 0], [0.001, 0.001], [0, 0.001], [0, 0]]]},
            "properties": {"OCC_CLS": "Residential", "SOURCE": "ORNL", "VAL_METHOD": "Manual", "source_tier": "ornl_manual_2024", "PRIM_OCC": occupancy, "SQMETERS": area},
        }

    def test_estimate_is_deterministic_and_bounded(self):
        feature = self.feature()
        first = estimate_attributes(feature)
        second = estimate_attributes(feature)
        self.assertEqual(first, second)
        self.assertGreaterEqual(first["estimated_height_m"], 3.4)
        self.assertLessEqual(first["estimated_height_m"], 12.0)
        self.assertEqual(first["estimate_status"], "research_only_not_measured")

    def test_multifamily_uses_distinct_low_detail_typology(self):
        result = estimate_attributes(self.feature(occupancy="Multi - Family Dwelling", area=210))
        self.assertEqual(result["estimate_method"], "multifamily_typology_prior")
        self.assertEqual(result["estimated_storeys"], 3)
        self.assertEqual(result["estimated_roof_type"], "flat_or_low_slope")

    def test_legacy_nga_prior_is_lower_confidence(self):
        feature = self.feature("nga:1", "Single Family Dwelling", 90)
        feature["id"] = "fema-usa-structures:nga:1"
        feature["properties"].update({
            "SOURCE": "NGA",
            "VAL_METHOD": "Unverified",
            "source_tier": "legacy_nga_unverified_2012",
        })
        legacy = estimate_attributes(feature)
        modern = estimate_attributes(self.feature("ornl:1", "Single Family Dwelling", 90))
        self.assertLess(legacy["estimate_confidence"], modern["estimate_confidence"])
        self.assertEqual(legacy["estimate_method"], "legacy_nga_unverified_single_family_prior")
        self.assertEqual(legacy["source_tier"], "legacy_nga_unverified_2012")

    def test_rejects_unverified_or_nonresidential_candidates(self):
        feature = self.feature()
        feature["properties"]["VAL_METHOD"] = "Unverified"
        with self.assertRaises(ValueError):
            estimate_attributes(feature)

    def test_run_combines_multiple_source_tiers_without_losing_lineage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ornl_path = root / "ornl.jsonl.gz"
            nga_path = root / "nga.jsonl.gz"
            output = root / "combined.jsonl.gz"
            manifest_path = root / "manifest.json"
            ornl_feature = self.feature("ornl:1")
            nga_feature = self.feature("nga:1")
            nga_feature["id"] = "fema-usa-structures:nga:1"
            nga_feature["properties"].update({
                "SOURCE": "NGA",
                "VAL_METHOD": "Unverified",
                "source_tier": "legacy_nga_unverified_2012",
            })
            for path, item in ((ornl_path, ornl_feature), (nga_path, nga_feature)):
                with gzip.open(path, "wt", encoding="utf-8") as stream:
                    stream.write(json.dumps(item) + "\n")
            result = run([ornl_path, nga_path], output, manifest_path)
            self.assertEqual(result["feature_count"], 2)
            self.assertEqual(result["source_tier_counts"], {
                "legacy_nga_unverified_2012": 1,
                "ornl_manual_2024": 1,
            })

    def test_run_preserves_geometry_and_writes_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.jsonl.gz"
            output = root / "output.jsonl.gz"
            manifest = root / "manifest.json"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(json.dumps(self.feature()) + "\n")
            result = run(source, output, manifest)
            with gzip.open(output, "rt", encoding="utf-8") as stream:
                feature = json.loads(stream.readline())
            self.assertEqual(feature["geometry"]["coordinates"], self.feature()["geometry"]["coordinates"])
            self.assertEqual(result["feature_count"], 1)
            self.assertTrue(manifest.exists())


if __name__ == "__main__":
    unittest.main()
