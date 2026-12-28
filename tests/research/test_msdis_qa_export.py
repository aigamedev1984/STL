import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from scripts.research import export_msdis_qa_sample as export


class FakeTransformer:
    description = "fake inverse UTM operation"
    accuracy = 0.0
    definition = "proj=noop"

    def transform(self, easting, northing):
        return (-90.18 + (easting - export.CENTER_EASTING) / 100000.0,
                38.62 + (northing - export.CENTER_NORTHING) / 100000.0)


class MsdisQaExportTests(unittest.TestCase):
    def test_project_sample_is_512m_square_around_control_locator(self):
        corners = export.project_sample_corners()
        self.assertEqual(corners["SW"], (744796.345, 4278572.094))
        self.assertEqual(corners["NE"], (745308.345, 4279084.094))
        self.assertEqual(corners["SE"][0] - corners["SW"][0], 512.0)
        self.assertEqual(corners["NW"][1] - corners["SW"][1], 512.0)

    def test_ncat_corner_query_uses_nad83_2011_to_nad83_1986(self):
        response = {
            "srcDatum": "NAD83(2011)",
            "destDatum": "NAD83(1986)",
            "nadconVersion": "5.0",
            "utmZone": "UTM Zone 15",
            "utmEasting": "745,052.345",
            "utmNorthing": "4,278,828.094",
            "sigLat_m": "0.012",
            "sigLon_m": "0.013",
            "deltaLat": "0.001",
            "deltaLon": "-0.002",
        }
        with patch.object(export, "_request_json", return_value=response) as request:
            result = export.query_ncat_project_corner("SW", 745052.345, 4278828.094, FakeTransformer())
        query = parse_qs(urlparse(request.call_args.args[0]).query)
        self.assertEqual(query["inDatum"], ["nad83(2011)"])
        self.assertEqual(query["outDatum"], ["nad83(1986)"])
        self.assertEqual(query["utmZone"], ["15"])
        self.assertAlmostEqual(result["imageCoordinateEPSG26915"]["easting"], 745052.345)
        self.assertEqual(result["ncat"]["nadconVersion"], "5.0")

    def test_project_bbox_uses_four_corners_and_center_ncat_transform(self):
        with patch.object(export, "_verified_project_to_geographic_transform", return_value=(FakeTransformer(), {"accuracyMeters": 0.0})), \
             patch.object(export, "query_ncat_project_corner", side_effect=[
                 {"imageCoordinateEPSG26915": {"easting": 100.0, "northing": 200.0}, "ncat": {"latitudeLocalErrorMeters": "0.01", "longitudeLocalErrorMeters": "0.02"}},
                 {"imageCoordinateEPSG26915": {"easting": 612.0, "northing": 200.0}, "ncat": {"latitudeLocalErrorMeters": "0.01", "longitudeLocalErrorMeters": "0.02"}},
                 {"imageCoordinateEPSG26915": {"easting": 612.0, "northing": 712.0}, "ncat": {"latitudeLocalErrorMeters": "0.01", "longitudeLocalErrorMeters": "0.02"}},
                 {"imageCoordinateEPSG26915": {"easting": 100.0, "northing": 712.0}, "ncat": {"latitudeLocalErrorMeters": "0.01", "longitudeLocalErrorMeters": "0.02"}},
                 {"imageCoordinateEPSG26915": {"easting": 356.0, "northing": 456.0}, "ncat": {"latitudeLocalErrorMeters": "0.01", "longitudeLocalErrorMeters": "0.02"}},
             ]) as query:
            result = export.transform_sample_bbox()
        self.assertEqual(query.call_count, 5)
        self.assertEqual(result["imageBbox"], {"crs": "EPSG:26915", "xmin": 100.0, "ymin": 200.0, "xmax": 612.0, "ymax": 712.0})
        self.assertAlmostEqual(result["maximumReportedNcatLatitudeErrorMeters"], 0.01)

    def test_export_image_sample_downloads_geotiff_and_records_checksum(self):
        service = {
            "spatialReference": {"wkid": 26915, "latestWkid": 26915},
            "maxImageWidth": 4096,
            "maxImageHeight": 4096,
            "pixelSizeX": 0.15,
            "pixelSizeY": 0.15,
        }
        identify_metadata = {"catalogItems": {"fields": [{"name": "Name"}], "features": [{"attributes": {"Name": "stlouis_city_2024.tif", "ProductName": "2024 Missouri"}}]}}
        export_metadata = {
            "href": "https://example.test/qa.tif",
            "width": 3414,
            "height": 3414,
            "extent": {"spatialReference": {"wkid": 26915}},
            "pixelSize": {"x": 0.15, "y": 0.15},
            "spatialReference": {"wkid": 26915},
            "bandCount": 4,
        }
        image_bytes = b"II*\x00synthetic-geotiff"
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(export, "_request_json", side_effect=[service, identify_metadata, export_metadata]) as request, \
             patch.object(export, "_download_bytes", return_value=(image_bytes, "image/tiff")):
            result = export.export_image_sample({
                "imageBbox": {"xmin": 100.0, "ymin": 200.0, "xmax": 612.0, "ymax": 712.0},
                "centerImageCoordinate": {"easting": 356.0, "northing": 456.0},
            }, Path(temp_dir))
            image_path = Path(temp_dir) / "msdis-arch-qa-sample.tif"
            self.assertTrue(image_path.exists())
            self.assertEqual(image_path.read_bytes(), image_bytes)
        self.assertEqual(result["image"]["sha256"], hashlib.sha256(image_bytes).hexdigest())
        self.assertEqual(result["exportRequest"]["bboxSR"], "26915")
        self.assertEqual(result["exportRequest"]["imageSR"], "26915")
        self.assertEqual(result["exportRequest"]["format"], "tiff")
        self.assertEqual(request.call_count, 3)
        self.assertEqual(result["mosaicCatalogIdentificationAtArchLocator"]["items"][0]["attributes"]["Name"], "stlouis_city_2024.tif")

    def test_export_rejects_unexpected_service_spatial_reference(self):
        with patch.object(export, "_request_json", return_value={"spatialReference": {"wkid": 4326}}):
            with tempfile.TemporaryDirectory() as temp_dir:
                with self.assertRaises(ValueError):
                    export.export_image_sample({
                        "imageBbox": {"xmin": 100.0, "ymin": 200.0, "xmax": 612.0, "ymax": 712.0},
                        "centerImageCoordinate": {"easting": 356.0, "northing": 456.0},
                    }, Path(temp_dir))


if __name__ == "__main__":
    unittest.main()
