import unittest

from scripts.research.inspect_nsi_nearby_structures import summarize_nearby_features


class NSINearbySummaryTests(unittest.TestCase):
    def test_summarizes_nearby_public_attributes_without_coordinates(self):
        features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [-90.294425, 38.616345]},
                "properties": {
                    "ftprntsrc": "NGA",
                    "ftprntid": "MO_123",
                    "num_story": 1,
                    "bldheight": 4.2,
                    "ftprntsqft": 980,
                    "occtype": "RES1-1SWB",
                },
            }
        ]
        result = summarize_nearby_features(features, -90.294425, 38.616345)
        self.assertEqual(result["nearby_record_count"], 1)
        self.assertEqual(result["nearby_unique_footprint_count"], 1)
        self.assertEqual(result["nearest_structures"][0]["footprint_source"], "NGA")
        self.assertNotIn("latitude", result["nearest_structures"][0])
        self.assertNotIn("longitude", result["nearest_structures"][0])

    def test_excludes_points_outside_radius(self):
        features = [{
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [-90.0, 38.0]},
            "properties": {"ftprntsrc": "Bing"},
        }]
        result = summarize_nearby_features(features, -90.294425, 38.616345, radius_m=50)
        self.assertEqual(result["nearby_record_count"], 0)

    def test_deduplicates_multiple_records_sharing_footprint_id(self):
        features = []
        for n in range(2):
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [-90.294425, 38.616345]},
                "properties": {"ftprntid": "shared", "num_story": n + 1},
            })
        result = summarize_nearby_features(features, -90.294425, 38.616345)
        self.assertEqual(result["nearby_record_count"], 2)
        self.assertEqual(result["nearby_unique_footprint_count"], 1)


if __name__ == "__main__":
    unittest.main()
