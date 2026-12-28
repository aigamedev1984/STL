import subprocess
import sys
import unittest
from pathlib import Path

from scripts.research.compare_osm_overture_buildings import (
    build_overpass_query,
    parse_osm_record_id,
    summarize_comparison,
)


class OSMOvertureComparisonTests(unittest.TestCase):
    def test_direct_script_help_resolves_local_overture_module(self):
        script = Path(__file__).resolve().parents[2] / "scripts" / "research" / "compare_osm_overture_buildings.py"
        result = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--release", result.stdout)

    def test_builds_same_aoi_overpass_query_for_buildings_and_parts(self):
        query = build_overpass_query((-90.196, 38.615, -90.1735, 38.634))
        self.assertIn('way["building"]', query)
        self.assertIn('relation["building"]', query)
        self.assertIn('way["building:part"]', query)
        self.assertIn('relation["building:part"]', query)
        self.assertIn("38.615,-90.196,38.634,-90.1735", query)
        geometry_query = build_overpass_query((-90.196, 38.615, -90.1735, 38.634), include_geometry=True)
        self.assertIn("out meta geom;", geometry_query)

    def test_parses_osm_way_and_relation_source_ids(self):
        self.assertEqual(parse_osm_record_id("w12345@7"), ("w", 12345, 7))
        self.assertEqual(parse_osm_record_id("r987@3"), ("r", 987, 3))
        self.assertIsNone(parse_osm_record_id("not-an-osm-id"))

    def test_matches_overture_sources_to_raw_osm_objects_and_versions(self):
        elements = [
            {"type": "way", "id": 123, "version": 8, "tags": {"building": "yes"}},
            {"type": "relation", "id": 456, "version": 4, "tags": {"building:part": "yes"}},
            {"type": "way", "id": 789, "version": 1, "tags": {"building": "yes"}},
        ]
        buildings = [
            {"id": "b1", "sources": [{"dataset": "OpenStreetMap", "record_id": "w123@7"}]},
            {"id": "b2", "sources": [{"dataset": "Microsoft ML Buildings", "record_id": "m2"}]},
        ]
        parts = [
            {"id": "p1", "sources": [{"dataset": "OpenStreetMap", "record_id": "r456@4"}]},
        ]
        result = summarize_comparison(elements, buildings, parts)
        self.assertEqual(result["rawOsm"]["buildingObjectCount"], 2)
        self.assertEqual(result["rawOsm"]["buildingPartObjectCount"], 1)
        self.assertEqual(result["overtureBuildings"]["uniqueObjectsMatchedInRawOsm"], 1)
        self.assertEqual(result["overtureBuildings"]["sourceVersionMismatches"], 1)
        self.assertEqual(result["overtureBuildings"]["rawOsmObjectCoveragePercent"], 50.0)
        self.assertEqual(result["overtureBuildings"]["rawOsmObjectsNotRepresentedInOvertureSource"], ["way:789"])
        self.assertEqual(result["overtureBuildings"]["sourceVersionMismatchDetails"], [{"featureId": "b1", "objectKey": "way:123", "sourceVersion": 7, "currentOsmVersion": 8}])
        self.assertEqual(result["overtureBuildingParts"]["sourceVersionMatches"], 1)
        self.assertEqual(result["overtureBuildingParts"]["rawOsmObjectCoveragePercent"], 100.0)
        self.assertEqual(result["overtureBuildings"]["featuresWithOpenStreetMapSource"], 1)


if __name__ == "__main__":
    unittest.main()
