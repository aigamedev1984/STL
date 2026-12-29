import importlib.util
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "audit_address_lidar_coverage.py"
SPEC = importlib.util.spec_from_file_location("audit_address_lidar_coverage", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class AddressLidarCoverageTests(unittest.TestCase):
    def test_builds_closed_wgs84_discovery_polygon_without_address_text(self):
        feature_collection = MODULE.build_aoi_feature(-90.2, 38.6, 150.0)
        feature = feature_collection["features"][0]
        ring = feature["geometry"]["coordinates"][0]
        self.assertEqual(ring[0], ring[-1])
        self.assertEqual(len(ring), 5)
        self.assertEqual(feature["properties"]["radiusMeters"], 150.0)
        self.assertTrue(
            feature["properties"]["addressCoordinatesOmittedFromRetainedReport"]
        )
        longitude_width = ring[1][0] - ring[0][0]
        latitude_height = ring[2][1] - ring[1][1]
        self.assertGreater(longitude_width, 0)
        self.assertGreater(latitude_height, 0)

    def test_rejects_invalid_radius_and_coordinates(self):
        with self.assertRaises(ValueError):
            MODULE.build_aoi_feature(-90.2, 38.6, 10.0)
        with self.assertRaises(ValueError):
            MODULE.build_aoi_feature(-190.2, 38.6, 150.0)

    def test_selects_and_deduplicates_2017_st_louis_tiles(self):
        tile_a = {"id": "tile-a"}
        tile_b = {"id": "tile-b"}
        report = {
            "candidateResourceInspections": [
                {
                    "project": "MO_Saint_Louis_Lidar_2017_B17",
                    "workunit": "MO_StLouis_2017",
                    "vpcInventory": {
                        "featureCount": 10,
                        "intersectingTiles": [tile_b, tile_a],
                    },
                },
                {
                    "project": "MO_Saint_Louis_Lidar_2017_B17",
                    "workunit": "MO_StLouis_2017",
                    "vpcInventory": {
                        "featureCount": 10,
                        "intersectingTiles": [tile_a],
                    },
                },
                {
                    "project": "MO_Other_2012",
                    "workunit": "MO_Other_2012",
                    "vpcInventory": {"intersectingTiles": [{"id": "wrong"}]},
                },
            ],
        }
        selected = MODULE.select_2017_candidate_resources(report)
        self.assertEqual(
            [tile["id"] for tile in selected["vpcInventory"]["intersectingTiles"]],
            ["tile-a", "tile-b"],
        )
        self.assertEqual(selected["vpcInventory"]["intersectingTileCount"], 2)

    def test_probes_fallback_vpc_paths_when_directory_listing_is_unavailable(self):
        candidate = {
            "pointCloudLink": "https://example.test/project/workunit",
            "workunit": "MO_StLouis_2017",
            "project": "MO_Saint_Louis_Lidar_2017_B17",
        }
        with patch(
            "scripts.research.inspect_usgs_lidar_resources.head_file",
            side_effect=[{"status": 404}, {"status": 200}],
        ) as head, patch(
            "scripts.research.inspect_usgs_lidar_resources.inspect_vpc",
            return_value={
                "featureCount": 803,
                "intersectingTileCount": 1,
                "intersectingTiles": [{"id": "tile-residential"}],
            },
        ) as inspect:
            recovered, attempts = MODULE.probe_vpc_catalog(
                candidate,
                {"west": -90.3, "south": 38.6, "east": -90.29, "north": 38.62},
            )
        self.assertEqual(head.call_count, 2)
        self.assertEqual(inspect.call_count, 1)
        self.assertEqual(
            recovered["url"],
            "https://example.test/project/workunit/MO_Saint_Louis_Lidar_2017_B17.vpc",
        )
        self.assertEqual(recovered["vpcInventory"]["intersectingTileCount"], 1)
        self.assertEqual(len(attempts), 2)

    def test_extracts_minimal_2017_workunit_fields_from_preflight(self):
        preflight = {
            "candidate2017StLouisFeatures": [{
                "attributes": {
                    "project": "MO_Saint_Louis_Lidar_2017_B17",
                    "workunit": "MO_StLouis_2017",
                    "horiz_crs": "EPSG:6344",
                    "vert_crs": "NAVD88",
                    "geoid": "GEOID12B",
                    "lpc_link": "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/LPC/Projects/x/y",
                },
            }],
        }
        result = MODULE.candidate_from_preflight(preflight)
        self.assertEqual(result["project"], "MO_Saint_Louis_Lidar_2017_B17")
        self.assertEqual(result["workunit"], "MO_StLouis_2017")
        self.assertEqual(result["horizontalCRS"], "EPSG:6344")
        self.assertEqual(result["verticalCRS"], "NAVD88")
        self.assertEqual(result["geoid"], "GEOID12B")
        self.assertTrue(result["pointCloudLink"].startswith("https://rockyweb.usgs.gov/"))

    def test_extracts_minimal_2017_workunit_fields_from_preflight(self):
        preflight = {
            "candidate2017StLouisFeatures": [{
                "attributes": {
                    "project": "MO_Saint_Louis_Lidar_2017_B17",
                    "workunit": "MO_StLouis_2017",
                    "horiz_crs": "EPSG:6344",
                    "vert_crs": "NAVD88",
                    "geoid": "GEOID12B",
                    "lpc_link": "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/LPC/Projects/x/y",
                },
            }],
        }
        result = MODULE.candidate_from_preflight(preflight)
        self.assertEqual(result["project"], "MO_Saint_Louis_Lidar_2017_B17")
        self.assertEqual(result["workunit"], "MO_StLouis_2017")
        self.assertEqual(result["horizontalCRS"], "EPSG:6344")
        self.assertEqual(result["verticalCRS"], "NAVD88")
        self.assertEqual(result["geoid"], "GEOID12B")
        self.assertTrue(result["pointCloudLink"].startswith("https://rockyweb.usgs.gov/"))

    def test_prefers_public_s3_vpc_mirror_before_rockyweb(self):
        candidate = {
            "pointCloudLink": (
                "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/"
                "Elevation/LPC/Projects/MO_Saint_Louis_Lidar_2017_B17/MO_StLouis_2017"
            ),
            "workunit": "MO_StLouis_2017",
            "project": "MO_Saint_Louis_Lidar_2017_B17",
        }
        with patch(
            "scripts.research.inspect_usgs_lidar_resources.head_file",
            return_value={"status": 200, "contentLength": 100},
        ) as head, patch(
            "scripts.research.inspect_usgs_lidar_resources.inspect_vpc",
            return_value={
                "featureCount": 803,
                "intersectingTileCount": 1,
                "intersectingTiles": [{"id": "tile-residential"}],
            },
        ) as inspect:
            recovered, attempts = MODULE.probe_vpc_catalog(
                candidate,
                {"west": -90.3, "south": 38.6, "east": -90.29, "north": 38.62},
            )
        self.assertEqual(head.call_count, 1)
        self.assertEqual(inspect.call_count, 1)
        self.assertTrue(recovered["url"].startswith("https://prd-tnm.s3.amazonaws.com/"))
        self.assertIn(
            "StagedProducts/Elevation/LPC/Projects/MO_Saint_Louis_Lidar_2017_B17/MO_StLouis_2017/MO_StLouis_2017.vpc",
            recovered["url"],
        )
        self.assertEqual(len(attempts), 1)

    def test_resolves_s3_vpc_tile_to_official_rockyweb_laz_url(self):
        candidate = {
            "pointCloudLink": (
                "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/"
                "Elevation/LPC/Projects/MO_Saint_Louis_Lidar_2017_B17/MO_StLouis_2017"
            ),
        }
        inventory = {
            "intersectingTiles": [{
                "id": "USGS_LPC_MO_Saint_Louis_Lidar_2017_B17_7343_4277",
                "dataUrl": (
                    "https://prd-tnm.s3.amazonaws.com/StagedProducts/"
                    "Elevation/LPC/Projects/MO_Saint_Louis_Lidar_2017_B17/"
                    "MO_StLouis_2017/LAZ/incorrect-mirror-path.laz"
                ),
                "availability": {"status": 404},
            }],
        }
        with patch(
            "scripts.research.inspect_usgs_lidar_resources.head_file",
            return_value={"status": 200, "contentLength": "43187994"},
        ) as head:
            attempts = MODULE.resolve_vpc_tiles_to_rockyweb(inventory, candidate)
        tile = inventory["intersectingTiles"][0]
        self.assertEqual(head.call_count, 1)
        self.assertEqual(tile["availability"]["contentLength"], "43187994")
        self.assertEqual(tile["sourceMirror"], "usgs-rockyweb")
        self.assertEqual(
            tile["dataUrl"],
            candidate["pointCloudLink"] + "/LAZ/USGS_LPC_MO_Saint_Louis_Lidar_2017_B17_7343_4277.laz",
        )
        self.assertEqual(attempts[0]["tileId"], tile["id"])

    def test_stream_download_verifies_hash_when_content_length_is_missing(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"temporary-laz-test")

            def log_message(self, format, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                destination = Path(directory) / "tile.laz"
                result = MODULE.download_tile_without_content_length(
                    "http://127.0.0.1:{}/tile.laz".format(server.server_port),
                    destination,
                )
                self.assertEqual(result["httpStatus"], 200)
                self.assertEqual(result["bytes"], len(b"temporary-laz-test"))
                self.assertFalse(result["sizeVerified"])
                self.assertEqual(
                    result["sha256"],
                    __import__("hashlib").sha256(b"temporary-laz-test").hexdigest(),
                )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_sanitized_report_omits_address_coordinates(self):
        point_inventory = {
            "project": "MO_Saint_Louis_Lidar_2017_B17",
            "workunit": "MO_StLouis_2017",
            "horizontalCRS": "EPSG:6344",
            "verticalCRS": "EPSG:5703",
            "geoid": "GEOID12B",
            "tileCount": 1,
            "totalPointCount": 123,
            "totalDownloadedBytes": 456,
            "totalDownloadedMiB": 0.001,
            "combinedClassificationCounts": {"1": 100, "2": 23},
            "classificationNames": {"1": "Unclassified", "2": "Ground"},
            "tiles": [{
                "id": "tile-a",
                "download": {"bytes": 456, "sha256": "abc"},
                "las": {"pointCount": 123, "maxBoundDifferenceFromVPCm": 0.01},
                "classificationCounts": {"1": 100, "2": 23},
                "returnNumberCounts": {"1": 123},
                "numberOfReturnsCounts": {"1": 123},
                "classReturnNumberCounts": {},
                "classZRangesMeters": {},
                "pointDensityPerSquareMeterOfHeaderBounds": 3.0,
                "intensity": {"minimum": 1, "maximum": 255, "mean": 120},
            }],
            "method": {"chunkSize": 1000000},
        }
        sanitized = MODULE.sanitize_point_inventory(point_inventory, 150.0)
        self.assertTrue(sanitized["query"]["coordinatesOmitted"])
        self.assertNotIn("longitude", str(sanitized).lower())
        self.assertNotIn("latitude", str(sanitized).lower())
        self.assertEqual(sanitized["coverage"]["tiles"][0]["downloadSha256"], "abc")
        self.assertEqual(sanitized["coverage"]["totalPointCount"], 123)


if __name__ == "__main__":
    unittest.main()
