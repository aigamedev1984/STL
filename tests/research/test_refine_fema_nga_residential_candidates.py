import gzip
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.refine_fema_nga_residential_candidates import refine_candidates, run


def polygon_feature(feature_id, x, properties, width=0.0001):
    return {
        "type": "Feature",
        "id": feature_id,
        "geometry": {"type": "Polygon", "coordinates": [[[x, 0], [x + width, 0], [x + width, 0.0001], [x, 0.0001], [x, 0]]]},
        "properties": properties,
    }


class LegacyNGAResidentialCandidateTests(unittest.TestCase):
    def test_retains_only_city_nga_unverified_residential_gap_features(self):
        fema = [
            polygon_feature("nga-gap", -90.2, {
                "UUID": "nga-gap", "CENSUSCODE": "29510100100", "SOURCE": "NGA",
                "VAL_METHOD": "Unverified", "OCC_CLS": "Residential",
                "PRIM_OCC": "Single Family Dwelling", "LONGITUDE": -90.2,
                "LATITUDE": 0.00005, "IMAGE_DATE": "2012-11-09",
            }),
            polygon_feature("county", -90.1, {
                "UUID": "county", "CENSUSCODE": "29189100100", "SOURCE": "NGA",
                "VAL_METHOD": "Unverified", "OCC_CLS": "Residential",
                "LONGITUDE": -90.1, "LATITUDE": 0.00005,
            }),
            polygon_feature("ornl", -90.0, {
                "UUID": "ornl", "CENSUSCODE": "29510100100", "SOURCE": "ORNL",
                "VAL_METHOD": "Manual", "OCC_CLS": "Residential",
                "LONGITUDE": -90.0, "LATITUDE": 0.00005,
            }),
        ]
        microsoft = [polygon_feature("ms-neighbor", -90.199847, {})]
        osm = []
        ornl_candidates = []
        retained, summary = refine_candidates(fema, microsoft, osm, ornl_candidates)
        self.assertEqual(len(retained), 1)
        self.assertEqual(retained[0]["properties"]["source_tier"], "legacy_nga_unverified_2012")
        self.assertEqual(retained[0]["properties"]["gap_review_class"], "gap_candidate_5_to_10m")
        self.assertEqual(summary["retained_candidate_count"], 1)

    def test_excludes_candidates_overlapping_modern_building_geometry(self):
        fema = [polygon_feature("nga-overlap", -90.2, {
            "UUID": "nga-overlap", "CENSUSCODE": "29510100100", "SOURCE": "NGA",
            "VAL_METHOD": "Unverified", "OCC_CLS": "Residential",
            "PRIM_OCC": "Single Family Dwelling", "LONGITUDE": -90.199775, "LATITUDE": 0.00005, "IMAGE_DATE": "2012-11-09",
        }, width=0.00045)]
        microsoft = [polygon_feature("ms-same", -90.19989, {}, width=0.00045)]
        retained, summary = refine_candidates(fema, microsoft, [], [])
        self.assertEqual(retained, [])
        self.assertEqual(summary["centroid_prefilter_candidate_count"], 1)
        self.assertGreaterEqual(summary["classification_counts"]["strong_duplicate"], 1)

    def test_excludes_centroid_matches_within_ten_metres(self):
        fema = [polygon_feature("nga-near", -90.2, {
            "UUID": "nga-near", "CENSUSCODE": "29510100100", "SOURCE": "NGA",
            "VAL_METHOD": "Unverified", "OCC_CLS": "Residential",
            "PRIM_OCC": "Single Family Dwelling", "LONGITUDE": -90.2,
            "LATITUDE": 0.00005, "IMAGE_DATE": "2012-11-09",
        })]
        microsoft = [polygon_feature("ms-near", -90.2, {})]
        retained, summary = refine_candidates(fema, microsoft, [], [])
        self.assertEqual(retained, [])
        self.assertEqual(summary["centroid_prefilter_candidate_count"], 0)

    def test_writes_manifest_and_compressed_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / name for name in ("fema.gz", "microsoft.gz", "osm.gz", "ornl.gz")]
            records = [
                [polygon_feature("nga", -90.2, {
                    "UUID": "nga", "CENSUSCODE": "29510100100", "SOURCE": "NGA",
                    "VAL_METHOD": "Unverified", "OCC_CLS": "Residential",
                    "PRIM_OCC": "Single Family Dwelling", "LONGITUDE": -90.2,
                    "LATITUDE": 0.00005, "IMAGE_DATE": "2012-11-09",
                })],
                [polygon_feature("ms", -90.1998, {})],
                [],
                [],
            ]
            for path, rows in zip(paths, records):
                with gzip.open(path, "wt", encoding="utf-8") as stream:
                    for row in rows:
                        stream.write(json.dumps(row) + "\n")
            manifest = run(*paths, root / "out")
            self.assertEqual(manifest["candidate_asset"]["feature_count"], 1)
            self.assertTrue((root / "out" / "manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
