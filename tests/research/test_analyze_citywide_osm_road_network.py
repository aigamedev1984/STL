from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.analyze_citywide_osm_road_network import (
    NetworkAnalysisError,
    analyze_snapshot,
)


def feature(way_id: int, node_ids: list[int], coordinates: list[list[float]], highway: str, **tags):
    return {
        "type": "Feature",
        "id": f"osm:way:{way_id}:line",
        "properties": {
            "source_object_type": "way",
            "source_object_id": str(way_id),
            "geometry_role": "line",
            "layers": ["transportation"],
            "way_node_ids": node_ids,
            "way_node_alignment": True,
            "boundary_relation": "inside",
            "tags": {"highway": highway, **tags},
        },
        "geometry": {"type": "LineString", "coordinates": coordinates},
    }


class CitywideOSMRoadNetworkQATests(unittest.TestCase):
    def make_snapshot(self, root: Path, features: list[dict]) -> None:
        (root / "manifest.json").write_text(json.dumps({
            "license": "ODbL-1.0",
            "source": {"sha256": "source-hash"},
            "extract": {"sha256": "extract-hash"},
            "boundary": {"geoid": "29510", "context_margin_m": 1500},
            "osmium_export": {"network_way_count": len(features)},
            "assets": {"features": {"path": "features.jsonl.gz"}, "relations": {"path": "relations.jsonl.gz"}},
        }), encoding="utf-8")
        with gzip.open(root / "features.jsonl.gz", "wt", encoding="utf-8") as stream:
            for item in features:
                stream.write(json.dumps(item) + "\n")
        with gzip.open(root / "relations.jsonl.gz", "wt", encoding="utf-8") as stream:
            stream.write(json.dumps({
                "relation_type": "route",
                "members": [{"type": "w", "ref": 10}],
                "member_reference_complete": True,
            }) + "\n")

    def test_reports_connected_components_junction_candidates_and_road_classes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            features = [
                feature(10, [1, 2, 3], [[-90.2, 38.6], [-90.199, 38.6], [-90.198, 38.6]], "residential", name="Main Street"),
                feature(11, [3, 4], [[-90.198, 38.6], [-90.197, 38.6]], "service", oneway="yes"),
                feature(12, [3, 5], [[-90.198, 38.6], [-90.198, 38.601]], "residential", surface="asphalt"),
                feature(13, [10, 11], [[-90.1, 38.6], [-90.099, 38.6]], "footway"),
            ]
            self.make_snapshot(root, features)
            report = analyze_snapshot(root)

        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["highway_way_count"], 4)
        self.assertEqual(report["motor_vehicle_class_way_count"], 3)
        self.assertEqual(report["non_motor_highway_way_count"], 1)
        self.assertEqual(report["non_operational_highway_way_count"], 0)
        self.assertEqual(report["other_highway_way_count"], 0)
        self.assertEqual(report["road_node_component_count"], 2)
        self.assertEqual(report["road_node_component_sizes_top_20"], [5, 2])
        self.assertEqual(report["road_way_component_count"], 2)
        self.assertEqual(report["road_way_component_sizes_top_20"], [3, 1])
        self.assertEqual(report["degree_three_or_more_junction_candidate_count"], 1)
        self.assertEqual(report["degree_one_endpoint_candidate_count"], 5)
        self.assertEqual(report["road_class_way_counts"], {"footway": 1, "residential": 2, "service": 1})
        self.assertEqual(report["oneway_tag_way_count"], 1)
        self.assertEqual(report["relation_counts"], {"route": 1})
        self.assertGreater(report["total_highway_length_km"], 0)

    def test_rejects_node_geometry_alignment_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            broken = feature(10, [1, 2, 3], [[-90.2, 38.6], [-90.199, 38.6]], "residential")
            self.make_snapshot(root, [broken])
            with self.assertRaisesRegex(NetworkAnalysisError, "node/coordinate counts differ"):
                analyze_snapshot(root)

    def test_rejects_missing_node_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            broken = feature(10, [1], [[-90.2, 38.6]], "residential")
            self.make_snapshot(root, [broken])
            with self.assertRaises(NetworkAnalysisError):
                analyze_snapshot(root)


if __name__ == "__main__":
    unittest.main()
