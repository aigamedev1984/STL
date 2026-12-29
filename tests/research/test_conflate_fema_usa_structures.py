import unittest
from shapely.geometry import Polygon, mapping

from scripts.research.conflate_fema_usa_structures import build_candidates


def feature(identifier, lon, lat, properties):
    ring = [
        [lon - 0.00003, lat - 0.00002],
        [lon + 0.00003, lat - 0.00002],
        [lon + 0.00003, lat + 0.00002],
        [lon - 0.00003, lat + 0.00002],
        [lon - 0.00003, lat - 0.00002],
    ]
    return {
        "type": "Feature",
        "id": identifier,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": properties,
    }


class FemaConflationTests(unittest.TestCase):
    def test_keeps_only_manual_residential_candidates_absent_from_both_sources(self):
        center = (-90.30, 38.62)
        fema = [
            feature("new-manual", center[0], center[1], {
                "UUID": "new-manual", "SOURCE": "ORNL", "OCC_CLS": "Residential",
                "VAL_METHOD": "Manual", "IMAGE_DATE": "2024-10-09", "SQFEET": 900,
            }),
            feature("microsoft-duplicate", center[0] + 0.001, center[1], {
                "UUID": "microsoft-duplicate", "SOURCE": "ORNL", "OCC_CLS": "Residential",
                "VAL_METHOD": "Manual", "IMAGE_DATE": "2024-10-09", "SQFEET": 900,
            }),
            feature("osm-duplicate", center[0] + 0.002, center[1], {
                "UUID": "osm-duplicate", "SOURCE": "ORNL", "OCC_CLS": "Residential",
                "VAL_METHOD": "Manual", "IMAGE_DATE": "2024-10-09", "SQFEET": 900,
            }),
            feature("unverified", center[0] + 0.003, center[1], {
                "UUID": "unverified", "SOURCE": "NGA", "OCC_CLS": "Residential",
                "VAL_METHOD": "Unverified", "IMAGE_DATE": "2012-11-09", "SQFEET": 900,
            }),
            feature("automated", center[0] + 0.004, center[1], {
                "UUID": "automated", "SOURCE": "ORNL", "OCC_CLS": "Residential",
                "VAL_METHOD": "Automated", "IMAGE_DATE": "2017-05-14", "SQFEET": 900,
            }),
            feature("commercial", center[0] + 0.005, center[1], {
                "UUID": "commercial", "SOURCE": "ORNL", "OCC_CLS": "Commercial",
                "VAL_METHOD": "Manual", "IMAGE_DATE": "2024-10-09", "SQFEET": 900,
            }),
            {
                "type": "Feature", "id": "invalid-source",
                "geometry": {"type": "Polygon", "coordinates": [[
                    [-90.30, 38.62], [-90.2999, 38.6201], [-90.30, 38.6201],
                    [-90.2999, 38.62], [-90.30, 38.62],
                ]]},
                "properties": {
                    "UUID": "invalid-source", "SOURCE": "ORNL", "OCC_CLS": "Residential",
                    "VAL_METHOD": "Manual", "IMAGE_DATE": "2024-10-09", "SQFEET": 900,
                },
            },
        ]
        microsoft = [
            feature("ms", center[0] + 0.001, center[1], {"source_provider": "Microsoft"})
        ]
        osm = [
            feature("osm", center[0] + 0.002, center[1], {"tags": {"building": "yes"}})
        ]
        candidates, summary = build_candidates(fema, microsoft, osm, 3.0)
        self.assertEqual([item["id"] for item in candidates], ["fema-usa-structures:new-manual"])
        self.assertEqual(summary["eligible_ornl_manual_residential_count"], 4)
        self.assertEqual(summary["invalid_eligible_geometry_count"], 1)
        self.assertEqual(summary["invalid_eligible_geometry_ids"], ["invalid-source"])
        self.assertEqual(summary["candidate_feature_count"], 1)
        self.assertEqual(candidates[0]["properties"]["source_validation_method"], "Manual")
        self.assertEqual(candidates[0]["properties"]["source_license"], "U.S. Government Works (Data.gov catalog)")

    def test_rejects_unreasonable_centroid_match_distance(self):
        with self.assertRaises(ValueError):
            build_candidates([], [], [], 100)


if __name__ == "__main__":
    unittest.main()
