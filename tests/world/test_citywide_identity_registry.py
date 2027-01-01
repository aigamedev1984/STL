import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.world.build_citywide_identity_registry import (
    DecompressionBudget,
    PackageError,
    load_buildings,
    load_fragment_layer,
    load_places,
    load_residential_estimates,
    load_roads,
    merge_feature_bindings,
    reconcile_osm_poi_summary,
    safe_asset,
    verify_release,
    write_json_atomic,
)
from scripts.world.semantic_identity import IdentityError


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def write_gzip_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(value, stream)


def write_jsonl_gzip(path: Path, values: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        for value in values:
            stream.write(json.dumps(value) + "\n")


class CitywideIdentityAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_json_output_is_written_as_complete_atomic_file(self) -> None:
        target = self.root / "output" / "registry.json"
        write_json_atomic(target, {"schema_version": "1.3.0", "entries": [1, 2, 3]})
        self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["entries"], [1, 2, 3])
        self.assertEqual(list(target.parent.iterdir()), [target])

    def test_safe_asset_rejects_traversal_and_symlinks(self) -> None:
        with self.assertRaises(PackageError):
            safe_asset(self.root, "../outside.json")
        target = self.root / "target.json"
        target.write_text("{}", encoding="utf-8")
        link = self.root / "link.json"
        link.symlink_to(target)
        with self.assertRaisesRegex(PackageError, "Symlink"):
            safe_asset(self.root, "link.json")

    def test_decompression_budget_rejects_oversized_assets(self) -> None:
        path = self.root / "large.json.gz"
        write_gzip_json(path, {"payload": "x" * 100})
        with self.assertRaisesRegex(PackageError, "per-file limit"):
            DecompressionBudget(max_asset_bytes=32, max_total_bytes=128).read(path)
        small = self.root / "small.json.gz"
        write_gzip_json(small, {"payload": "x" * 20})
        budget = DecompressionBudget(max_asset_bytes=128, max_total_bytes=16)
        with self.assertRaisesRegex(PackageError, "aggregate decompression budget"):
            budget.read(small)

    def test_release_integrity_and_incomplete_candidate_gate(self) -> None:
        asset = self.root / "data.json"
        asset.write_text("{}", encoding="utf-8")
        raw = asset.read_bytes()
        write_json(self.root / "world-release.json", {
            "type": "STLStaticWorldRelease", "schema_version": "1.0.0",
            "deployable": False, "status": "candidate_incomplete",
            "asset_count": 1, "total_asset_bytes": len(raw),
            "assets": [{"path": "data.json", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}],
        })
        with self.assertRaisesRegex(PackageError, "not deployable"):
            verify_release(self.root, False)
        self.assertEqual(verify_release(self.root, True)["status"], "candidate_incomplete")
        asset.write_text("tampered", encoding="utf-8")
        with self.assertRaisesRegex(PackageError, "integrity mismatch"):
            verify_release(self.root, True)

    def test_release_manifest_rejects_duplicate_asset_paths_and_wrong_total_bytes(self) -> None:
        asset = self.root / "data.json"
        asset.write_text("{}", encoding="utf-8")
        raw = asset.read_bytes()
        descriptor = {"path": "data.json", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        write_json(self.root / "world-release.json", {
            "type": "STLStaticWorldRelease", "schema_version": "1.0.0",
            "deployable": True, "asset_count": 2, "total_asset_bytes": len(raw) * 2,
            "assets": [descriptor, descriptor],
        })
        with self.assertRaisesRegex(PackageError, "Duplicate release asset path"):
            verify_release(self.root, False)
        write_json(self.root / "world-release.json", {
            "type": "STLStaticWorldRelease", "schema_version": "1.0.0",
            "deployable": True, "asset_count": 1, "total_asset_bytes": len(raw) + 1,
            "assets": [descriptor],
        })
        with self.assertRaisesRegex(PackageError, "total asset byte count"):
            verify_release(self.root, False)

    def test_building_geometry_and_semantics_must_match_exactly(self) -> None:
        folder = self.root / "citywide-building-tiles"
        fid = "microsoft:global:2026-11-12:" + "a" * 64
        geometry = {"feature_count": 1, "features": [{
            "id": fid, "provenance": {"provider": "Microsoft Global ML Building Footprints",
                "dataset": "building_footprints", "source_id": "a" * 64,
                "release": "2026-11-12", "license": "CDLA-Permissive-2.0"}}]}
        semantics = {"feature_count": 1, "features": [{"microsoft_feature_id": fid}]}
        write_gzip_json(folder / "tiles/geometry.json.gz", geometry)
        write_gzip_json(folder / "tiles/semantic.json.gz", semantics)
        write_json(folder / "building-tile-index.json", {"summary": {"feature_count": 1}, "tiles": [{
            "geometry_asset": {"file": "tiles/geometry.json.gz"},
            "semantic_asset": {"file": "tiles/semantic.json.gz"}}]})
        features = load_buildings(self.root)
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0]["kind"], "building")
        self.assertEqual(features[0]["provenance"][0]["source_id"], "a" * 64)
        semantics["features"][0]["microsoft_feature_id"] = "different"
        write_gzip_json(folder / "tiles/semantic.json.gz", semantics)
        with self.assertRaisesRegex(PackageError, "feature sets differ"):
            load_buildings(self.root)

    def test_roads_use_unique_osm_way_source_ids(self) -> None:
        folder = self.root / "citywide-road-tiles"
        write_jsonl_gzip(folder / "topology/feature-catalog.jsonl.gz", [
            {"id": "osm:way:123", "source_object_id": "123"},
            {"id": "osm:way:456", "source_object_id": "456"},
        ])
        write_json(folder / "road-tile-index.json", {"summary": {"source_way_count": 2}})
        features = load_roads(self.root)
        self.assertEqual([x["provenance"][0]["source_id"] for x in features], ["w123", "w456"])
        self.assertEqual(features[0]["provenance"][0]["dataset"], "upstream:road")

    def test_green_space_fragments_deduplicate_to_one_source_identity(self) -> None:
        folder = self.root / "citywide-green-space-tiles"
        common = {"source_feature_id": "osm:way:77", "category": "park", "name": "Example Park", "tags": {"leisure": "park"}}
        write_gzip_json(folder / "tiles/a.json.gz", {"feature_count": 2, "features": [
            {**common, "fragment_id": "osm:way:77@0/0/0"},
            {**common, "fragment_id": "osm:way:77@1/0/0"},
        ]})
        write_json(folder / "green-space-tile-index.json", {"summary": {"fragment_count": 2, "source_feature_count": 1},
            "tiles": [{"asset": {"file": "tiles/a.json.gz"}}]})
        features = load_fragment_layer(self.root, "citywide-green-space-tiles",
            "green-space-tile-index.json", "vegetation", "upstream:green_space")
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0]["provenance"][0]["source_id"], "w77")
        self.assertEqual(features[0]["kind"], "vegetation")

    def test_conflicting_fragment_metadata_fails_closed(self) -> None:
        folder = self.root / "citywide-water-tiles"
        write_gzip_json(folder / "tiles/a.json.gz", {"feature_count": 2, "features": [
            {"source_feature_id": "osm:way:77", "fragment_id": "a", "category": "river", "tags": {"waterway": "river"}},
            {"source_feature_id": "osm:way:77", "fragment_id": "b", "category": "pond", "tags": {"water": "pond"}},
        ]})
        write_json(folder / "water-tile-index.json", {"summary": {"fragment_count": 2, "source_feature_count": 1},
            "tiles": [{"asset": {"file": "tiles/a.json.gz"}}]})
        with self.assertRaisesRegex(PackageError, "Conflicting source metadata"):
            load_fragment_layer(self.root, "citywide-water-tiles", "water-tile-index.json", "water", "upstream:water")

    def test_osm_poi_summary_reconciles_materialized_places_after_deduplication(self) -> None:
        report = reconcile_osm_poi_summary({
            "osm_poi_categorized_inside_building_count": 1128,
            "osm_poi_materialized_place_count": 1127,
            "osm_poi_deduplicated_named_category_point_count": 1,
        }, 1127)
        self.assertEqual(report["osm_poi_summary_status"], "matches")
        self.assertEqual(report["osm_poi_count_difference"], 0)
        self.assertEqual(report["osm_poi_candidate_to_materialized_difference"], 1)
        self.assertEqual(report["reported_osm_poi_deduplicated_named_category_point_count"], 1)

    def test_legacy_osm_poi_summary_does_not_claim_a_materialized_count(self) -> None:
        report = reconcile_osm_poi_summary({
            "osm_poi_categorized_inside_building_count": 1128,
        }, 1127)
        self.assertEqual(report["osm_poi_summary_status"], "legacy_materialized_count_not_reported")
        self.assertIsNone(report["osm_poi_count_difference"])

    def test_osm_poi_candidate_and_dedup_counts_must_reconcile(self) -> None:
        with self.assertRaisesRegex(PackageError, "do not reconcile"):
            reconcile_osm_poi_summary({
                "osm_poi_categorized_inside_building_count": 1128,
                "osm_poi_materialized_place_count": 1127,
                "osm_poi_deduplicated_named_category_point_count": 0,
            }, 1127)

    def test_osm_poi_counts_reject_negative_and_boolean_values(self) -> None:
        for value in (-1, True):
            with self.subTest(value=value):
                with self.assertRaisesRegex(PackageError, "Invalid osm_poi_materialized_place_count"):
                    reconcile_osm_poi_summary({
                        "osm_poi_materialized_place_count": value,
                    }, 0)

    def test_osm_poi_materialized_count_mismatch_remains_a_failure_signal(self) -> None:
        report = reconcile_osm_poi_summary({
            "osm_poi_categorized_inside_building_count": 1128,
            "osm_poi_materialized_place_count": 1127,
            "osm_poi_deduplicated_named_category_point_count": 1,
        }, 1126)
        self.assertEqual(report["osm_poi_summary_status"], "unresolved_materialized_place_discrepancy")
        self.assertEqual(report["osm_poi_count_difference"], -1)

    def test_assigned_unassigned_and_ambiguous_places_keep_distinct_place_identities(self) -> None:
        folder = self.root / "citywide-business-semantics"
        overture_ids = [
            "00000000-0000-4000-8000-000000000001",
            "00000000-0000-4000-8000-000000000002",
            "00000000-0000-4000-8000-000000000003",
        ]
        osm_id = "osm:node:12345"
        write_gzip_json(folder / "tiles/a.json.gz", {"feature_count": 1, "features": [{
            "places": [
                {"source_type": "overture", "place_id": overture_ids[0]},
                {"source_type": "osm", "place_id": osm_id},
            ]}]})
        write_jsonl_gzip(folder / "unassigned-places.jsonl.gz", [{"place_id": overture_ids[1]}])
        write_jsonl_gzip(folder / "ambiguous-places.jsonl.gz", [{"place_id": overture_ids[2]}])
        write_json(folder / "business-tile-index.json", {"summary": {"place_count": 3},
            "tiles": [{"asset": {"file": "tiles/a.json.gz"}}]})
        features = load_places(self.root)
        self.assertEqual(len(features), 4)
        by_id = {x["id"]: x for x in features}
        self.assertEqual(by_id[f"place:{osm_id}"]["provenance"][0]["source_id"], "n12345")
        self.assertIn("place:overture:" + overture_ids[1], by_id)
        self.assertIn("place:overture:" + overture_ids[2], by_id)

    def test_residential_estimates_use_source_sidecar_provenance(self) -> None:
        folder = self.root / "citywide-residential-estimates"
        fid = "fema-usa-structures:00000000-0000-4000-8000-000000000001"
        write_gzip_json(folder / "tiles/g.json.gz", {"feature_count": 1, "features": [{"id": fid}]})
        write_gzip_json(folder / "tiles/s.json.gz", {"feature_count": 1, "features": [{
            "feature_id": fid, "source_feature_id": "00000000-0000-4000-8000-000000000001",
            "source_provider": "FEMA / ORNL", "source_license": "ODbL-1.0"}]})
        write_json(folder / "residential-estimate-tile-index.json", {"summary": {"feature_count": 1},
            "tiles": [{"geometry_asset": {"file": "tiles/g.json.gz"}, "semantic_asset": {"file": "tiles/s.json.gz"}}]})
        feature = load_residential_estimates(self.root)[0]
        self.assertEqual(feature["provenance"][0]["provider"], "FEMA / ORNL")
        self.assertEqual(feature["provenance"][0]["source_id"], "00000000-0000-4000-8000-000000000001")

    def test_previous_feature_bindings_are_preserved_and_reassignment_is_rejected(self) -> None:
        previous = {"feature_bindings": [{"feature_id": "connector:old", "identity_id": "stl:connector:old"}]}
        generated = {"feature_bindings": [{"feature_id": "road:new", "identity_id": "stl:road:new"}]}
        merged = merge_feature_bindings(previous, generated)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["feature_id"], "connector:old")
        conflicting = {"feature_bindings": [{"feature_id": "connector:old", "identity_id": "stl:connector:changed"}]}
        with self.assertRaises(IdentityError):
            merge_feature_bindings(previous, conflicting)


if __name__ == "__main__":
    unittest.main()
