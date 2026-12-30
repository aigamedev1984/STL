from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.build_road_corridor_ir import (
    RoadCorridorIRError,
    _grade_value,
    _operational_status,
    build_road_corridor_ir,
    validate_road_corridor_ir,
)


def _feature(object_id, node_ids, coordinates, tags, *, aligned=True, layers=None):
    return {
        "type": "Feature",
        "id": f"osm:way:{object_id}:line",
        "properties": {
            "source_object_type": "way",
            "source_object_id": str(object_id),
            "geometry_role": "line",
            "layers": layers or ["transportation"],
            "way_node_ids": node_ids,
            "way_node_alignment": aligned,
            "tags": tags,
            "source_version": 3,
            "source_timestamp": "2026-12-30T00:00:00Z",
        },
        "geometry": {"type": "LineString", "coordinates": coordinates},
    }


def _write_export(root: Path, *, corrupt_checksum=False):
    center = [-90.2, 38.6]
    features = [
        _feature(1001, [101, 500, 102], [[-90.201, 38.6], center, [-90.199, 38.6]], {"highway": "residential", "motor_vehicle:conditional": "no @ (Mo-Fr 07:00-09:00)"}),
        _feature(1002, [201, 500, 202], [[-90.2, 38.599], center, [-90.2, 38.601]], {"highway": "primary", "lanes": "2"}),
        _feature(1003, [301, 500, 302], [[-90.201, 38.599], center, [-90.199, 38.601]], {"highway": "service", "width": "5.5m"}),
        _feature(1004, [401, 500, 402], [[-90.201, 38.601], center, [-90.199, 38.599]], {"highway": "primary", "bridge": "yes", "layer": "1"}),
        _feature(1006, [501, 500, 502], [[-90.202, 38.601], center, [-90.198, 38.599]], {"highway": "service", "bridge": "construction"}),
        _feature(1007, [701, 500, 702], [[-90.2015, 38.6], center, [-90.1985, 38.6]], {"highway": "proposed", "name": "Future BRT"}),
        _feature(1005, [601, 602], [[-90.202, 38.6], [-90.203, 38.6]], {"highway": "residential"}, aligned=False),
    ]
    # A non-network sibling with the same source way ID must not shadow the road line.
    sibling = _feature(1001, [101, 500, 102], [[-90.201, 38.6], center, [-90.199, 38.6]], {"building": "yes"}, aligned=False, layers=["buildings"])
    unaligned_network_sibling = _feature(1001, [101, 500, 102], [[-90.201, 38.6], center, [-90.199, 38.6]], {"highway": "residential"}, aligned=False)
    features.insert(0, sibling)
    features.insert(1, unaligned_network_sibling)
    payload = b"".join(json.dumps(item, sort_keys=True, separators=(",", ":")).encode() + b"\n" for item in features)
    asset = root / "features.jsonl.gz"
    with asset.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as stream:
            stream.write(payload)
    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    manifest = {
        "provider": "OpenStreetMap contributors",
        "license": "ODbL-1.0",
        "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
        "source": {"url": "https://example.invalid/test.osm.pbf", "downloaded_at_utc": "2026-12-30T00:00:00Z", "sha256": "pbf-sha"},
        "extract": {"sha256": "extract-sha"},
        "assets": {"features": {"path": asset.name, "feature_count": len(features), "compressed_sha256": "0" * 64 if corrupt_checksum else digest}},
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class RoadCorridorIRTests(unittest.TestCase):
    def test_common_boardwalk_and_culvert_values_are_grade_classified(self):
        self.assertEqual(_grade_value({"highway": "path", "bridge": "boardwalk", "layer": "1"})["classification"], "bridge")
        self.assertEqual(_grade_value({"highway": "service", "tunnel": "culvert", "layer": "-1"})["classification"], "tunnel")
        self.assertEqual(_grade_value({"highway": "path", "bridge": "construction"})["classification"], "ambiguous")
        self.assertEqual(_operational_status({"highway": "proposed"}), "non_operational")
        self.assertEqual(_operational_status({"highway": "primary", "construction": "minor"}), "non_operational")

    def test_builds_grade_separated_groups_without_joining_them(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "source"
            output = Path(temporary) / "output"
            root.mkdir()
            _write_export(root)
            result = build_road_corridor_ir(root, output)
            validation = validate_road_corridor_ir(output)
            manifest = result["manifest"]
            self.assertEqual(validation["status"], "passed")
            self.assertEqual(manifest["coordinate_reference"]["transform"]["mode"], "legacy_unpinned_test_compatibility")
            self.assertIn("EPSG", manifest["coordinate_reference"]["transform"]["operation"])
            self.assertEqual(manifest["summary"]["aligned_corridor_count"], 6)
            self.assertEqual(manifest["summary"]["quarantined_count"], 2)
            self.assertEqual(manifest["summary"]["shared_node_count"], 1)
            self.assertEqual(manifest["summary"]["cross_grade_shared_node_count"], 1)

            with gzip.open(output / "junctions.jsonl.gz", "rt", encoding="utf-8") as stream:
                junction = json.loads(next(stream))
            self.assertTrue(junction["cross_grade_shared_node"])
            groups = {item["grade_classification"]: item for item in junction["grade_groups"]}
            self.assertEqual(groups["ground"]["connection_status"], "same_grade_connection_candidate")
            self.assertEqual(len(groups["ground"]["corridor_ids"]), 4)
            self.assertEqual(groups["bridge"]["connection_status"], "grade_conflict_do_not_union")
            self.assertEqual(len(groups["bridge"]["corridor_ids"]), 1)
            self.assertEqual(groups["ambiguous"]["connection_status"], "ambiguous_grade_do_not_union")
            self.assertEqual(len(groups["ambiguous"]["corridor_ids"]), 1)

            with gzip.open(output / "corridors.jsonl.gz", "rt", encoding="utf-8") as stream:
                corridors = [json.loads(line) for line in stream]
            by_id = {item["corridor_id"]: item for item in corridors}
            self.assertEqual(by_id["osm:way:1001"]["width"]["method"], "highway_class_default")
            self.assertEqual(by_id["osm:way:1001"]["semantics"]["motor_vehicle:conditional"], "no @ (Mo-Fr 07:00-09:00)")
            self.assertEqual(by_id["osm:way:1002"]["width"]["method"], "lane_count_estimate")
            self.assertEqual(by_id["osm:way:1003"]["width"]["method"], "explicit_width_tag")
            self.assertEqual(by_id["osm:way:1004"]["grade"]["classification"], "bridge")
            self.assertEqual(by_id["osm:way:1007"]["operational_status"], "non_operational")

            with gzip.open(output / "quarantine.jsonl.gz", "rt", encoding="utf-8") as stream:
                quarantined = [json.loads(line) for line in stream]
            self.assertEqual(
                {(item["source_way_id"], item["reason"]) for item in quarantined},
                {
                    ("osm:way:1001", "missing_or_unaligned_node_sequence"),
                    ("osm:way:1005", "missing_or_unaligned_node_sequence"),
                },
            )
            self.assertIn("osm:way:1001", by_id)

    def test_outputs_are_deterministic(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "source"
            root.mkdir()
            _write_export(root)
            first = Path(temporary) / "first"
            second = Path(temporary) / "second"
            build_road_corridor_ir(root, first)
            build_road_corridor_ir(root, second)
            for name in ("corridors.jsonl.gz", "junctions.jsonl.gz", "quarantine.jsonl.gz"):
                self.assertEqual(
                    hashlib.sha256((first / name).read_bytes()).hexdigest(),
                    hashlib.sha256((second / name).read_bytes()).hexdigest(),
                )

    def test_rejects_manifest_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "source"
            root.mkdir()
            _write_export(root)
            output = Path(temporary) / "output"
            build_road_corridor_ir(root, output)
            manifest_path = output / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["summary"]["aligned_corridor_count"] += 1
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(RoadCorridorIRError):
                validate_road_corridor_ir(output)

    def test_rejects_source_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "source"
            root.mkdir()
            _write_export(root, corrupt_checksum=True)
            with self.assertRaises(RoadCorridorIRError):
                build_road_corridor_ir(root, Path(temporary) / "output")


if __name__ == "__main__":
    unittest.main()
