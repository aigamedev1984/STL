import json
import math
import tempfile
import unittest
from pathlib import Path

from scripts.research.query_usgs_lidar import (
    API_URL,
    FIELDS,
    build_feature_params,
    build_query_params,
    is_st_louis_2017_candidate,
    load_aoi,
    summarize_projects,
    wgs84_to_web_mercator,
    year_from_value,
)


class UsgsLidarPreflightTests(unittest.TestCase):
    def setUp(self):
        self.ring = [
            [-90.1960, 38.6150],
            [-90.1735, 38.6150],
            [-90.1735, 38.6340],
            [-90.1960, 38.6340],
            [-90.1960, 38.6150],
        ]

    def test_loads_provisional_geojson_aoi(self):
        document = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"status": "provisional"},
                    "geometry": {"type": "Polygon", "coordinates": [self.ring]},
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "aoi.geojson"
            path.write_text(json.dumps(document), encoding="utf-8")
            ring, properties = load_aoi(path)
        self.assertEqual(ring, self.ring)
        self.assertEqual(properties["status"], "provisional")

    def test_rejects_open_polygon_ring(self):
        document = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {},
                    "geometry": {"type": "Polygon", "coordinates": [self.ring[:-1]]},
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.geojson"
            path.write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_aoi(path)

    def test_builds_wgs84_arcgis_query(self):
        self.assertTrue(API_URL.endswith("/MapServer/24/query"))
        params = build_query_params(self.ring)
        self.assertEqual(params["inSR"], "102100")
        self.assertNotIn("outSR", params)
        self.assertEqual(params["geometryType"], "esriGeometryEnvelope")
        self.assertEqual(params["spatialRel"], "esriSpatialRelIndexIntersects")
        self.assertEqual(params["resultOffset"], "0")
        self.assertEqual(params["returnIdsOnly"], "true")
        self.assertNotIn("orderByFields", params)
        self.assertNotIn("resultOffset", params)
        self.assertNotIn("resultRecordCount", params)
        self.assertEqual(params["returnGeometry"], "false")
        self.assertEqual(params["spatialRel"], "esriSpatialRelIndexIntersects")
        self.assertNotIn("outSR", params)
        self.assertIn("horiz_crs", params["outFields"])
        self.assertIn("geoid", params["outFields"])
        geometry = json.loads(params["geometry"])
        self.assertEqual(geometry["spatialReference"], {"wkid": 102100})
        self.assertAlmostEqual(geometry["xmin"], -10040572.791590102, places=3)
        self.assertAlmostEqual(geometry["ymin"], 4666672.711603978, places=3)
        self.assertAlmostEqual(geometry["xmax"], -10038068.103047254, places=3)
        self.assertAlmostEqual(geometry["ymax"], 4669379.989081253, places=3)
        self.assertTrue(math.isfinite(wgs84_to_web_mercator(-90.1960, 38.6150)[0]))

    def test_builds_bounded_object_id_fetch(self):
        params = build_feature_params([12, 34, 56])
        self.assertEqual(params["objectIds"], "12,34,56")
        self.assertEqual(params["outFields"], FIELDS)
        self.assertEqual(params["returnGeometry"], "false")
        self.assertEqual(params["f"], "json")

    def test_identifies_2017_st_louis_work_unit(self):
        feature = {
            "attributes": {
                "project": "MO_Saint_Louis_Lidar_2017_B17",
                "collect_start": 1487289600000,
            }
        }
        self.assertTrue(is_st_louis_2017_candidate(feature))

    def test_does_not_misclassify_other_city(self):
        feature = {
            "attributes": {
                "project": "MO_Kansas_City_2017_Lidar",
                "collect_start": 1487289600000,
            }
        }
        self.assertFalse(is_st_louis_2017_candidate(feature))

    def test_reads_year_from_arcgis_epoch_milliseconds(self):
        self.assertEqual(year_from_value(1487289600000), 2017)
        self.assertIsNone(year_from_value(None))

    def test_summarizes_crs_and_geoid_values(self):
        features = [
            {
                "attributes": {
                    "project": "MO_Saint_Louis_Lidar_2017_B17",
                    "workunit": "tile-a",
                    "horiz_crs": "NAD83(2011) / UTM zone 15N",
                    "vert_crs": "NAVD88",
                    "geoid": "GEOID12B",
                }
            },
            {
                "attributes": {
                    "project": "MO_Saint_Louis_Lidar_2017_B17",
                    "workunit": "tile-b",
                    "horiz_crs": "NAD83(2011) / UTM zone 15N",
                    "vert_crs": "NAVD88",
                    "geoid": "GEOID12B",
                }
            },
        ]
        summary = summarize_projects(features)[0]
        self.assertEqual(summary["workUnitCount"], 2)
        self.assertEqual(summary["horizontalCRS"], ["NAD83(2011) / UTM zone 15N"])
        self.assertEqual(summary["geoids"], ["GEOID12B"])


if __name__ == "__main__":
    unittest.main()
