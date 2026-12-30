from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from shapely.geometry import LineString, Polygon, shape
from pyproj import Transformer

from scripts.research.build_road_corridor_ir import build_road_corridor_ir
from scripts.world.compile_citywide_microsoft_building_tiles import _transformer
from scripts.research.build_road_surface_components import (
    RoadSurfaceComponentError,
    _triangulate_polygon,
    build_road_surface_components,
    validate_road_surface_components,
)
from tests.research.test_build_road_corridor_ir import _write_export


def _feature(object_id, node_ids, coordinates):
    return {
        "type": "Feature",
        "id": f"osm:way:{object_id}:line",
        "properties": {
            "source_object_type": "way",
            "source_object_id": str(object_id),
            "geometry_role": "line",
            "layers": ["transportation"],
            "way_node_ids": node_ids,
            "way_node_alignment": True,
            "tags": {"highway": "residential"},
        },
        "geometry": {"type": "LineString", "coordinates": coordinates},
    }


def _write_crossing_without_shared_node_export(root: Path):
    center = [-90.184914, 38.624523]
    features = [
        _feature(3001, [1, 2, 3], [[-90.1851, 38.624523], center, [-90.1847, 38.624523]]),
        _feature(3002, [4, 5, 6], [[-90.184914, 38.62435], center, [-90.184914, 38.6247]]),
    ]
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
        "source": {"url": "https://example.invalid/test.osm.pbf", "downloaded_at_utc": "2026-12-30T00:00:00Z", "sha256": "test-pbf-sha"},
        "extract": {"sha256": "test-extract-sha"},
        "assets": {"features": {"path": asset.name, "feature_count": len(features), "compressed_sha256": digest}},
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def _write_fully_overlapped_export(root: Path):
    _, anchor_e, anchor_n = _transformer()
    inverse = Transformer.from_crs("EPSG:6344", "OGC:CRS84", always_xy=True, allow_ballpark=False, only_best=True)
    def geo(x, y):
        return inverse.transform(anchor_e + x, anchor_n + y)
    features = [
        _feature(5001, [51, 52, 53], [geo(400.0, 250.0), geo(450.0, 250.0), geo(600.0, 250.0)]),
        _feature(5002, [61, 62], [geo(450.0, 249.5), geo(450.0, 250.5)]),
    ]
    features[0]["properties"]["tags"] = {"highway": "primary"}
    features[1]["properties"]["tags"] = {"highway": "residential"}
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
        "source": {"url": "https://example.invalid/contained-overlap.osm.pbf", "downloaded_at_utc": "2026-12-30T00:00:00Z", "sha256": "contained-overlap-pbf-sha"},
        "extract": {"sha256": "contained-overlap-extract-sha"},
        "assets": {"features": {"path": asset.name, "feature_count": len(features), "compressed_sha256": digest}},
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def _write_tile_boundary_export(root: Path):
    forward, anchor_e, anchor_n = _transformer()
    inverse = Transformer.from_crs("EPSG:6344", "OGC:CRS84", always_xy=True, allow_ballpark=False, only_best=True)
    coordinates = [
        inverse.transform(anchor_e + x, anchor_n + 250.0)
        for x in (400.0, 500.0, 600.0)
    ]
    feature = _feature(4001, [11, 12, 13], coordinates)
    payload = json.dumps(feature, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    asset = root / "features.jsonl.gz"
    with asset.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as stream:
            stream.write(payload)
    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    manifest = {
        "provider": "OpenStreetMap contributors",
        "license": "ODbL-1.0",
        "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
        "source": {"url": "https://example.invalid/tile-seam.osm.pbf", "downloaded_at_utc": "2026-12-30T00:00:00Z", "sha256": "tile-seam-pbf-sha"},
        "extract": {"sha256": "tile-seam-extract-sha"},
        "assets": {"features": {"path": asset.name, "feature_count": 1, "compressed_sha256": digest}},
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class RoadSurfaceComponentTests(unittest.TestCase):
    def _build_connected_ir(self, root: Path) -> Path:
        source = root / "source"
        source.mkdir()
        _write_export(source)
        ir = root / "ir"
        build_road_corridor_ir(source, ir)
        return ir

    def test_same_grade_corridors_union_and_cross_grade_groups_stay_separate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ir = self._build_connected_ir(root)
            output = root / "surfaces"
            result = build_road_surface_components(ir, output, maximum_tiles=4)
            validation = validate_road_surface_components(output)
            with gzip.open(output / "surfaces.jsonl.gz", "rt", encoding="utf-8") as stream:
                surfaces = [json.loads(line) for line in stream]
            with gzip.open(output / "excluded-corridors.jsonl.gz", "rt", encoding="utf-8") as stream:
                excluded = [json.loads(line) for line in stream]

        summary = result["manifest"]["summary"]
        self.assertEqual(validation["status"], "passed")
        self.assertEqual(summary["same_grade_overlap_conflict_count"], 0)
        self.assertEqual(summary["quarantined_surface_count"], 0)
        performance = result["manifest"]["performance"]
        self.assertGreaterEqual(performance["total_seconds"], 0)
        self.assertGreater(performance["peak_rss_mb"], 0)
        measured_phases = sum(
            performance[key] for key in (
                "source_read_seconds",
                "topology_and_buffer_seconds",
                "surface_union_and_triangulation_seconds",
                "overlap_detection_seconds",
                "conflict_cutout_retriangulation_seconds",
                "asset_write_seconds",
            )
        )
        self.assertLessEqual(measured_phases, performance["total_seconds"] + 0.1)
        self.assertEqual(summary["excluded_non_operational_corridor_count"], 1)
        self.assertEqual(summary["selected_tile_count"], summary["indexed_tile_count"])
        self.assertTrue(summary["full_city_tile_coverage"])
        self.assertEqual(summary["accounted_surface_eligible_corridor_count"], summary["surface_eligible_corridor_count"])
        self.assertEqual(summary["unaccounted_surface_eligible_corridor_count"], 0)
        self.assertTrue(summary["surface_corridor_accounting_complete"])
        self.assertEqual(summary["empty_selected_tile_count"], 0)
        self.assertEqual(excluded[0]["source_corridor_id"], "osm:way:1007")
        self.assertEqual(excluded[0]["reason"], "non_operational_road_status")
        by_class = {item["grade_classification"]: item for item in surfaces}
        self.assertEqual(set(by_class), {"ground", "bridge", "ambiguous"})
        self.assertEqual(len(by_class["ground"]["source_corridor_ids"]), 3)
        self.assertEqual(len(by_class["bridge"]["source_corridor_ids"]), 1)
        self.assertEqual(len(by_class["ambiguous"]["source_corridor_ids"]), 1)
        self.assertEqual(by_class["ground"]["status"], "valid")
        self.assertEqual(by_class["bridge"]["status"], "valid")
        self.assertEqual(by_class["ambiguous"]["status"], "valid")
        self.assertEqual(len(by_class["ground"]["triangles"]) > 0, True)

    def test_same_grade_overlap_without_shared_source_topology_quarantines_only_local_region(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            _write_crossing_without_shared_node_export(source)
            ir = root / "ir"
            build_road_corridor_ir(source, ir)
            output = root / "surfaces"
            result = build_road_surface_components(ir, output, maximum_tiles=1)
            validate_road_surface_components(output)

            with gzip.open(output / "surfaces.jsonl.gz", "rt", encoding="utf-8") as stream:
                surfaces = [json.loads(line) for line in stream]
            with gzip.open(output / "overlap-conflicts.jsonl.gz", "rt", encoding="utf-8") as stream:
                conflicts = [json.loads(line) for line in stream]
            with gzip.open(output / "quarantine.jsonl.gz", "rt", encoding="utf-8") as stream:
                quarantined_regions = [json.loads(line) for line in stream]

        self.assertEqual(result["manifest"]["summary"]["same_grade_overlap_conflict_count"], 1)
        self.assertEqual(result["manifest"]["summary"]["quarantined_surface_count"], 0)
        self.assertEqual(result["manifest"]["summary"]["quarantined_region_count"], 1)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(len(quarantined_regions), 1)
        self.assertGreater(conflicts[0]["overlap_area_m2"], 0)
        self.assertTrue(all(item["status"] == "valid" for item in surfaces))
        self.assertTrue(all(item["triangles"] for item in surfaces))
        conflict_geometry = shape(conflicts[0]["geometry"])
        safe_geometries = [shape(item["polygon"]) for item in surfaces]
        self.assertTrue(all(geometry.intersection(conflict_geometry).area <= 1e-8 for geometry in safe_geometries))
        self.assertLessEqual(safe_geometries[0].intersection(safe_geometries[1]).area, 1e-8)

    def test_fully_overlapped_surface_is_removed_without_losing_other_surface(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            _write_fully_overlapped_export(source)
            ir = root / "ir"
            build_road_corridor_ir(source, ir)
            output = root / "surfaces"
            result = build_road_surface_components(ir, output, maximum_tiles=1)
            validate_road_surface_components(output)
            with gzip.open(output / "surfaces.jsonl.gz", "rt", encoding="utf-8") as stream:
                surfaces = [json.loads(line) for line in stream]
            with gzip.open(output / "quarantine.jsonl.gz", "rt", encoding="utf-8") as stream:
                quarantined = [json.loads(line) for line in stream]

        fully_removed = [item for item in surfaces if item["status"] == "fully_quarantined"]
        valid = [item for item in surfaces if item["status"] == "valid"]
        self.assertEqual(result["manifest"]["summary"]["quarantined_surface_count"], 1)
        self.assertEqual(result["manifest"]["summary"]["quarantined_region_count"], 1)
        self.assertEqual(len(fully_removed), 1)
        self.assertEqual(len(valid), 1)
        self.assertEqual(fully_removed[0]["source_corridor_ids"], [])
        self.assertEqual(fully_removed[0]["triangles"], [])
        self.assertEqual(valid[0]["source_corridor_ids"], ["osm:way:5001"])
        self.assertEqual(valid[0]["triangulation"]["hole_count"], 1)
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(set(quarantined[0]["source_corridor_ids"]), {"osm:way:5001", "osm:way:5002"})

    def test_adjacent_tile_surface_clips_share_exact_boundary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            _write_tile_boundary_export(source)
            ir = root / "ir"
            build_road_corridor_ir(source, ir)
            output = root / "surfaces"
            result = build_road_surface_components(ir, output, maximum_tiles=2)
            validate_road_surface_components(output)
            with gzip.open(output / "surfaces.jsonl.gz", "rt", encoding="utf-8") as stream:
                surfaces = [json.loads(line) for line in stream]

        by_tile = {
            tile_id: shape({
                "type": surface["polygon"]["type"],
                "coordinates": surface["polygon"]["coordinates"],
            })
            for tile_id in ("0:0", "1:0")
            for surface in surfaces if surface["tile_id"] == tile_id
        }
        self.assertEqual(set(by_tile), {"0:0", "1:0"})
        boundary = LineString([(500.0, 0.0), (500.0, 500.0)])
        left_cut = by_tile["0:0"].intersection(boundary)
        right_cut = by_tile["1:0"].intersection(boundary)
        self.assertGreater(left_cut.length, 0)
        self.assertTrue(left_cut.equals(right_cut))
        self.assertEqual(result["manifest"]["summary"]["same_grade_overlap_conflict_count"], 0)

    def test_constrained_triangulation_preserves_polygon_hole(self):
        polygon = Polygon(
            [(0, 0), (40, 0), (40, 30), (0, 30), (0, 0)],
            [[(12, 8), (28, 8), (28, 22), (12, 22), (12, 8)]],
        )
        triangles, metrics = _triangulate_polygon(polygon)
        self.assertEqual(metrics["hole_count"], 1)
        self.assertGreater(len(triangles), 0)
        self.assertAlmostEqual(metrics["triangle_area_m2"], polygon.area, places=7)
        self.assertEqual(metrics["outside_area_m2"], 0.0)

    def test_outputs_are_deterministic(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ir = self._build_connected_ir(root)
            first, second = root / "first", root / "second"
            build_road_surface_components(ir, first, maximum_tiles=4)
            build_road_surface_components(ir, second, maximum_tiles=4)
            for name in ("surfaces.jsonl.gz", "overlap-conflicts.jsonl.gz", "quarantine.jsonl.gz", "excluded-corridors.jsonl.gz"):
                self.assertEqual(
                    hashlib.sha256((first / name).read_bytes()).hexdigest(),
                    hashlib.sha256((second / name).read_bytes()).hexdigest(),
                )

    def test_rejects_modified_surface_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ir = self._build_connected_ir(root)
            output = root / "surfaces"
            build_road_surface_components(ir, output, maximum_tiles=4)
            manifest_path = output / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["summary"]["surface_count"] += 1
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(RoadSurfaceComponentError):
                validate_road_surface_components(output)


if __name__ == "__main__":
    unittest.main()
