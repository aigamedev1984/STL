"""Tests for the bounded citywide OSM road-junction sampler."""
from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.benchmark_citywide_osm_road_junctions import (
    CitywideRoadBenchmarkError,
    benchmark_citywide_osm_junctions,
)


def _feature(object_id, node_ids, coordinates, tags):
    return {
        "type": "Feature",
        "id": f"osm:way:{object_id}:line",
        "properties": {
            "source_provider": "OpenStreetMap contributors",
            "source_license": "ODbL-1.0",
            "source_object_type": "way",
            "source_object_id": str(object_id),
            "source_feature_id": f"osm:way:{object_id}",
            "geometry_role": "line",
            "layers": ["transportation"],
            "way_node_ids": node_ids,
            "way_node_alignment": True,
            "tags": tags,
        },
        "geometry": {"type": "LineString", "coordinates": coordinates},
    }


class CitywideOSMRoadJunctionSamplerTests(unittest.TestCase):
    def _make_export(self, root: Path):
        center = [-90.2, 38.6]
        west = [-90.201, 38.6]
        east = [-90.199, 38.6]
        south = [-90.2, 38.599]
        north = [-90.2, 38.601]
        southwest = [-90.201, 38.599]
        northeast = [-90.199, 38.601]
        northwest = [-90.201, 38.601]
        southeast = [-90.199, 38.599]

        features = []
        for index, coords in enumerate((
            [west, center, east],
            [south, center, north],
            [southwest, center, northeast],
            [northwest, center, southeast],
        ), 1):
            features.append(_feature(
                1000 + index, [10 * index, 500, 10 * index + 1], coords,
                {"highway": "residential"},
            ))
        for index, coords in enumerate((
            [west, center, east],
            [south, center, north],
            [northwest, center, southeast],
        ), 1):
            features.append(_feature(
                2000 + index, [100 + 10 * index, 500, 101 + 10 * index], coords,
                {"highway": "primary", "bridge": "yes", "layer": "1"},
            ))

        payload = b"".join(
            json.dumps(feature, sort_keys=True, separators=(",", ":")).encode() + b"\n"
            for feature in features
        )
        asset_path = root / "features.geojsonl.gz"
        with asset_path.open("wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as stream:
                stream.write(payload)
        compressed_sha = hashlib.sha256(asset_path.read_bytes()).hexdigest()
        manifest = {
            "license": "ODbL-1.0",
            "provider": "OpenStreetMap contributors",
            "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
            "source": {
                "url": "https://download.geofabrik.de/north-america/us/missouri-latest.osm.pbf",
                "downloaded_at_utc": "2026-12-30T00:00:00+00:00",
                "sha256": "source-pbf-sha256",
            },
            "extract": {"sha256": "extract-pbf-sha256"},
            "boundary": {"geoid": "29510"},
            "assets": {
                "features": {
                    "path": "features.geojsonl.gz",
                    "feature_count": len(features),
                    "compressed_sha256": compressed_sha,
                }
            },
        }
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_same_node_is_sampled_as_separate_grade_groups(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._make_export(root)
            report = benchmark_citywide_osm_junctions(
                root, maximum_samples=16, maximum_candidates=32
            )

        self.assertEqual(report["source"]["license"], "ODbL-1.0")
        self.assertEqual(report["sampling"]["multi_grade_shared_node_count"], 1)
        self.assertEqual(report["sampling"]["selected_group_count"], 2)
        labels = {item["grade_label"] for item in report["fixtures"].values()}
        self.assertEqual(labels, {"ground", "bridge-layer-1"})
        for fixture in report["fixtures"].values():
            self.assertEqual(fixture["source_node_id"], 500)
            self.assertLessEqual(fixture["junction_position_spread_m"], 0.05)
            self.assertEqual(fixture["constrained"]["absolute_area_error_m2"], 0.0)
            self.assertEqual(fixture["constrained"]["outside_area_m2"], 0.0)


    def test_non_transport_sibling_feature_is_ignored_when_way_is_loaded(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._make_export(root)
            path = root / "features.geojsonl.gz"
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                features = [json.loads(line) for line in stream]
            decoy = json.loads(json.dumps(features[0]))
            decoy["id"] = "osm:way:1001:line:non-network-sibling"
            decoy["properties"]["layers"] = ["buildings"]
            decoy["properties"]["way_node_alignment"] = False
            features.insert(0, decoy)
            payload = b"".join(
                json.dumps(feature, sort_keys=True, separators=(",", ":")).encode() + b"\\n"
                for feature in features
            )
            with path.open("wb") as raw:
                with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as stream:
                    stream.write(payload)
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            manifest["assets"]["features"]["feature_count"] = len(features)
            manifest["assets"]["features"]["compressed_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            report = benchmark_citywide_osm_junctions(root)
            used_ids = {
                way_id for fixture in report["fixtures"].values()
                for way_id in fixture["source_way_ids"]
            }
            self.assertIn("osm:way:1001", used_ids)

    def test_feature_asset_checksum_is_enforced(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._make_export(root)
            with (root / "features.geojsonl.gz").open("ab") as stream:
                stream.write(b"corrupt")
            with self.assertRaises(CitywideRoadBenchmarkError):
                benchmark_citywide_osm_junctions(root)

    def test_misaligned_way_node_identity_is_excluded_from_samples(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._make_export(root)
            path = root / "features.geojsonl.gz"
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                features = [json.loads(line) for line in stream]
            features[0]["properties"]["way_node_alignment"] = False
            payload = b"".join(
                json.dumps(feature, sort_keys=True, separators=(",", ":")).encode() + b"\n"
                for feature in features
            )
            with path.open("wb") as raw:
                with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as stream:
                    stream.write(payload)
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            manifest["assets"]["features"]["compressed_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            report = benchmark_citywide_osm_junctions(root)
            used_ids = {
                way_id for fixture in report["fixtures"].values()
                for way_id in fixture["source_way_ids"]
            }
            self.assertNotIn("osm:way:1001", used_ids)


if __name__ == "__main__":
    unittest.main()
