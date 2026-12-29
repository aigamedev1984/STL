import importlib.util
import math
import unittest
from unittest.mock import patch

from scripts.research.inspect_citywide_overture import (
    FeatureAccumulator,
    build_city_aoi,
)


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
            "sources": [
                {"property": "", "dataset": "OpenStreetMap"},
                {"property": "", "dataset": "Microsoft ML Buildings"},
            ],
        })
        result = acc.summary()
        self.assertEqual(result["feature_count"], 1)
        self.assertEqual(result["height_attribute"]["coverage_percent"], 100.0)
        self.assertEqual(result["height_attribute"]["metres"]["median"], 12.5)
        self.assertEqual(result["floor_attribute"]["floors"]["median"], 4.0)
        self.assertEqual(result["height_attribute"]["source_dataset_record_counts"]["OpenStreetMap"], 1)
        self.assertEqual(result["height_attribute"]["source_dataset_record_counts"]["Microsoft ML Buildings"], 1)
        self.assertEqual(result["source_dataset_record_counts"]["OpenStreetMap"], 1)
        self.assertEqual(result["source_dataset_record_counts"]["Microsoft ML Buildings"], 1)

    def test_property_specific_height_source_overrides_feature_wide_source(self):
        acc = FeatureAccumulator("building")
        acc.add({
            "id": "b-2",
            "height": 42.0,
            "num_floors": 12,
            "geometry": {"type": "Polygon", "coordinates": []},
            "sources": [
                {"property": "", "dataset": "Microsoft ML Buildings", "confidence": 0.81},
                {"property": "/properties/height", "dataset": "OpenStreetMap"},
                {"property": "/geometry", "dataset": "Microsoft ML Buildings"},
            ],
        })
        result = acc.summary()
        self.assertEqual(
            result["height_attribute"]["source_dataset_record_counts"],
            {"OpenStreetMap": 1},
        )
        self.assertEqual(
            result["floor_attribute"]["source_dataset_record_counts"],
            {"Microsoft ML Buildings": 1},
        )
        self.assertEqual(
            result["geometry_source_dataset_record_counts"],
            {"Microsoft ML Buildings": 1},
        )


    def test_feature_wide_source_and_ml_confidence_apply_to_height(self):
        acc = FeatureAccumulator("building")
        acc.add({
            "id": "b-3",
            "height": 18.0,
            "geometry": {"type": "Polygon", "coordinates": []},
            "sources": [
                {"property": "", "dataset": "Microsoft ML Buildings", "confidence": 0.81},
            ],
        })
        height = acc.summary()["height_attribute"]
        self.assertEqual(height["source_dataset_record_counts"], {"Microsoft ML Buildings": 1})
        self.assertEqual(height["source_record_confidence_by_dataset"]["Microsoft ML Buildings"]["median"], 0.81)

    def test_building_part_summary_tracks_parent_ids_without_retaining_records(self):
        acc = FeatureAccumulator("building_part")
        acc.add({"id": "part-1", "building_id": "parent-1", "geometry": None})
        self.assertEqual(acc.part_parent_ids, {"parent-1"})
        self.assertEqual(acc.summary()["geometry_count"], 0)


    def test_invalid_or_missing_heights_are_not_counted(self):
        acc = FeatureAccumulator("building")
        for value in (None, 0, -2, float("nan"), "12"):
            acc.add({"id": f"b-{acc.count}", "height": value})
        self.assertEqual(acc.summary()["height_attribute"]["count"], 0)


@unittest.skipUnless(
    importlib.util.find_spec("pyproj") and importlib.util.find_spec("shapely"),
    "pyproj and Shapely are required for Census AOI projection tests",
)
class CitywideAoiProjectionTests(unittest.TestCase):
    def test_city_aoi_buffer_produces_finite_wgs84_bounds(self):
        from pyproj import CRS
        from shapely.geometry import Polygon

        boundary = Polygon([
            (-90.30, 38.50), (-90.10, 38.50), (-90.10, 38.70),
            (-90.30, 38.70), (-90.30, 38.50),
        ])
        with patch(
            "scripts.research.inspect_citywide_overture.census_city_geometry",
            return_value=(
                boundary,
                CRS.from_epsg(4269),
                "https://example.test/tl_2026_us_county.zip",
            ),
        ):
            aoi = build_city_aoi(2026, 1500.0)
        self.assertEqual(aoi["properties"]["census_geoid"], "29510")
        self.assertEqual(aoi["properties"]["buffer_crs"], "EPSG:6344")
        self.assertEqual(aoi["properties"]["production_project_crs"], "EPSG:6344")
        self.assertEqual(aoi["properties"]["boundary_transform_accuracy_m"], 0.2)
        self.assertEqual(aoi["properties"]["bbox_transform_accuracy_m"], 2.0)
        self.assertEqual(aoi["properties"]["query_buffer_extra_m"], 2.0)
        self.assertTrue(all(math.isfinite(value) for value in aoi["bbox_wgs84"]))
        self.assertLess(aoi["bbox_wgs84"][0], -90.30)
        self.assertGreater(aoi["bbox_wgs84"][2], -90.10)

    def test_city_aoi_rejects_unreasonable_context_margin(self):
        with self.assertRaisesRegex(ValueError, "context margin"):
            build_city_aoi(2026, 20000.0)


if __name__ == "__main__":
    unittest.main()
