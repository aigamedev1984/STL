from __future__ import annotations

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

from pyproj import CRS
from shapely.geometry import box

from scripts.world import build_citywide_terrain as terrain


class FakeResponse(io.BytesIO):
    def __init__(self, payload: bytes, content_type: str = "image/tiff"):
        super().__init__(payload)
        self.headers = {"Content-Type": content_type}


class CitywideTerrainTests(unittest.TestCase):
    def test_city_boundary_is_buffered_and_projected_into_world_frame(self):
        boundary = box(-90.34, 38.52, -90.15, 38.79)
        class FakeTransformer:
            accuracy = 1.0

            @staticmethod
            def transform(x, y):
                return x * 1000.0, y * 1000.0

        with patch.object(terrain, "census_city_geometry", return_value=(boundary, CRS.from_epsg(4269), "https://census.example/boundary.zip")):
            with patch.object(terrain, "build_transform", return_value=(FakeTransformer(), CRS.from_epsg(4269))) as build_transform:
                bounds, metadata = terrain.projected_city_bounds(2026, 1500)
        build_transform.assert_called_once_with("EPSG:4269", grid_dir=None)
        self.assertLess(bounds["xmin"], bounds["xmax"])
        self.assertLess(bounds["ymin"], bounds["ymax"])
        self.assertEqual(metadata["world_crs"], "EPSG:6344")
        self.assertEqual(metadata["buffer_crs"], "EPSG:6344")
        self.assertEqual(metadata["boundary_to_world_operation_accuracy_m"], 1.0)
        self.assertEqual(metadata["context_margin_m"], 1500)
        self.assertEqual(metadata["boundary_geoid"], "29510")
        self.assertEqual(metadata["boundary_source_url"], "https://census.example/boundary.zip")

    def test_catalog_query_targets_only_the_city_bbox_and_required_provenance_fields(self):
        url = terrain.catalog_query_url({"xmin": 700000, "ymin": 4200000, "xmax": 750000, "ymax": 4300000})
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        self.assertTrue(parsed.path.endswith("/ImageServer/query"))
        self.assertEqual(params["inSR"], ["6344"])
        self.assertEqual(params["geometryType"], ["esriGeometryEnvelope"])
        self.assertIn("VerticalDatum", params["outFields"][0])
        self.assertIn("Dataset_ID", params["outFields"][0])
        self.assertEqual(params["returnGeometry"], ["false"])

    def test_fetch_source_inventory_preserves_vertical_and_resolution_metadata(self):
        payload = {"features": [{"attributes": {
            "Name": "MO St Louis 2017", "Dataset_ID": "abc", "VerticalDatum": "NAVD88 GEOID12B",
            "Resolution_X": "1 m", "Resolution_Y": 1.0, "Source": "USGS", "Best": 1,
            "AcquisitionDate": 1487289600000, "StartDate": 1487289600000, "EndDate": "2017",
        }}]}
        with patch.object(terrain, "urlopen", return_value=FakeResponse(json.dumps(payload).encode("utf-8"))):
            rows = terrain.fetch_source_inventory({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["vertical_datum"], "NAVD88 GEOID12B")
        self.assertEqual(rows[0]["dataset_id"], "abc")

    def test_retries_transient_source_inventory_gateway_failure(self):
        payload = {"features": [{"attributes": {
            "Name": "MO St Louis 2017", "Dataset_ID": "abc", "VerticalDatum": "NAVD88",
        }}]}
        transient = HTTPError("https://usgs.example/query", 502, "Bad Gateway", {}, None)
        with patch.object(terrain, "urlopen", side_effect=[
            transient, FakeResponse(json.dumps(payload).encode("utf-8")),
        ]) as open_request:
            with patch.object(terrain.time, "sleep") as sleep:
                rows = terrain.fetch_source_inventory({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4})
        self.assertEqual(len(rows), 1)
        self.assertEqual(open_request.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_retries_transient_dem_export_failure(self):
        tiff = b"II*\\x00" + b"test"
        transient = HTTPError("https://usgs.example/exportImage", 503, "Service Unavailable", {}, None)
        with patch.object(terrain, "urlopen", side_effect=[transient, FakeResponse(tiff)]) as open_request:
            with patch.object(terrain.time, "sleep") as sleep:
                data, _ = terrain.export_dem({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4}, 1024, 768)
        self.assertEqual(data, tiff)
        self.assertEqual(open_request.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_does_not_retry_permanent_http_errors(self):
        permanent = HTTPError("https://usgs.example/query", 404, "Not Found", {}, None)
        with patch.object(terrain, "urlopen", side_effect=permanent) as open_request:
            with patch.object(terrain.time, "sleep") as sleep:
                with self.assertRaisesRegex(terrain.CitywideTerrainError, "HTTP 404"):
                    terrain.fetch_source_inventory({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4})
        self.assertEqual(open_request.call_count, 1)
        sleep.assert_not_called()

    def test_empty_source_inventory_fails_closed(self):
        with patch.object(terrain, "urlopen", return_value=FakeResponse(b'{"features": []}')):
            with self.assertRaises(terrain.CitywideTerrainError):
                terrain.fetch_source_inventory({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4})

    def test_export_request_uses_float32_geotiff_in_world_crs(self):
        tiff = b"II*\x00" + b"test"
        with patch.object(terrain, "urlopen", return_value=FakeResponse(tiff)):
            data, metadata = terrain.export_dem({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4}, 1024, 768)
        self.assertEqual(data, tiff)
        self.assertEqual(metadata["content_type"], "image/tiff")
        params = parse_qs(urlparse(metadata["request_url"]).query)
        self.assertEqual(params["bboxSR"], ["6344"])
        self.assertEqual(params["imageSR"], ["6344"])
        self.assertEqual(params["pixelType"], ["F32"])
        self.assertEqual(params["size"], ["1024,768"])

    def test_export_rejects_non_tiff_payload(self):
        with patch.object(terrain, "urlopen", return_value=FakeResponse(b"<html>error</html>", "text/html")):
            with self.assertRaises(terrain.CitywideTerrainError):
                terrain.export_dem({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4}, 1024, 768)

    def test_export_rejects_service_limit_dimensions(self):
        with self.assertRaises(terrain.CitywideTerrainError):
            terrain.export_dem({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4}, 9000, 768)


if __name__ == "__main__":
    unittest.main()
