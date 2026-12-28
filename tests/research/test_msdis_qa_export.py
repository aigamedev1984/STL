import hashlib
import json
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
        return (-90.18 + (easting - export.DEFAULT_CENTER_EASTING) / 100000.0,
                38.62 + (northing - export.DEFAULT_CENTER_NORTHING) / 100000.0)


class MsdisQaExportTests(unittest.TestCase):
    def test_project_sample_is_512m_square_around_control_locator(self):
        corners = export.project_sample_corners()
        self.assertEqual(corners["SW"], (744796.345, 4278572.094))
        self.assertEqual(corners["NE"], (745308.345, 4279084.094))
        self.assertEqual(corners["SE"][0] - corners["SW"][0], 512.0)
        self.assertEqual(corners["NW"][1] - corners["SW"][1], 512.0)

    def test_project_sample_corners_supports_old_courthouse_locator(self):
        corners = export.project_sample_corners(744682.340, 4278988.444, 512.0)
        self.assertEqual(corners["SW"], (744426.340, 4278732.444))
        self.assertEqual(corners["NE"], (744938.340, 4279244.444))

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

    def test_export_image_sample_downloads_rgb_jpeg_and_writes_georeferencing(self):
        service = {
            "spatialReference": {"wkid": 26915, "latestWkid": 26915},
            "maxImageWidth": 4096,
            "maxImageHeight": 4096,
            "pixelSizeX": 0.15,
            "pixelSizeY": 0.15,
            "bandCount": 4,
            "defaultMosaicMethod": "NorthWest",
            "mosaicOperator": "First",
        }
        identify_metadata = {
            "catalogItems": {
                "fields": [{"name": "OBJECTID"}, {"name": "Category"}, {"name": "Name"}],
                "features": [{
                    "attributes": {
                        "OBJECTID": 52749,
                        "Category": 1,
                        "Name": "7440_42788",
                        "LowPS": 0.15,
                        "HighPS": 0.15,
                    }
                }],
            },
            "value": "88,99,82,154",
        }
        export_metadata = {
            "href": "https://example.test/qa.jpg",
            "width": 3414,
            "height": 3414,
            "extent": {
                "xmin": 100.0,
                "ymin": 200.0,
                "xmax": 612.0,
                "ymax": 712.0,
                "spatialReference": {"wkid": 26915},
            },
            "pixelSize": {"x": 512.0 / 3414, "y": 512.0 / 3414},
            "spatialReference": {"wkid": 26915},
        }
        image_bytes = b"\xff\xd8\xffsynthetic-jpeg"
        bbox_result = {
            "imageBbox": {"xmin": 100.0, "ymin": 200.0, "xmax": 612.0, "ymax": 712.0},
            "centerImageCoordinate": {"easting": 356.0, "northing": 456.0},
            "corners": [
                {"name": "SW", "imageCoordinateEPSG26915": {"easting": 100.0, "northing": 200.0}},
                {"name": "SE", "imageCoordinateEPSG26915": {"easting": 612.0, "northing": 200.0}},
                {"name": "NE", "imageCoordinateEPSG26915": {"easting": 612.0, "northing": 712.0}},
                {"name": "NW", "imageCoordinateEPSG26915": {"easting": 100.0, "northing": 712.0}},
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(export, "_request_json", side_effect=[service] + [identify_metadata] * 5 + [export_metadata]) as request, \
             patch.object(export, "_download_bytes", return_value=(image_bytes, "image/jpeg")), \
             patch.object(export, "_epsg26915_wkt", return_value="WKT_TEST"):
            result = export.export_image_sample(bbox_result, Path(temp_dir))
            image_path = Path(temp_dir) / "msdis-arch-qa-sample.jpg"
            world_path = Path(temp_dir) / "msdis-arch-qa-sample.jgw"
            projection_path = Path(temp_dir) / "msdis-arch-qa-sample.prj"
            self.assertTrue(image_path.exists())
            self.assertTrue(world_path.exists())
            self.assertTrue(projection_path.exists())
            self.assertEqual(image_path.read_bytes(), image_bytes)
            self.assertIn("WKT_TEST", projection_path.read_text(encoding="utf-8"))
            world_values = [float(value) for value in world_path.read_text(encoding="ascii").splitlines()]
            self.assertAlmostEqual(world_values[0], 512.0 / 3414)
            self.assertAlmostEqual(world_values[4], 100.0 + (512.0 / 3414) / 2)
        self.assertEqual(result["image"]["sha256"], hashlib.sha256(image_bytes).hexdigest())
        self.assertTrue(result["imageExportSucceeded"])
        self.assertEqual(result["coverageStatus"], "full")
        self.assertEqual(result["uncoveredPoints"], [])
        self.assertEqual(result["exportRequest"]["bboxSR"], "26915")
        self.assertEqual(result["exportRequest"]["imageSR"], "26915")
        self.assertEqual(result["exportRequest"]["format"], "jpg")
        self.assertEqual(request.call_count, 7)
        self.assertEqual(len(result["mosaicCatalogCoverageChecks"]), 5)
        self.assertEqual(
            result["mosaicCatalogCoverageChecks"][0]["primaryHighResolutionCandidates"][0]["Name"],
            "7440_42788",
        )
        self.assertEqual(result["image"]["georeferencing"]["projectionFile"], projection_path.name)

    def test_export_records_no_coverage_without_aborting_sample_batch(self):
        service = {
            "spatialReference": {"wkid": 26915, "latestWkid": 26915},
            "maxImageWidth": 4096,
            "maxImageHeight": 4096,
            "pixelSizeX": 0.15,
            "pixelSizeY": 0.15,
        }
        no_coverage = {"catalogItems": {"fields": [], "features": []}}
        bbox_result = {
            "imageBbox": {"xmin": 100.0, "ymin": 200.0, "xmax": 612.0, "ymax": 712.0},
            "centerImageCoordinate": {"easting": 356.0, "northing": 456.0},
            "corners": [
                {"name": name, "imageCoordinateEPSG26915": {"easting": 100.0, "northing": 200.0}}
                for name in ("SW", "SE", "NE", "NW")
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(export, "_request_json", side_effect=[service] + [no_coverage] * 5) as request, \
             patch.object(export, "_download_bytes") as download:
            result = export.export_image_sample(bbox_result, Path(temp_dir), "df7917")
        self.assertFalse(result["imageExportSucceeded"])
        self.assertEqual(result["coverageStatus"], "unavailable")
        self.assertEqual(result["uncoveredPoints"], ["SW", "SE", "NE", "NW", "CENTER"])
        self.assertIsNone(result["image"])
        self.assertIsNone(result["exportRequest"])
        self.assertEqual(request.call_count, 6)
        download.assert_not_called()

    def test_export_allows_partial_corner_coverage_when_center_is_primary(self):
        service = {
            "spatialReference": {"wkid": 26915, "latestWkid": 26915},
            "maxImageWidth": 4096,
            "maxImageHeight": 4096,
            "pixelSizeX": 0.15,
            "pixelSizeY": 0.15,
        }
        covered = {
            "catalogItems": {
                "fields": [],
                "features": [{
                    "attributes": {"Category": 1, "LowPS": 0.15, "HighPS": 0.15, "Name": "covered"},
                }],
            },
        }
        uncovered = {"catalogItems": {"fields": [], "features": []}}
        export_metadata = {
            "href": "https://example.test/partial.jpg",
            "width": 3414,
            "height": 3414,
            "extent": {
                "xmin": 100.0, "ymin": 200.0, "xmax": 612.0, "ymax": 712.0,
                "spatialReference": {"wkid": 26915},
            },
            "pixelSize": {"x": 512.0 / 3414, "y": 512.0 / 3414},
            "spatialReference": {"wkid": 26915},
        }
        bbox_result = {
            "imageBbox": {"xmin": 100.0, "ymin": 200.0, "xmax": 612.0, "ymax": 712.0},
            "centerImageCoordinate": {"easting": 356.0, "northing": 456.0},
            "corners": [
                {"name": "SW", "imageCoordinateEPSG26915": {"easting": 100.0, "northing": 200.0}},
                {"name": "SE", "imageCoordinateEPSG26915": {"easting": 612.0, "northing": 200.0}},
                {"name": "NE", "imageCoordinateEPSG26915": {"easting": 612.0, "northing": 712.0}},
                {"name": "NW", "imageCoordinateEPSG26915": {"easting": 100.0, "northing": 712.0}},
            ],
        }
        image_bytes = b"\xff\xd8\xffpartial-jpeg"
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(export, "_request_json", side_effect=[service, uncovered, covered, uncovered, covered, covered, export_metadata]), \
             patch.object(export, "_download_bytes", return_value=(image_bytes, "image/jpeg")), \
             patch.object(export, "_epsg26915_wkt", return_value="WKT_TEST"):
            result = export.export_image_sample(bbox_result, Path(temp_dir), "partial")
        self.assertTrue(result["imageExportSucceeded"])
        self.assertEqual(result["coverageStatus"], "partial")
        self.assertEqual(result["uncoveredPoints"], ["SW", "NE"])
        self.assertIsNotNone(result["image"])
        self.assertEqual(result["mosaicCatalogCoverageChecks"][4]["point"], "CENTER")

    def test_ngs_sample_report_does_not_inherit_downtown_acquisition_date(self):
        no_image = {
            "imageExportSucceeded": False,
            "coverageStatus": "unavailable",
            "image": None,
            "uncoveredPoints": ["CENTER"],
        }
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(export, "transform_sample_bbox", return_value={"imageBbox": {"xmin": 0, "ymin": 0, "xmax": 256, "ymax": 256}}), \
             patch.object(export, "export_image_sample", return_value=no_image):
            report = export.run_export(
                Path(temp_dir),
                center_easting=1.0,
                center_northing=2.0,
                center_label="NGS DF7917",
                sample_size_meters=256.0,
                sample_name="df7917",
            )
            saved = json.loads((Path(temp_dir) / "msdis-df7917-qa-sample.json").read_text(encoding="utf-8"))
        self.assertIsNone(report["sampleAcquisitionDate"])
        self.assertEqual(report["archDowntownAcquisitionDate"], "2024-02-23")
        self.assertIsNone(saved["sampleAcquisitionDate"])
        self.assertEqual(saved["export"]["coverageStatus"], "unavailable")
        self.assertIn("must not be generalized", saved["sampleAcquisitionDateNote"])

    def test_committed_msdis_imagery_qa_summary_has_both_verified_samples(self):
        repository_root = Path(__file__).resolve().parents[2]
        summary_path = repository_root / "research" / "results" / "missouri-2023-2024-imagery-qa-source.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        self.assertEqual(summary["coverage"]["flightYear"], 2024)
        self.assertEqual(summary["coverage"]["seamlineEvidence"]["archPointMatch"]["sdate"], "02/23/2024 13:28")
        self.assertAlmostEqual(summary["accuracyAssessment"]["recomputedMetricsMeters"]["nssdaAccuracy95"], 0.5390397769722253)
        for key in ("controlledSampleExport", "downtownSampleExport"):
            sample = summary[key]
            self.assertTrue(sample["visualReview"]["inspected"])
            self.assertTrue(sample["imageServer"]["allFivePointsHaveHighResolutionPrimaryCoverage"])
            self.assertEqual(sample["sample"]["imageDimensionsPixels"], {"width": 3414, "height": 3414})
            self.assertEqual(sample["output"]["projectionEpsg"], 26915)
            self.assertEqual(len(sample["output"]["imageSha256"]), 64)
            self.assertEqual(sample["output"]["worldFile"].split(".")[-1], "jgw")
            self.assertEqual(sample["output"]["projectionFile"].split(".")[-1], "prj")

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
