import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from scripts.research.query_usgs_lidar import (
    API_URL,
    TNM_API_URL,
    TNM_DATASET,
    TNM_FORMATS,
    FIELDS,
    build_feature_params,
    build_query_params,
    build_tnm_params,
    fetch_features,
    diagnose_arcgis_query,
    fetch_features_arcgis,
    fetch_tnm_products,
    is_st_louis_2017_candidate,
    load_aoi,
    summarize_projects,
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
        self.assertEqual(params["where"], "1=1")
        self.assertEqual(params["inSR"], "102100")
        self.assertEqual(params["geometryType"], "esriGeometryEnvelope")
        self.assertEqual(params["spatialRel"], "esriSpatialRelIntersects")
        self.assertEqual(params["returnIdsOnly"], "true")
        self.assertEqual(
            params["geometry"],
            "-10040572.791590,4666672.711604,-10038068.103047,4669379.989081",
        )

    def test_builds_tnm_access_product_search(self):
        self.assertEqual(TNM_API_URL, "https://tnmaccess.nationalmap.gov/api/v1/products")
        params = build_tnm_params(self.ring, 0)
        self.assertEqual(params["bbox"], "-90.196000,38.615000,-90.173500,38.634000")
        self.assertEqual(params["datasets"], TNM_DATASET)
        self.assertEqual(params["prodFormats"], TNM_FORMATS)
        self.assertEqual(params["max"], "1000")
        self.assertEqual(params["offset"], "0")
        self.assertEqual(params["outputFormat"], "JSON")

    def test_fetch_tnm_products_normalizes_and_sorts_source_products(self):
        products = [
            {
                "sourceId": "source-b",
                "title": "MO Saint Louis 2017 tile B",
                "dataset": TNM_DATASET,
                "format": "LAZ",
                "downloadURL": "https://example.test/b.laz",
                "vendorMetaUrl": "https://example.test/b.xml",
                "publicationDate": "2018-04-01",
                "boundingBox": {"minX": -90.19, "minY": 38.61, "maxX": -90.18, "maxY": 38.62},
            },
            {
                "sourceId": "source-a",
                "title": "MO Saint Louis 2017 tile A",
                "dataset": TNM_DATASET,
                "format": "LAZ",
                "downloadURL": "https://example.test/a.laz",
                "metaUrl": "https://example.test/a.xml",
                "publicationDate": "2018-04-01",
                "boundingBox": {"minX": -90.19, "minY": 38.61, "maxX": -90.18, "maxY": 38.62},
            },
        ]
        with patch("scripts.research.query_usgs_lidar.request_tnm_page", return_value={"total": 2, "items": products}) as request:
            features, metadata = fetch_tnm_products(self.ring)
        self.assertEqual(
            [feature["attributes"]["sourceId"] for feature in features],
            ["source-a", "source-b"],
        )
        self.assertEqual(features[0]["attributes"]["lpc_link"], "https://example.test/a.laz")
        self.assertEqual(features[0]["attributes"]["metadata_link"], "https://example.test/a.xml")
        self.assertEqual(metadata["totalProducts"], 2)
        self.assertEqual(metadata["queryStrategy"], "TNMAccess products API with offset pagination")
        request.assert_called_once()

    def test_fetch_features_uses_arcgis_metadata_and_tnm_product_search(self):
        product_features = [{"attributes": {"sourceId": "a", "project": "St Louis 2017"}}]
        workunit_features = [
            {
                "attributes": {
                    "OBJECTID": 1,
                    "project": "MO_Saint_Louis_Lidar_2017",
                    "workunit": "MO_Saint_Louis_Lidar_2017_B17",
                    "horiz_crs": "EPSG:26915",
                    "vert_crs": "NAVD88",
                    "geoid": "GEOID18",
                    "lpc_link": "https://example.test/point-cloud/",
                }
            }
        ]
        with (
            patch("scripts.research.query_usgs_lidar.fetch_tnm_products", return_value=(product_features, {"totalProducts": 1, "pages": [{"returned": 1}]})) as tnm,
            patch("scripts.research.query_usgs_lidar.fetch_features_arcgis", return_value=(workunit_features, {"queryStrategy": "id-first"})) as arcgis,
        ):
            features, metadata = fetch_features(self.ring)
        self.assertEqual(features, workunit_features)
        self.assertEqual(metadata["service"], API_URL)
        self.assertEqual(metadata["productSearch"]["totalProducts"], 1)
        self.assertEqual(metadata["productSearch"]["status"], "success")
        tnm.assert_called_once_with(self.ring)
        arcgis.assert_called_once_with(self.ring)

    def test_fetch_features_continues_with_arcgis_when_tnm_returns_no_products(self):
        workunit_features = [{"attributes": {"OBJECTID": 7, "horiz_crs": "EPSG:26915", "vert_crs": "NAVD88", "geoid": "GEOID18"}}]
        with (
            patch("scripts.research.query_usgs_lidar.fetch_tnm_products", return_value=([], {"totalProducts": 0, "pages": []})),
            patch("scripts.research.query_usgs_lidar.fetch_features_arcgis", return_value=(workunit_features, {"queryStrategy": "id-first"})) as arcgis,
        ):
            features, metadata = fetch_features(self.ring)
        self.assertEqual(features, workunit_features)
        self.assertEqual(metadata["productSearch"]["totalProducts"], 0)
        self.assertEqual(metadata["productSearch"]["status"], "success")
        arcgis.assert_called_once_with(self.ring)

    def test_fetch_features_uses_arcgis_when_tnm_access_fails(self):
        workunit_features = [{"attributes": {"OBJECTID": 1, "horiz_crs": "EPSG:26915", "vert_crs": "NAVD88", "geoid": "GEOID18"}}]
        with (
            patch("scripts.research.query_usgs_lidar.fetch_tnm_products", side_effect=RuntimeError("TNM unavailable")),
            patch("scripts.research.query_usgs_lidar.fetch_features_arcgis", return_value=(workunit_features, {"queryStrategy": "id-first"})),
        ):
            features, metadata = fetch_features(self.ring)
        self.assertEqual(features, workunit_features)
        self.assertEqual(metadata["productSearch"]["status"], "unavailable")
        self.assertIn("TNM unavailable", metadata["productSearch"]["error"])

    def test_fetch_features_rejects_tnm_products_without_arcgis_metadata(self):
        product_features = [{"attributes": {"sourceId": "a", "project": "St Louis 2017"}}]
        with (
            patch("scripts.research.query_usgs_lidar.fetch_tnm_products", return_value=(product_features, {"totalProducts": 1})),
            patch("scripts.research.query_usgs_lidar.fetch_features_arcgis", return_value=([], {"queryStrategy": "id-first"})),
        ):
            with self.assertRaisesRegex(RuntimeError, "ArcGIS work-unit metadata query returned no records"):
                fetch_features(self.ring)

    def test_fetch_features_fails_closed_when_arcgis_metadata_is_unavailable(self):
        product_features = [{"attributes": {"sourceId": "a", "project": "St Louis 2017"}}]
        with (
            patch("scripts.research.query_usgs_lidar.fetch_tnm_products", return_value=(product_features, {"totalProducts": 1})),
            patch("scripts.research.query_usgs_lidar.fetch_features_arcgis", side_effect=RuntimeError("ArcGIS offline")),
        ):
            with self.assertRaisesRegex(RuntimeError, "cannot supply the required horizontal CRS"):
                fetch_features(self.ring)

    def test_fetch_features_does_not_hide_programming_errors(self):
        with (
            patch("scripts.research.query_usgs_lidar.fetch_tnm_products", side_effect=NameError("missing constant")) as tnm,
            patch("scripts.research.query_usgs_lidar.fetch_features_arcgis") as arcgis,
        ):
            with self.assertRaisesRegex(NameError, "missing constant"):
                fetch_features(self.ring)
        tnm.assert_called_once_with(self.ring)
        arcgis.assert_not_called()

    def test_fetch_features_fails_closed_when_both_sources_fail(self):
        with (
            patch("scripts.research.query_usgs_lidar.fetch_tnm_products", side_effect=RuntimeError("TNM offline")),
            patch("scripts.research.query_usgs_lidar.fetch_features_arcgis", side_effect=RuntimeError("ArcGIS offline")),
        ):
            with self.assertRaisesRegex(RuntimeError, "USGS ArcGIS work-unit metadata query failed"):
                fetch_features(self.ring)

    def test_diagnoses_arcgis_query_parameters_with_bounded_probes(self):
        with patch("scripts.research.query_usgs_lidar.request_page") as request:
            request.side_effect = [
                {"count": 42},
                RuntimeError("native envelope rejected"),
                {"count": 7},
                RuntimeError("3857 envelope rejected"),
                RuntimeError("JSON envelope rejected"),
                {"count": 3},
                RuntimeError("WGS84 polygon rejected"),
                {"count": 2},
                {"objectIds": [1, 2, 3]},
            ]
            results = diagnose_arcgis_query(self.ring)
        self.assertTrue(results["where_only_count"]["success"])
        self.assertFalse(results["envelope_count"]["success"])
        self.assertTrue(results["envelope_no_in_sr_count"]["success"])
        self.assertFalse(results["web_mercator_3857_count"]["success"])
        self.assertFalse(results["json_envelope_no_in_sr_count"]["success"])
        self.assertTrue(results["wgs84_envelope_count"]["success"])
        self.assertFalse(results["wgs84_polygon_count"]["success"])
        self.assertTrue(results["envelope_intersects_count"]["success"])
        self.assertEqual(results["envelope_ids"]["objectIdCount"], 3)
        self.assertEqual(request.call_count, 9)

    def test_fetch_features_uses_id_batches_and_sorts_by_source_identity(self):
        with patch("scripts.research.query_usgs_lidar.request_page") as request:
            request.side_effect = [
                {"objectIds": [2, 1]},
                {
                    "features": [
                        {"attributes": {"OBJECTID": 2, "project": "second"}},
                        {"attributes": {"OBJECTID": 1, "project": "first"}},
                    ]
                },
            ]
            features, metadata = fetch_features_arcgis(self.ring)
        self.assertEqual(
            [feature["attributes"]["OBJECTID"] for feature in features],
            [1, 2],
        )
        self.assertEqual(metadata["matchedObjectIdCount"], 2)
        self.assertEqual(metadata["spatialRelation"], "esriSpatialRelIntersects")
        self.assertEqual(request.call_count, 2)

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
