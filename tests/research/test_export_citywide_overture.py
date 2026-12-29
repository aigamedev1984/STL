import math
import unittest
from unittest.mock import patch

from pyproj import CRS
from shapely import wkb
from shapely.geometry import Polygon

from scripts.research.export_citywide_overture import (
    CitywideExportError,
    _canonical_json,
    build_feature_record,
    classify_projected_geometry,
    prepare_extract_aoi,
    schema_versions_from_batch,
)


class CitywideOvertureExportTests(unittest.TestCase):
    def setUp(self):
        self.city = Polygon([
            (0, 0), (100, 0), (100, 100), (0, 100), (0, 0)
        ])
        self.context = self.city.buffer(25)

    @patch(
        "scripts.research.export_citywide_overture.census_city_geometry",
        return_value=(
            Polygon([
                (-90.30, 38.50), (-90.10, 38.50), (-90.10, 38.70),
                (-90.30, 38.70), (-90.30, 38.50),
            ]),
            CRS.from_epsg(4269),
            "https://example.test/tl_2026_us_county.zip",
        ),
    )
    def test_source_projection_uses_strict_epsg6344_operations(self, _mock_boundary):
        aoi = prepare_extract_aoi(2026, 1500.0)
        self.assertEqual(aoi["clip_crs"], "EPSG:6344")
        self.assertEqual(aoi["analysis_crs"], "EPSG:6344")
        self.assertEqual(aoi["boundary_transform_accuracy_m"], 0.2)
        self.assertEqual(aoi["source_transform_accuracy_m"], 2.0)
        self.assertEqual(aoi["query_bbox_transform_accuracy_m"], 2.0)
        x, y = aoi["source_transformer"].transform(-90.2, 38.6, errcheck=True)
        self.assertTrue(math.isfinite(x))
        self.assertTrue(math.isfinite(y))

    def test_classifies_inside_crossing_context_and_outside_features(self):
        inside = Polygon([(20, 20), (30, 20), (30, 30), (20, 30), (20, 20)])
        crossing = Polygon([(95, 20), (105, 20), (105, 30), (95, 30), (95, 20)])
        context = Polygon([(110, 20), (115, 20), (115, 30), (110, 30), (110, 20)])
        outside = Polygon([(130, 20), (140, 20), (140, 30), (130, 30), (130, 20)])

        self.assertEqual(classify_projected_geometry(inside, self.city, self.context), "inside")
        self.assertEqual(classify_projected_geometry(crossing, self.city, self.context), "crosses")
        self.assertEqual(classify_projected_geometry(context, self.city, self.context), "context")
        self.assertIsNone(classify_projected_geometry(outside, self.city, self.context))

    def test_invalid_geometry_is_quarantinable_not_repaired(self):
        invalid = Polygon([(0, 0), (10, 10), (0, 10), (10, 0), (0, 0)])
        with self.assertRaisesRegex(CitywideExportError, "invalid source geometry"):
            classify_projected_geometry(invalid, self.city, self.context)

    def test_feature_record_preserves_property_level_provenance_and_parent_link(self):
        polygon = Polygon([
            (-90.2, 38.6), (-90.19, 38.6), (-90.19, 38.61),
            (-90.2, 38.61), (-90.2, 38.6),
        ])
        feature = build_feature_record(
            {
                "id": "part-123",
                "building_id": "parent-456",
                "height": 44.0,
                "num_floors": 12,
                "geometry": polygon,
                "sources": [
                    {
                        "dataset": "OpenStreetMap",
                        "property": "/properties/height",
                        "record_id": "way/123",
                        "update_time": "2026-12-01T00:00:00Z",
                        "confidence": 0.93,
                    }
                ],
            },
            "building_part",
            "inside",
            "2026-12-16.0",
            "v2.1.0",
            boundary_relation_uncertainty_m=2.0,
        )
        self.assertEqual(feature["id"], "overture:building_part:part-123")
        self.assertEqual(feature["properties"]["building_id"], "parent-456")
        self.assertEqual(feature["properties"]["height_m"], 44.0)
        self.assertEqual(
            feature["properties"]["sources"][0]["property"],
            "/properties/height",
        )
        self.assertEqual(feature["properties"]["sources"][0]["confidence"], 0.93)
        self.assertEqual(feature["properties"]["boundary_relation"], "inside")
        self.assertEqual(feature["properties"]["boundary_relation_uncertainty_m"], 2.0)

    def test_overture_wkb_geometry_is_decoded_for_export(self):
        polygon = Polygon([
            (-90.2, 38.6), (-90.19, 38.6), (-90.19, 38.61),
            (-90.2, 38.61), (-90.2, 38.6),
        ])
        feature = build_feature_record(
            {"id": "wkb-1", "geometry": wkb.dumps(polygon), "sources": []},
            "building",
            "inside",
            "2026-12-16.0",
            "v2.1.0",
        )
        self.assertEqual(feature["geometry"]["type"], "Polygon")
        self.assertEqual(
            feature["geometry"]["coordinates"][0][0],
            (-90.2, 38.6),
        )

    def test_parent_and_part_identifiers_are_namespaced(self):
        polygon = Polygon([
            (0, 0), (1, 0), (1, 1), (0, 1), (0, 0)
        ])
        base = {"id": "same-id", "geometry": polygon, "sources": []}
        parent = build_feature_record(base, "building", "inside", "r", "s")
        part = build_feature_record(base, "building_part", "inside", "r", "s")
        self.assertNotEqual(parent["id"], part["id"])

    def test_schema_versions_are_read_from_arrow_metadata(self):
        class FakeSchema:
            metadata = {
                b"schema_versions": b'{"overture-schema":"2.1.0","overture-schema-cli":"2.1.0"}'
            }

        class FakeBatch:
            schema = FakeSchema()

        self.assertEqual(
            schema_versions_from_batch(FakeBatch()),
            {"overture-schema": "2.1.0", "overture-schema-cli": "2.1.0"},
        )

    def test_canonical_json_is_deterministic_and_rejects_nan(self):
        self.assertEqual(
            _canonical_json({"b": 2, "a": 1}),
            _canonical_json({"a": 1, "b": 2}),
        )
        with self.assertRaises(ValueError):
            _canonical_json({"invalid": math.nan})


if __name__ == "__main__":
    unittest.main()
