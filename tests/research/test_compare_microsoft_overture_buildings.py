from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.compare_microsoft_overture_buildings import (
    _overlap_bucket,
    compare_snapshots,
)


def _write_gzip_jsonl(path: Path, records: list[dict]) -> None:
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record) + "\n")


def _polygon(west: float, south: float, east: float, north: float) -> dict:
    return {
        "type": "Polygon",
        "coordinates": [[
            [west, south],
            [east, south],
            [east, north],
            [west, north],
            [west, south],
        ]],
    }


class MicrosoftOvertureComparisonTests(unittest.TestCase):
    def test_overlap_buckets_are_explicit(self):
        self.assertEqual(_overlap_bucket(1.0), "0.99_to_1.0")
        self.assertEqual(_overlap_bucket(0.95), "0.90_to_0.99")
        self.assertEqual(_overlap_bucket(0.85), "0.80_to_0.90")
        self.assertEqual(_overlap_bucket(0.7), "0.50_to_0.80")
        self.assertEqual(_overlap_bucket(0.2), "0_to_0.50")
        self.assertEqual(_overlap_bucket(0.0), "no_intersection")

    def test_comparison_reports_shared_geometry_and_height_without_merging(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            microsoft_dir = root / "microsoft"
            overture_dir = root / "overture"
            microsoft_dir.mkdir()
            overture_dir.mkdir()

            geometry = _polygon(-90.205, 38.62, -90.2049, 38.6201)
            microsoft_feature = {
                "type": "Feature",
                "id": "microsoft:test:1",
                "properties": {
                    "source_feature_id": "1",
                    "height_m": 8.4,
                },
                "geometry": geometry,
            }
            overture_feature = {
                "type": "Feature",
                "id": "overture:building:test",
                "properties": {
                    "source_feature_id": "test",
                    "height_m": 8.4,
                    "sources": [{"dataset": "Microsoft ML Buildings"}],
                },
                "geometry": geometry,
            }
            _write_gzip_jsonl(microsoft_dir / "buildings.geojsonl.gz", [microsoft_feature])
            _write_gzip_jsonl(overture_dir / "buildings.geojsonl.gz", [overture_feature])
            (microsoft_dir / "manifest.json").write_text(json.dumps({
                "coordinate_reference_system": "EPSG:4326",
                "aoi": {"census_geoid": "29510"},
                "dataset_index_release": "2026-11-12",
                "dataset_index_sha256": "a" * 64,
                "assets": {"buildings": {"path": "buildings.geojsonl.gz"}},
                "license": "CDLA-Permissive-2.0",
            }))
            (overture_dir / "manifest.json").write_text(json.dumps({
                "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
                "boundary": {"geoid": "29510"},
                "release": "2026-12-16.0",
                "collections": {"building": {"schema_version": "2.1.0"}},
                "license": "ODbL-1.0",
                "assets": {"buildings": {"path": "buildings.geojsonl.gz"}},
            }))

            report = compare_snapshots(microsoft_dir, overture_dir)
            self.assertEqual(
                report["spatial_comparison"]["microsoft_to_overture_microsoft"]["left_features_with_iou_at_least_0_99"],
                1,
            )
            self.assertEqual(
                report["height_comparison"]["height_values_equal_within_1e_6_m"],
                1,
            )
            self.assertEqual(
                report["license_separation"]["microsoft"],
                "CDLA-Permissive-2.0",
            )
            self.assertIn("not an identity key", " ".join(report["spatial_comparison"]["interpretation"]))


if __name__ == "__main__":
    unittest.main()
