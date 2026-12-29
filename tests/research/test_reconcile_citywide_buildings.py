import gzip
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.reconcile_citywide_buildings import (
    classify_spatial_iou,
    parse_osm_record_id,
    reconcile_snapshots,
)
from scripts.research.validate_citywide_building_reconciliation import validate_reconciliation


def write_gzip_jsonl(path: Path, records):
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record) + "\n")


def overture_feature(feature_id, coordinates, source_id):
    return {
        "type": "Feature",
        "id": feature_id,
        "properties": {
            "sources": [{
                "dataset": "OpenStreetMap",
                "property": "",
                "record_id": source_id,
                "update_time": "2026-12-16T00:00:00Z",
            }],
            "boundary_relation": "inside",
        },
        "geometry": {"type": "Polygon", "coordinates": [coordinates]},
    }


def osm_feature(object_id, coordinates, version=1, layers=None, tags=None):
    return {
        "type": "Feature",
        "id": f"osm:way:{object_id}:area",
        "properties": {
            "source_provider": "OpenStreetMap contributors",
            "source_license": "ODbL-1.0",
            "source_collection": "osm_geometry",
            "source_feature_id": f"osm:way:{object_id}",
            "source_object_type": "way",
            "source_object_id": str(object_id),
            "source_version": version,
            "source_timestamp": "2026-12-28T00:00:00Z",
            "layers": layers or ["buildings"],
            "boundary_relation": "inside",
            "tags": tags or {"building": "yes"},
        },
        "geometry": {"type": "Polygon", "coordinates": [coordinates]},
    }


class CitywideBuildingReconciliationTests(unittest.TestCase):
    def test_parse_osm_record_id(self):
        self.assertEqual(parse_osm_record_id("w123@4"), ("way", "123", 4))
        self.assertEqual(parse_osm_record_id("r987@2"), ("relation", "987", 2))
        self.assertEqual(parse_osm_record_id("n55"), ("node", "55", None))
        self.assertIsNone(parse_osm_record_id("bad-id"))

    def test_spatial_iou_classes(self):
        self.assertEqual(classify_spatial_iou(0.95), "high_overlap_candidate")
        self.assertEqual(classify_spatial_iou(0.60), "partial_overlap_candidate")
        self.assertEqual(classify_spatial_iou(0.20), "supplemental_candidate")
        with self.assertRaises(ValueError):
            classify_spatial_iou(1.2)

    def test_reconciliation_joins_exact_ids_and_keeps_spatial_candidates_separate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            overture_dir = root / "overture"
            osm_dir = root / "osm"
            output_dir = root / "reconciled"
            overture_dir.mkdir()
            osm_dir.mkdir()

            base = [
                [-90.2000, 38.6000], [-90.1990, 38.6000],
                [-90.1990, 38.6010], [-90.2000, 38.6010],
                [-90.2000, 38.6000],
            ]
            stale = [
                [-90.1800, 38.6000], [-90.1790, 38.6000],
                [-90.1790, 38.6010], [-90.1800, 38.6010],
                [-90.1800, 38.6000],
            ]
            partial = [
                [-90.19975, 38.6000], [-90.19875, 38.6000],
                [-90.19875, 38.6010], [-90.19975, 38.6010],
                [-90.19975, 38.6000],
            ]
            separate = [
                [-90.1900, 38.6000], [-90.1890, 38.6000],
                [-90.1890, 38.6010], [-90.1900, 38.6010],
                [-90.1900, 38.6000],
            ]

            write_gzip_jsonl(overture_dir / "buildings.geojsonl.gz", [
                overture_feature("overture:building:1", base, "w123@1"),
                overture_feature("overture:building:2", stale, "w999@1"),
                overture_feature("overture:building:3", stale, "w998@1"),
            ])
            write_gzip_jsonl(overture_dir / "building-parts.geojsonl.gz", [
                overture_feature("overture:building-part:1", base, "w123@1"),
            ])
            write_gzip_jsonl(osm_dir / "features.geojsonl.gz", [
                osm_feature("123", base, version=1, layers=["buildings", "building_parts"]),
                osm_feature("456", partial, version=2),
                osm_feature("789", separate, version=1),
                osm_feature("999", stale, version=1, layers=["amenities"], tags={"amenity": "place_of_worship"}),
            ])
            overture_manifest = {
                "release": "2026-12-16.0",
                "license": "ODbL-1.0",
                "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
                "boundary": {
                    "geoid": "29510",
                    "context_margin_m": 1500.0,
                    "clip_crs": "EPSG:6344",
                    "analysis_crs": "EPSG:6344",
                    "boundary_transform_accuracy_m": 0.2,
                    "source_transform_accuracy_m": 2.0,
                    "query_bbox_transform_accuracy_m": 2.0,
                },
                "collections": {
                    "building": {"schema_version": "2.1.0"},
                    "building_part": {"schema_version": "2.1.0"},
                },
            }
            osm_manifest = {
                "license": "ODbL-1.0",
                "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
                "boundary": {
                    "geoid": "29510",
                    "context_margin_m": 1500.0,
                    "clip_crs": "EPSG:6344",
                    "analysis_crs": "EPSG:6344",
                    "boundary_transform_accuracy_m": 0.2,
                    "source_transform_accuracy_m": 2.0,
                    "query_bbox_transform_accuracy_m": 2.0,
                },
                "source": {"url": "https://download.geofabrik.de/test.osm.pbf", "sha256": "a" * 64},
                "extract": {"sha256": "b" * 64},
            }
            (overture_dir / "manifest.json").write_text(json.dumps(overture_manifest))
            (osm_dir / "manifest.json").write_text(json.dumps(osm_manifest))

            manifest = reconcile_snapshots(overture_dir, osm_dir, output_dir)
            self.assertEqual(manifest["counts"]["exact_building_id_matches"], 1)
            self.assertEqual(manifest["counts"]["stale_overture_building_source_ids"], 2)
            self.assertEqual(manifest["counts"]["stale_building_sources_present_in_current_osm_extract"], 1)
            self.assertEqual(manifest["counts"]["stale_building_sources_absent_from_current_osm_extract"], 1)
            self.assertEqual(manifest["counts"]["building_spatial_overlap_candidates"], 1)
            self.assertEqual(manifest["counts"]["building_supplemental_candidates"], 1)
            self.assertEqual(manifest["counts"]["exact_building_part_id_matches"], 1)
            self.assertEqual(manifest["counts"]["stale_overture_part_source_ids"], 0)
            self.assertEqual(manifest["counts"]["osm_parts_without_exact_id_match"], 0)

            with gzip.open(output_dir / "building-enrichment.jsonl.gz", "rt", encoding="utf-8") as stream:
                enrichment = [json.loads(line) for line in stream]
            self.assertEqual(enrichment[0]["overture_feature_id"], "overture:building:1")
            self.assertTrue(enrichment[0]["geometry_identical"])

            with gzip.open(output_dir / "building-spatial-candidates.jsonl.gz", "rt", encoding="utf-8") as stream:
                candidates = [json.loads(line) for line in stream]
            self.assertEqual(candidates[0]["candidate_class"], "partial_overlap_candidate")
            self.assertFalse(candidates[0]["automatic_merge"])

            with gzip.open(output_dir / "supplemental-buildings.geojsonl.gz", "rt", encoding="utf-8") as stream:
                supplemental = [json.loads(line) for line in stream]
            self.assertEqual(supplemental[0]["properties"]["reconciliation"]["candidate_class"], "supplemental_candidate")

            report = validate_reconciliation(output_dir, overture_dir, osm_dir)
            self.assertEqual(report["status"], "passed")
            self.assertEqual(report["automatic_spatial_merges"], 0)
            self.assertEqual(report["observed_counts"]["exact_building_part_id_matches"], 1)
            self.assertEqual(report["observed_counts"]["stale_building_sources_present_in_current_osm_extract"], 1)
            self.assertEqual(report["observed_counts"]["stale_building_sources_absent_from_current_osm_extract"], 1)


if __name__ == "__main__":
    unittest.main()
