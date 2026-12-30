import tempfile
import unittest
from pathlib import Path

from scripts.world.compile_citywide_residential_estimate_tiles import (
    ResidentialEstimateTileError,
    compile_tiles,
    validate_package,
    _read_verified_features,
)


def feature(feature_id="fema-usa-structures:test-1", longitude=-90.1848, latitude=38.6244):
    return {
        "type": "Feature",
        "id": feature_id,
        "geometry": {
            "type": "Polygon",
            "coordinates": [[
                [longitude, latitude],
                [longitude + 0.0001, latitude],
                [longitude + 0.0001, latitude + 0.0001],
                [longitude, latitude + 0.0001],
                [longitude, latitude],
            ]],
        },
        "properties": {
            "OCC_CLS": "Residential",
            "SOURCE": "ORNL",
            "source_tier": "ornl_manual_2024",
            "VAL_METHOD": "Manual",
            "source_license": "U.S. Government Works (Data.gov catalog)",
            "source_feature_id": feature_id.split(":")[-1],
            "source_provider": "FEMA / Oak Ridge National Laboratory USA Structures",
            "source_release": "2025-09-13",
            "IMAGE_DATE": "2024-10-09",
            "PRIM_OCC": "Single Family Dwelling",
            "gap_review_class": "gap_candidate_over_10m",
            "nearest_existing_footprint_distance_m": 12.5,
            "estimated_height_m": 5.4,
            "estimated_storeys": 1,
            "estimated_roof_type": "gable_or_hip",
            "estimated_roof_pitch_degrees": 25.0,
            "estimate_method": "single_family_typology_prior",
            "estimate_confidence": 0.48,
            "estimate_model_version": "residential-typology-priors-1.0.0",
            "estimate_status": "research_only_not_measured",
        },
    }


class CitywideResidentialEstimateTileTests(unittest.TestCase):
    def test_verified_input_requires_matching_odbl_manifest(self):
        import gzip
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "estimates.geojsonl.gz"
            manifest = root / "manifest.json"
            with gzip.open(source, "wt", encoding="utf-8") as stream:
                stream.write(json.dumps(feature()) + "\n")
            manifest.write_text(json.dumps({
                "package_type": "STLResidentialEstimatedAttributes",
                "status": "research_only_not_measured_or_runtime_approved",
                "license": "ODbL-1.0",
                "output": source.name,
                "output_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "feature_count": 1,
            }))
            self.assertEqual(len(_read_verified_features(source, manifest)), 1)
            manifest_data = json.loads(manifest.read_text())
            manifest_data["license"] = "CDLA-Permissive-2.0"
            manifest.write_text(json.dumps(manifest_data))
            with self.assertRaises(ResidentialEstimateTileError):
                _read_verified_features(source, manifest)

    def test_compiles_separate_license_tracked_geometry_and_semantic_tiles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = compile_tiles([feature()], root)
            report = validate_package(root)
            self.assertEqual(manifest["source"]["license"], "ODbL-1.0")
            self.assertEqual(manifest["summary"]["feature_count"], 1)
            self.assertEqual(report["feature_count"], 1)
            self.assertEqual(report["license"], "ODbL-1.0")
            self.assertTrue((root / "residential-estimate-tile-index.json").exists())

    def test_infers_source_tier_for_older_ornl_estimate_sidecars(self):
        item = feature()
        item["properties"].pop("source_tier")
        item["properties"].pop("source_validation_method", None)
        with tempfile.TemporaryDirectory() as directory:
            manifest = compile_tiles([item], Path(directory))
            self.assertEqual(manifest["summary"]["source_tier_counts"], {"ornl_manual_2024": 1})

    def test_compiles_legacy_nga_candidate_with_lower_confidence_provenance(self):
        item = feature()
        item["properties"].update({
            "SOURCE": "NGA",
            "source_tier": "legacy_nga_unverified_2012",
            "VAL_METHOD": "Unverified",
            "source_validation_method": "Unverified",
            "estimate_confidence": 0.264,
            "estimate_method": "legacy_nga_unverified_single_family_prior",
        })
        with tempfile.TemporaryDirectory() as directory:
            manifest = compile_tiles([item], Path(directory))
            report = validate_package(Path(directory))
            self.assertEqual(report["feature_count"], 1)
            self.assertEqual(manifest["summary"]["source_tier_counts"], {"legacy_nga_unverified_2012": 1})

    def test_rejects_source_feature_without_manual_residential_validation(self):
        item = feature()
        item["properties"]["VAL_METHOD"] = "Unverified"
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ResidentialEstimateTileError):
                compile_tiles([item], Path(directory))

    def test_rejects_height_outside_residential_prior_range(self):
        item = feature()
        item["properties"]["estimated_height_m"] = 18.0
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ResidentialEstimateTileError):
                compile_tiles([item], Path(directory))

    def test_rejects_duplicate_source_id(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ResidentialEstimateTileError):
                compile_tiles([feature(), feature()], Path(directory))


if __name__ == "__main__":
    unittest.main()
