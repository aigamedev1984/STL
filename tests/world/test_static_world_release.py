from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.world.package_static_world_release import (
    StaticWorldPackageError,
    package_static_world_release,
)


ANCHOR = [745000.0, 4278000.0]
BUILDING_INDEX_SHA = "a" * 64
OSM_SHA = "b" * 64


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class StaticWorldReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.preview = self.root / "preview"
        self.source = self.root / "source"
        self.business = self.root / "business"
        self.residential_manifest = self.root / "residential.json"
        self._build_fixture()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _build_fixture(self) -> None:
        self.preview.mkdir()
        write_json(self.preview / "map-manifest.json", {
            "type": "STLMapAssetManifest",
            "schema_version": "1.0.0",
            "summary": {"building_count": 1},
        })
        (self.preview / "preview-buildings.json").write_text("{}", encoding="utf-8")

        specs = [
            ("citywide-terrain", "terrain-citywide.json", "STLCitywideTerrainGrid", "terrain"),
            ("citywide-building-tiles", "manifest.json", "STLPreviewBuildingTileIndex", "buildings"),
            ("citywide-road-tiles", "manifest.json", "STLPreviewRoadTileIndex", "roads"),
            ("citywide-green-space-tiles", "manifest.json", "STLCitywideGreenSpaceTileIndex", "green_space"),
            ("citywide-water-tiles", "manifest.json", "STLCitywideWaterTileIndex", "water"),
            ("citywide-bridge-inventory", "manifest.json", "STLCitywideBridgeInventory", "bridges"),
        ]
        for directory, manifest_name, kind, layer_id in specs:
            frame = (
                {"anchor_easting": ANCHOR[0], "anchor_northing": ANCHOR[1]}
                if layer_id == "terrain"
                else {"anchor_projected_m": ANCHOR, "status": "temporary-simulation-frame-not-production-world-origin"}
            )
            coordinate_reference = (
                {"horizontal": "EPSG:6344", "vertical": "EPSG:5703"}
                if layer_id == "terrain"
                else {"projected": "EPSG:6344", "units": "metres", "axis_order": ["east", "north"]}
            )
            source = {"provider": "fixture"}
            if layer_id == "roads":
                source["source_pbf_sha256"] = OSM_SHA
            if layer_id in {"green_space", "water", "bridges"}:
                source["source_snapshot_sha256"] = OSM_SHA
            manifest = {
                "type": kind,
                "schema_version": "1.0.0",
                "coordinate_reference": coordinate_reference,
                "preview_frame": frame,
                "source": source,
                "summary": {"tile_count": 1},
            }
            if layer_id == "buildings":
                manifest["index_sha256"] = BUILDING_INDEX_SHA
            layer_dir = self.source / directory
            write_json(layer_dir / manifest_name, manifest)
            (layer_dir / "one-tile.json.gz").write_bytes(b"fixture")

        # A raw source tree is deliberately present in the input artifact. It must not be copied.
        raw_source = self.source / "source" / "osm"
        raw_source.mkdir(parents=True)
        (raw_source / "missouri.osm.pbf").write_bytes(b"raw source data")

        self.business.mkdir()
        write_json(self.business / "manifest.json", {
            "type": "STLCitywideBusinessSemanticIndex",
            "schema_version": "1.0.0",
            "source": {"building_tile_index_sha256": BUILDING_INDEX_SHA},
            "license": {"additional_terms": ["City Assessor dataset terms"]},
        })
        write_json(self.residential_manifest, {
            "status": "research_only_not_measured_or_runtime_approved",
            "policy": {"automatic_runtime_approval": False},
        })

    def _package(self, suffix: str = "one") -> tuple[Path, Path, dict]:
        output = self.root / f"output-{suffix}"
        archive = self.root / f"world-{suffix}.zip"
        result = package_static_world_release(
            preview_data_dir=self.preview,
            source_package_dir=self.source,
            business_semantics_dir=self.business,
            residential_estimates_manifest=self.residential_manifest,
            output_dir=output,
            archive_path=archive,
            release_id="stl-world-2026-12-31-test",
            source_run_id="123456",
            business_run_id="654321",
            source_run_sha="d" * 40,
            business_run_sha="e" * 40,
        )
        return output, archive, result

    def test_builds_incomplete_candidate_from_static_tiles_only(self) -> None:
        output, archive, result = self._package()
        self.assertFalse(result["deployable"])
        self.assertEqual(result["status"], "candidate_incomplete")
        self.assertTrue((output / "citywide-building-tiles" / "manifest.json").is_file())
        self.assertTrue((output / "citywide-terrain" / "terrain-citywide.json").is_file())
        self.assertFalse((output / "source").exists())
        self.assertFalse((output / "citywide-business-semantics").exists())
        self.assertFalse((output / "citywide-residential-estimates").exists())
        self.assertTrue(archive.is_file())
        release = json.loads((output / "world-release.json").read_text(encoding="utf-8"))
        self.assertFalse(release["deployable"])
        self.assertIn("business_semantics", release["layers"])
        self.assertEqual(release["layers"]["business_semantics"]["status"], "withheld_pending_redistribution_review")
        with zipfile.ZipFile(archive) as package:
            names = set(package.namelist())
            self.assertNotIn("source/osm/missouri.osm.pbf", names)
            self.assertIn("world-release.json", names)
            self.assertIn("citywide-road-tiles/manifest.json", names)

    def test_rejects_business_semantics_from_different_building_snapshot(self) -> None:
        write_json(self.business / "manifest.json", {
            "type": "STLCitywideBusinessSemanticIndex",
            "schema_version": "1.0.0",
            "source": {"building_tile_index_sha256": "c" * 64},
        })
        with self.assertRaisesRegex(StaticWorldPackageError, "does not match"):
            self._package()

    def test_rejects_misaligned_layer_anchor(self) -> None:
        path = self.source / "citywide-water-tiles" / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["preview_frame"]["anchor_projected_m"][0] += 0.02
        write_json(path, manifest)
        with self.assertRaisesRegex(StaticWorldPackageError, "anchor differs"):
            self._package()

    def test_rejects_residential_estimates_marked_runtime_approved_without_review(self) -> None:
        write_json(self.residential_manifest, {
            "status": "runtime_approved",
            "policy": {"automatic_runtime_approval": True},
        })
        with self.assertRaisesRegex(StaticWorldPackageError, "status changed"):
            self._package()

    def test_rejects_nested_preview_directory_to_prevent_raw_data_copy(self) -> None:
        (self.preview / "unexpected-source").mkdir()
        with self.assertRaisesRegex(StaticWorldPackageError, "flat regular files"):
            self._package()

    def test_archive_is_byte_deterministic(self) -> None:
        _, first_archive, _ = self._package("first")
        _, second_archive, _ = self._package("second")
        self.assertEqual(first_archive.read_bytes(), second_archive.read_bytes())


if __name__ == "__main__":
    unittest.main()
