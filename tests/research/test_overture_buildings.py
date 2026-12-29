import unittest

from scripts.research.inspect_overture_buildings import numeric_stats, serialize_geometry, summarize_records


class OvertureBuildingSummaryTests(unittest.TestCase):
    def test_numeric_stats_returns_interpolated_percentiles(self):
        stats = numeric_stats([1.0, 2.0, 3.0, 4.0, 5.0])
        self.assertEqual(stats["count"], 5)
        self.assertEqual(stats["minimum"], 1.0)
        self.assertEqual(stats["median"], 3.0)
        self.assertAlmostEqual(stats["p95"], 4.8)
        self.assertEqual(stats["maximum"], 5.0)

    def test_serialize_geometry_supports_geojson_and_wkb(self):
        geojson = {"type": "Polygon", "coordinates": [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 0.0]]]}
        self.assertEqual(serialize_geometry(geojson), {"format": "geojson", "data": geojson})
        self.assertEqual(serialize_geometry(b"wkb"), {"format": "wkb_hex", "data": "776b62"})
        self.assertEqual(serialize_geometry(memoryview(b"wkb")), {"format": "wkb_hex", "data": "776b62"})
        self.assertIsNone(serialize_geometry(None))

    def test_summarizes_height_roof_and_source_coverage(self):
        records = [
            {
                "id": "b1",
                "height": 10.0,
                "num_floors": 3,
                "roof_shape": "flat",
                "roof_height": 1.0,
                "has_parts": True,
                "is_underground": False,
                "geometry": b"wkb",
                "bbox": {"xmin": -90.1, "ymin": 38.6, "xmax": -90.0, "ymax": 38.7},
                "sources": [
                    {"dataset": "OpenStreetMap", "property": "/properties/height", "record_id": "w100", "update_time": "2026-12-01T00:00:00Z"}
                ],
            },
            {
                "id": "b2",
                "height": None,
                "num_floors": 2,
                "roof_shape": None,
                "roof_height": None,
                "has_parts": False,
                "is_underground": False,
                "geometry": b"wkb",
                "bbox": None,
                "sources": [
                    {"dataset": "Microsoft Building Footprints", "record_id": "m200"}
                ],
            },
            {
                "id": "b3",
                "height": 20.0,
                "num_floors": None,
                "roof_shape": "gabled",
                "roof_height": 2.0,
                "has_parts": False,
                "is_underground": True,
                "geometry": None,
                "bbox": None,
                "sources": [],
            },
        ]
        summary = summarize_records(records, "building", ["id", "geometry", "height"])
        self.assertEqual(summary["featureCount"], 3)
        self.assertEqual(summary["geometryPresentCount"], 2)
        self.assertEqual(summary["featureAudit"][0]["geometry"], {"format": "wkb_hex", "data": "776b62"})
        self.assertEqual(summary["featureAudit"][0]["sources"][0]["property"], "/properties/height")
        self.assertEqual(summary["bboxPresentCount"], 1)
        self.assertEqual(summary["height"]["presentCount"], 2)
        self.assertAlmostEqual(summary["height"]["coveragePercent"], 66.667)
        self.assertAlmostEqual(summary["height"]["statisticsMeters"]["mean"], 15.0)
        self.assertEqual(summary["numFloors"]["presentCount"], 2)
        self.assertEqual(summary["roofShapeCounts"], {"flat": 1, "gabled": 1})
        self.assertEqual(summary["hasPartsCount"], 1)
        self.assertEqual(summary["undergroundCount"], 1)
        self.assertEqual(
            summary["sourceDatasetRecordCounts"],
            {"OpenStreetMap": 1, "Microsoft Building Footprints": 1},
        )
        self.assertEqual(summary["duplicateIdCount"], 0)

    def test_duplicate_feature_ids_are_reported(self):
        records = [{"id": "same"}, {"id": "same"}]
        summary = summarize_records(records, "building_part", ["id"])
        self.assertEqual(summary["duplicateIdCount"], 1)


    def test_feature_audit_preserves_bbox_and_flags_suspicious_attributes(self):
        records = [
            {
                "id": "tiny",
                "height": 0.2,
                "num_floors": 1,
                "bbox": {"xmin": -90.2, "ymin": 38.6, "xmax": -90.19, "ymax": 38.61},
                "sources": [{"dataset": "OpenStreetMap"}],
            },
            {
                "id": "tall",
                "height": 192.0,
                "num_floors": 63,
                "roof_height": 200.0,
                "bbox": {"xmin": -90.19, "ymin": 38.62, "xmax": -90.18, "ymax": 38.63},
                "sources": [{"dataset": "OpenStreetMap", "property": "/properties/height", "record_id": "w1"}],
            },
        ]
        summary = summarize_records(records, "building_part", ["id", "bbox", "height"])
        self.assertEqual(summary["qualityFlags"]["heightBelowOneMeterCount"], 1)
        self.assertEqual(summary["qualityFlags"]["heightAbove150MetersCount"], 1)
        self.assertEqual(summary["qualityFlags"]["numFloorsAbove50Count"], 1)
        self.assertEqual(summary["qualityFlags"]["roofHeightExceedsHeightCount"], 1)
        self.assertEqual(summary["featureAudit"][0]["bboxWgs84"]["xmin"], -90.2)
        self.assertEqual(summary["featureAudit"][1]["id"], "tall")
        self.assertEqual(summary["featureAudit"][1]["sources"][0]["record_id"], "w1")
        self.assertEqual(summary["featureAudit"][1]["sources"][0]["property"], "/properties/height")

    def test_empty_aoi_result_has_zero_coverage(self):
        summary = summarize_records([], "building", [])
        self.assertEqual(summary["featureCount"], 0)
        self.assertEqual(summary["height"]["coveragePercent"], 0.0)
        self.assertIsNone(summary["height"]["statisticsMeters"])


if __name__ == "__main__":
    unittest.main()
