import hashlib
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from scripts.research.inspect_citywide_osm_pbf import (
    build_report,
    classify_tagged_object,
    download_pbf,
    validate_pbf_url,
)


class CitywideOsmTagClassificationTests(unittest.TestCase):
    def test_area_tags_classify_buildings_parts_and_land_use(self):
        categories = classify_tagged_object(
            "area",
            {
                "building": "yes",
                "building:part": "yes",
                "landuse": "residential",
                "leisure": "park",
                "natural": "wood",
            },
        )
        self.assertEqual(
            categories,
            [
                "building_areas",
                "building_part_areas",
                "landuse_areas",
                "leisure_areas",
                "natural_areas",
            ],
        )


    def test_negative_building_tag_is_not_counted_as_building(self):
        self.assertEqual(
            classify_tagged_object("area", {"building": "no", "landuse": "residential"}),
            ["landuse_areas"],
        )

    def test_way_tags_classify_transport_and_utilities(self):
        categories = classify_tagged_object(
            "way",
            {
                "highway": "primary",
                "railway": "rail",
                "waterway": "stream",
                "barrier": "wall",
            },
        )
        self.assertEqual(
            categories,
            ["highway_ways", "railway_ways", "waterway_ways", "barrier_ways"],
        )

    def test_node_tags_classify_trees_pois_and_bus_stops(self):
        categories = classify_tagged_object(
            "node",
            {
                "natural": "tree",
                "amenity": "bench",
                "shop": "convenience",
                "highway": "bus_stop",
            },
        )
        self.assertEqual(
            categories,
            ["amenity_nodes", "shop_nodes", "tree_nodes", "bus_stop_nodes"],
        )

    def test_relation_tags_classify_routes_multipolygons_and_boundaries(self):
        categories = classify_tagged_object(
            "relation",
            {"type": "route", "boundary": "administrative"},
        )
        self.assertEqual(
            categories,
            ["route_relations", "administrative_boundary_relations"],
        )

    def test_unknown_object_kind_is_ignored(self):
        self.assertEqual(classify_tagged_object("unknown", {"building": "yes"}), [])


class CitywideOsmReportTests(unittest.TestCase):


    def test_cli_help_runs_when_script_is_executed_directly(self):
        repository_root = Path(__file__).resolve().parents[2]
        script = repository_root / "scripts" / "research" / "inspect_citywide_osm_pbf.py"
        result = subprocess.run(
            [sys.executable, str(script), "--help"],
            cwd=repository_root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OpenStreetMap PBF preflight", result.stdout)

    def test_pbf_url_must_use_geofabrik_https(self):
        validate_pbf_url("https://download.geofabrik.de/north-america/us/missouri-latest.osm.pbf")
        with self.assertRaisesRegex(ValueError, "HTTPS on download.geofabrik.de"):
            validate_pbf_url("http://download.geofabrik.de/missouri-latest.osm.pbf")
        with self.assertRaisesRegex(ValueError, "HTTPS on download.geofabrik.de"):
            validate_pbf_url("https://example.com/missouri-latest.osm.pbf")


    def test_pbf_download_retries_transient_network_failure(self):
        payload = b"x" * (1024 * 1024)
        url = "https://download.geofabrik.de/north-america/us/missouri-latest.osm.pbf"

        class FakeResponse:
            headers = {"Content-Length": str(len(payload)), "Last-Modified": "Sun, 28 Dec 2026 23:59:29 GMT"}

            def __init__(self):
                self.read_count = 0

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def geturl(self):
                return url

            def read(self, _size):
                self.read_count += 1
                return payload if self.read_count == 1 else b""

        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "missouri.osm.pbf"
            with patch(
                "scripts.research.inspect_citywide_osm_pbf.urllib.request.urlopen",
                side_effect=[
                    urllib.error.URLError(OSError(101, "Network is unreachable")),
                    FakeResponse(),
                ],
            ), patch("scripts.research.inspect_citywide_osm_pbf.time.sleep") as sleep:
                metadata = download_pbf(url, destination)

            self.assertEqual(metadata["download_attempts"], 2)
            self.assertEqual(metadata["bytes"], len(payload))
            self.assertEqual(metadata["sha256"], hashlib.sha256(payload).hexdigest())
            self.assertEqual(destination.read_bytes(), payload)
            sleep.assert_called_once_with(2.0)

    def test_report_marks_smart_extract_as_unclipped_and_records_source_hash(self):
        source = {
            "url": "https://download.geofabrik.de/north-america/us/missouri-latest.osm.pbf",
            "bytes": 123456,
            "sha256": "a" * 64,
        }
        extract = {
            "strategy": "smart",
            "bytes": 23456,
            "sha256": "b" * 64,
            "geometry_clipped": False,
        }
        inventory = {
            "objects_by_type": {"node": 10, "way": 5, "relation": 1, "area": 2},
            "features": {"building_areas": 2},
            "tag_value_counts": {"highway": {"residential": 3}},
            "geometry_quality": {"highway_way_invalid_nodes": 0},
            "pyosmium_version": "4.4.0",
        }
        aoi = {
            "bbox_wgs84": [-90.3, 38.5, -90.1, 38.7],
            "properties": {
                "census_geoid": "29510",
                "context_margin_m": 1500.0,
                "buffer_crs": "EPSG:6344",
                "production_project_crs": "EPSG:6344",
                "boundary_transform_accuracy_m": 0.2,
                "bbox_transform_accuracy_m": 2.0,
                "query_buffer_extra_m": 2.0,
                "boundary_transform_operation": "NAD83 to NAD83(2011) (NADCON5)",
            },
        }

        report = build_report(source, extract, inventory, aoi)

        self.assertEqual(report["source"]["sha256"], "a" * 64)
        self.assertEqual(report["extract"]["strategy"], "smart")
        self.assertFalse(report["extract"]["geometry_clipped"])
        self.assertEqual(report["aoi"]["census_geoid"], "29510")
        self.assertEqual(report["aoi"]["buffer_crs"], "EPSG:6344")
        self.assertEqual(report["aoi"]["boundary_transform_accuracy_m"], 0.2)
        self.assertEqual(report["aoi"]["bbox_transform_accuracy_m"], 2.0)
        self.assertEqual(report["inventory"]["features"]["building_areas"], 2)
        self.assertTrue(any("does not geometrically clip" in item for item in report["limitations"]))


if __name__ == "__main__":
    unittest.main()
