from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from pyproj import CRS, Transformer

from scripts.world.compile_citywide_microsoft_building_tiles import PREVIEW_ANCHOR, TARGET_CRS, _transformer
from scripts.world.compile_citywide_osm_road_tiles import (
    CitywideRoadTileError,
    compile_citywide_road_tiles,
    validate_citywide_road_tile_package,
)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def write_source(root: Path, *, inconsistent_node: bool = False) -> None:
    forward, anchor_e, anchor_n = _transformer()
    inverse = Transformer.from_crs(
        CRS.from_user_input(TARGET_CRS), CRS.from_user_input("OGC:CRS84"),
        always_xy=True, allow_ballpark=False, only_best=True,
    )

    def geographic(east: float, north: float) -> list[float]:
        lon, lat = inverse.transform(anchor_e + east, anchor_n + north, errcheck=True)
        return [float(lon), float(lat)]

    definitions = [
        (10, [1, 2, 3], [(490, 100), (500, 100), (510, 100)], "residential", "Main Street"),
        (11, [3, 4], [(510, 100), (510, 110)], "service", None),
        (12, [3, 5], [(510, 100), (510, 90)], "footway", None),
        (13, [10, 11], [(1000, 100), (1010, 100)], "footway", "Park Path"),
    ]
    features = []
    for way_id, node_ids, positions, highway, name in definitions:
        if inconsistent_node and way_id == 11:
            positions = [(510.2, 100), (510, 110)]
        tags = {"highway": highway}
        if name:
            tags["name"] = name
        coords = [geographic(*position) for position in positions]
        features.append({
            "type": "Feature",
            "id": f"osm:way:{way_id}:line",
            "properties": {
                "source_provider": "OpenStreetMap contributors",
                "source_license": "ODbL-1.0",
                "source_collection": "osm_geometry",
                "source_feature_id": f"osm:way:{way_id}",
                "source_object_type": "way",
                "source_object_id": str(way_id),
                "source_version": 1,
                "source_timestamp": "2026-12-28T00:00:00Z",
                "geometry_role": "line",
                "geometry_type": "LineString",
                "layers": ["transportation"],
                "boundary_relation": "inside",
                "way_node_ids": node_ids,
                "way_node_alignment": True,
                "tags": tags,
            },
            "geometry": {"type": "LineString", "coordinates": coords},
        })
    root.mkdir(parents=True, exist_ok=True)
    raw = b"".join(canonical(feature) + b"\n" for feature in features)
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    (root / "features.jsonl.gz").write_bytes(compressed)
    (root / "manifest.json").write_text(json.dumps({
        "schema_version": "1.0.0",
        "provider": "OpenStreetMap contributors",
        "license": "ODbL-1.0",
        "source": {
            "url": "https://download.geofabrik.de/north-america/us/missouri/missouri-latest.osm.pbf",
            "last_modified": "Mon, 28 Dec 2026 23:59:29 GMT",
            "sha256": "a" * 64,
        },
        "extract": {"sha256": "b" * 64},
        "boundary": {
            "geoid": "29510",
            "context_margin_m": 1500.0,
            "boundary_relation_uncertainty_m": 4.0,
        },
        "assets": {
            "features": {
                "path": "features.jsonl.gz",
                "feature_count": len(features),
                "compressed_sha256": hashlib.sha256(compressed).hexdigest(),
            }
        },
    }, indent=2), encoding="utf-8")


class CitywideOSMRoadTileTests(unittest.TestCase):
    def test_compiles_cross_tile_road_fragments_and_separate_topology(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, package = root / "source", root / "package"
            write_source(source)
            result = compile_citywide_road_tiles(source, package)
            validation = validate_citywide_road_tile_package(package, source)

            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["source_way_count"], 4)
            self.assertEqual(result["unique_osm_node_count"], 7)
            self.assertEqual(result["tile_count"], 3)
            self.assertEqual(result["fragment_count"], 5)
            self.assertEqual(result["junction_count"], 1)
            self.assertEqual(validation["source_way_count"], 4)
            self.assertEqual(validation["topology_node_reference_count"], 9)
            self.assertTrue(validation["source_snapshot_verified"])

            index = json.loads((package / "road-tile-index.json").read_text())
            catalog_asset = index["assets"]["feature_catalog"]
            catalog = [
                json.loads(line) for line in gzip.decompress(
                    (package / catalog_asset["file"]).read_bytes()
                ).splitlines()
            ]
            crossing = next(item for item in catalog if item["id"] == "osm:way:10")
            self.assertEqual(len(crossing["tile_ids"]), 2)
            self.assertEqual(crossing["fragment_count"], 2)

            left_id, right_id = sorted(crossing["tile_ids"])
            tile_entries = {item["tile_id"]: item for item in index["tiles"]}
            left = json.loads(gzip.decompress((package / tile_entries[left_id]["geometry_asset"]["file"]).read_bytes()))
            right = json.loads(gzip.decompress((package / tile_entries[right_id]["geometry_asset"]["file"]).read_bytes()))
            left_fragment = next(item for item in left["features"] if item["source_way_id"] == "osm:way:10")
            right_fragment = next(item for item in right["features"] if item["source_way_id"] == "osm:way:10")
            self.assertAlmostEqual(left_fragment["geometry"]["coordinates"][-1][0], 500.0, places=5)
            self.assertAlmostEqual(right_fragment["geometry"]["coordinates"][0][0], 500.0, places=5)

            junction_tile = tile_entries["preview-roads/1/0"]
            junction_payload = json.loads(gzip.decompress(
                (package / junction_tile["geometry_asset"]["file"]).read_bytes()
            ))
            self.assertEqual(len(junction_payload["junctions"]), 1)
            junction = junction_payload["junctions"][0]
            self.assertEqual(junction["id"], "osm:junction:3")
            self.assertAlmostEqual(junction["position_local_m"][0], 510.0, places=4)
            self.assertAlmostEqual(junction["position_local_m"][1], 100.0, places=4)
            self.assertEqual(junction["connecting_way_count"], 3)
            self.assertEqual(junction["road_class"], "residential")
            self.assertGreaterEqual(len(junction["polygon_local_m"]), 3)
            self.assertLessEqual(len(junction["polygon_local_m"]), 16)
            self.assertTrue(all(len(point) == 2 for point in junction["polygon_local_m"]))
            self.assertGreater(max(point[0] for point in junction["polygon_local_m"]) - min(point[0] for point in junction["polygon_local_m"]), 0)

    def test_rejects_shared_osm_node_with_inconsistent_projected_position(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, package = root / "source", root / "package"
            write_source(source, inconsistent_node=True)
            with self.assertRaisesRegex(CitywideRoadTileError, "inconsistent projected positions"):
                compile_citywide_road_tiles(source, package)

    def test_validator_rejects_corrupt_tile_asset(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, package = root / "source", root / "package"
            write_source(source)
            compile_citywide_road_tiles(source, package)
            manifest = json.loads((package / "manifest.json").read_text())
            asset = manifest["tiles"][0]["geometry_asset"]
            path = package / asset["file"]
            path.write_bytes(path.read_bytes() + b"corrupt")
            with self.assertRaisesRegex(CitywideRoadTileError, "compressed byte count or SHA-256 mismatch"):
                validate_citywide_road_tile_package(package)

    def test_deterministic_index_and_asset_hashes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            write_source(source)
            first, second = root / "first", root / "second"
            a = compile_citywide_road_tiles(source, first)
            b = compile_citywide_road_tiles(source, second)
            self.assertEqual(a["index_sha256"], b["index_sha256"])
            self.assertEqual(
                (first / "road-tile-index.json").read_bytes(),
                (second / "road-tile-index.json").read_bytes(),
            )


if __name__ == "__main__":
    unittest.main()
