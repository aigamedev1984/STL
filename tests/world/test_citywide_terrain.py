from __future__ import annotations

import io
import hashlib
import tempfile
from pathlib import Path
import pyproj
import json
import unittest
from unittest.mock import patch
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

    def test_source_inventory_retries_transient_gateway_errors(self):
        from urllib.error import HTTPError
        response = FakeResponse(json.dumps({"features": [{"attributes": {
            "Name": "Recovered", "Dataset_ID": "retry", "VerticalDatum": "NAVD88",
            "Resolution_X": 1, "Resolution_Y": 1, "Source": "USGS", "Best": 1,
            "AcquisitionDate": None, "StartDate": None, "EndDate": None,
        }}]}).encode("utf-8"))
        transient = HTTPError("https://usgs.example/query", 502, "Bad Gateway", {}, None)
        with patch.object(terrain, "urlopen", side_effect=[transient, response]) as mocked:
            with patch.object(terrain.time, "sleep") as sleep:
                rows = terrain.fetch_source_inventory({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["dataset_id"], "retry")
        self.assertEqual(mocked.call_count, 2)
        sleep.assert_called_once_with(1)

    def test_permanent_http_errors_are_not_retried(self):
        from urllib.error import HTTPError
        permanent = HTTPError("https://usgs.example/query", 400, "Bad Request", {}, None)
        with patch.object(terrain, "urlopen", side_effect=permanent) as mocked:
            with self.assertRaises(HTTPError):
                terrain.fetch_source_inventory({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4})
        mocked.assert_called_once()

    def test_empty_source_inventory_fails_closed(self):
        with patch.object(terrain, "urlopen", return_value=FakeResponse(b'{"features": []}')):
            with self.assertRaises(terrain.CitywideTerrainError):
                terrain.fetch_source_inventory({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4})

    def test_citywide_header_records_shared_anchor_transform_provenance(self):
        class FakeTransformer:
            description = "shared pinned CRS84 to EPSG:6344 operation"
            accuracy = 2.0

            @staticmethod
            def transform(longitude, latitude, errcheck=True):
                return 123.0, 456.0

        header = {
            "coordinate_reference": {
                "horizontal": "EPSG:6344",
                "vertical": "EPSG:5703",
                "horizontal_axis_order": ["east", "north"],
            },
            "preview_frame": {
                "status": "adopted_game_coordinate_datum",
                "anchor_precision_class": "site_level_locator",
                "anchor_source": "Library of Congress HAER MO-40",
                "survey_control": False,
                "anchor_easting": 123.0,
                "anchor_northing": 456.0,
            },
            "grid_registration": "pixel_center",
            "origin_reference": "centre_of_sample_at_row_0_column_0",
            "row_order": "north_to_south",
            "column_order": "west_to_east",
            "array_order": "C_row_major",
            "column_step_east_m": 1.0,
            "row_step_north_m": -1.0,
            "origin_east": 0.0,
            "origin_north": 0.0,
            "origin_east_absolute": 123.0,
            "origin_north_absolute": 456.0,
            "data_encoding": "gzip-compressed little-endian float32 C-order row-major; row 0 is northmost and columns increase eastward",
            "spacing_east": 1.0,
            "spacing_north": 1.0,
            "valid_pixel_count": 1,
            "no_data_count": 0,
            "data_bytes": 4,
            "data_gzip_sha256": "fixture-hash",
            "vertical_base": "relative_to_game_coordinate_datum_elevation",
        }
        with tempfile.TemporaryDirectory() as temporary:
            grid_dir = Path(temporary) / "grids"
            grid_dir.mkdir()
            with patch.dict("os.environ", {"STL_NADCON5_GRID_DIR": str(grid_dir)}):
                with patch.object(terrain, "configure_grid_directory"):
                    with patch.object(terrain, "projected_city_bounds", return_value=({"xmin": 1, "ymin": 2, "xmax": 3, "ymax": 4}, {"world_crs": "EPSG:6344"})):
                        with patch.object(terrain, "fetch_source_inventory", return_value=[{"vertical_datum": "NAVD88"}]):
                            with patch.object(terrain, "export_dem", return_value=(b"tiff", {"request_url": "https://example.test", "content_type": "image/tiff", "response_bytes": 4})):
                                with patch.object(terrain, "build_transform", return_value=(FakeTransformer(), None)):
                                    with patch.object(terrain, "build_products", return_value=(header, b"compressed")):
                                        report = terrain.build_citywide_terrain(Path(temporary) / "output", width=16, height=16)
            written = json.loads(Path(report["header_file"]).read_text())
        pinned_manifest = Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json"
        expected_sha = hashlib.sha256(pinned_manifest.read_bytes()).hexdigest()
        self.assertEqual(written["schema_version"], "1.1.0")
        self.assertEqual(written["data_file"], "terrain-citywide.bin.gz")
        self.assertEqual(written["vertical_base"], "relative_to_game_coordinate_datum_elevation")
        self.assertEqual(written["preview_frame"]["status"], "adopted_game_coordinate_datum")
        self.assertEqual(written["preview_frame"]["anchor_precision_class"], "site_level_locator")
        self.assertIs(written["preview_frame"]["survey_control"], False)
        self.assertEqual(written["preview_frame"]["anchor_transform_accuracy_m"], 2.0)
        self.assertEqual(written["row_order"], "north_to_south")
        self.assertEqual(written["grid_registration"], "pixel_center")
        self.assertEqual(written["preview_frame"]["anchor_transform_operation"], FakeTransformer.description)
        self.assertEqual(written["preview_frame"]["anchor_transform_grid_manifest_sha256"], expected_sha)
        self.assertEqual(written["preview_frame"]["anchor_transform_pyproj_version"], pyproj.__version__)
        self.assertEqual(written["preview_frame"]["anchor_transform_proj_version"], pyproj.proj_version_str)
        self.assertEqual(report["width"], 16)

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
