import unittest

from scripts.research.inspect_citywide_overture import FeatureAccumulator


class CitywideOvertureAccumulatorTests(unittest.TestCase):
    def test_building_summary_preserves_height_floor_and_source_counts(self):
        acc = FeatureAccumulator("building")
        acc.add({
            "id": "b-1",
            "geometry": {"type": "Polygon", "coordinates": []},
            "bbox": {"xmin": 0, "ymin": 0, "xmax": 1, "ymax": 1},
            "height": 12.5,
            "num_floors": 4,
            "roof_height": 11.0,
            "subtype": "residential",
            "class": "building",
            "roof_shape": "gabled",
            "sources": [{"dataset": "OpenStreetMap"}, {"dataset": "Microsoft ML Buildings"}],
        })
        result = acc.summary()
        self.assertEqual(result["feature_count"], 1)
        self.assertEqual(result["explicit_height"]["coverage_percent"], 100.0)
        self.assertEqual(result["explicit_height"]["metres"]["median"], 12.5)
        self.assertEqual(result["explicit_floors"]["floors"]["median"], 4.0)
        self.assertEqual(result["source_dataset_record_counts"]["OpenStreetMap"], 1)
        self.assertEqual(result["source_dataset_record_counts"]["Microsoft ML Buildings"], 1)

    def test_building_part_summary_tracks_parent_ids_without_retaining_records(self):
        acc = FeatureAccumulator("building_part")
        acc.add({"id": "part-1", "building_id": "parent-1", "geometry": None})
        self.assertEqual(acc.part_parent_ids, {"parent-1"})
        self.assertEqual(acc.summary()["geometry_count"], 0)

    def test_invalid_or_missing_heights_are_not_counted(self):
        acc = FeatureAccumulator("building")
        for value in (None, 0, -2, float("nan"), "12"):
            acc.add({"id": f"b-{acc.count}", "height": value})
        self.assertEqual(acc.summary()["explicit_height"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
