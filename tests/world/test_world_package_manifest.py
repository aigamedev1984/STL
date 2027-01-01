import gzip
import hashlib
import json
import tempfile
import unittest
import struct

import rfc8785
import zipfile
from pathlib import Path
from unittest.mock import patch

import scripts.world.build_unified_world_package as unified_builder

from scripts.world.semantic_identity import build_identity_registry
from scripts.world.world_package_manifest import (
    WorldPackageManifestError,
    build_world_package_manifest,
    validate_world_package,
    _safe_path,
    _canonical_hash,
    _strict_json_loads,
)


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


def write_bytes(path: Path, value: bytes) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value)
    return {"file": path.name, "bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}


def make_package(root: Path, terrain_schema: str = "1.0.0") -> None:
    release_id = "stl-test-release"
    terrain_anchor = {
        "name": "Gateway Arch site-level locator",
        "source": "Library of Congress HAER MO-40",
        "source_url": "https://www.loc.gov/item/mo1124/",
        "latitude": 38.624523,
        "longitude": -90.184914,
    }
    terrain_frame = {
        "status": "provisional_not_production_world_origin" if terrain_schema == "1.0.0" else "adopted_game_coordinate_datum",
        "anchor": terrain_anchor,
        "anchor_easting": 745068.2996751404,
        "anchor_northing": 4278870.558401982,
        "anchor_transform_accuracy_m": 2.0,
        "anchor_transform_operation": "approved NAD83(2011) to UTM zone 15N operation",
        "anchor_transform_grid_manifest_sha256": "a" * 64,
        "anchor_transform_pyproj_version": "3.7.0",
        "anchor_transform_proj_version": "9.4.1",
    }
    terrain = {
        "type": "STLCitywideTerrainGrid",
        "schema_version": terrain_schema,
        "coordinate_reference": {
            "horizontal": "EPSG:6344",
            "vertical": "EPSG:5703",
            "horizontal_axis_order": ["east", "north"],
        },
        "preview_frame": terrain_frame,
        "anchor_elevation_metres": 136.374,
        "data_file": "terrain-citywide.bin.gz",
    }
    if terrain_schema == "1.0.0":
        terrain["anchor_elevation_is_vertical_normalization_only"] = True
        terrain["limitations"] = [
            "Vertical coordinates are normalized to a provisional HAER site locator, not the surveyed Arch midpoint."
        ]
    else:
        terrain_frame["anchor_source"] = "Library of Congress HAER MO-40"
        terrain_frame["anchor_precision_class"] = "site_level_locator"
        terrain_frame["survey_control"] = False
        terrain["vertical_base"] = "relative_to_game_coordinate_datum_elevation"
        terrain.update({
            "grid_registration": "pixel_center",
            "origin_reference": "centre_of_sample_at_row_0_column_0",
            "row_order": "north_to_south",
            "column_order": "west_to_east",
            "array_order": "C_row_major",
            "column_step_east_m": 20.0,
            "row_step_north_m": -20.0,
            "spacing_east": 20.0,
            "spacing_north": 20.0,
            "origin_east": 100.0,
            "origin_north": 200.0,
            "origin_east_absolute": 745168.2996751404,
            "origin_north_absolute": 4279070.558401982,
            "data_encoding": "little-endian float32 C-order row-major",
        })
    raw_terrain = struct.pack("<4f", 0.0, 1.0, 2.0, 3.0)
    compressed_terrain = gzip.compress(raw_terrain, mtime=0)
    terrain.update({
        "width": 2,
        "height": 2,
        "data_bytes": len(raw_terrain),
        "data_gzip_bytes": len(compressed_terrain),
        "data_gzip_sha256": hashlib.sha256(compressed_terrain).hexdigest(),
        "data_sha256": hashlib.sha256(raw_terrain).hexdigest(),
        "no_data_count": 0,
        "valid_pixel_count": 4,
        "elevation_min_relative_metres": 0.0,
        "elevation_max_relative_metres": 3.0,
        "source": {
            "provider": "U.S. Geological Survey 3D Elevation Program",
            "license": "US Government Public Domain",
            "catalog_intersection_candidates": ["USGS 3DEP"],
            "vertical_datums": ["NAVD88"],
        },
    })
    write_json(root / "citywide-terrain" / "terrain-citywide.json", terrain)
    (root / "citywide-terrain" / "terrain-citywide.bin.gz").write_bytes(compressed_terrain)

    layer_specs = {
        "buildings": ("citywide-building-tiles", "manifest.json", "STLCitywideBuildingTilePackage"),
        "roads": ("citywide-road-tiles", "manifest.json", "STLCitywideRoadTilePackage"),
        "green_space": ("citywide-green-space-tiles", "manifest.json", "STLCitywideGreenSpaceTilePackage"),
        "water": ("citywide-water-tiles", "manifest.json", "STLCitywideWaterTilePackage"),
        "bridges": ("citywide-bridge-inventory", "manifest.json", "STLCitywideBridgeInventory"),
        "business_semantics": ("citywide-business-semantics", "manifest.json", "STLCitywideBusinessSemanticIndex"),
        "residential_estimates": ("citywide-residential-estimates", "manifest.json", "STLCitywideResidentialEstimatePackage"),
    }
    layers = {
        "terrain": {"directory": "citywide-terrain", "manifest": "terrain-citywide.json", "source": {}, "summary": {}},
    }
    for layer_id, (directory, manifest_name, manifest_type) in layer_specs.items():
        write_json(root / directory / manifest_name, {"type": manifest_type, "schema_version": "1.0.0", "source": {}, "summary": {}})
        (root / directory / "tile-index.json").write_text('{"tiles":[]}', encoding="utf-8")
        layers[layer_id] = {"directory": directory, "manifest": manifest_name, "source": {}, "summary": {}}
    layers["address_search"] = {"status": "excluded_from_game_package"}

    preview_assets = {}
    preview_payloads = {
        "buildings": ("buildings-preview.json", b'{"features":[]}', "0.1.0", "application/json"),
        "roads": ("roads-preview.json", b'{"features":[]}', "0.1.0", "application/json"),
        "connectors": ("connectors-preview.json.gz", gzip.compress(b'{"features":[]}', mtime=0), "0.1.0", "application/gzip"),
        "semantic_graph": ("semantic-graph.json.gz", gzip.compress(b'{"nodes":[],"edges":[]}', mtime=0), "1.1.0", "application/gzip"),
        "identities": ("world-identities.json.gz", gzip.compress(b'{"schema_version":"1.2.0"}', mtime=0), "1.2.0", "application/gzip"),
        "terrain_header": ("terrain-preview.json", json.dumps({"schema_version": "0.1.0", "preview_frame": {"anchor_easting": 745068.2996751404, "anchor_northing": 4278870.558401982}}).encode("utf-8"), "0.1.0", "application/json"),
        "terrain_data": ("terrain-preview.bin.gz", gzip.compress(b"preview-terrain", mtime=0), "0.1.0", "application/gzip"),
    }
    for key, (filename, payload, schema_version, media_type) in preview_payloads.items():
        record = write_bytes(root / filename, payload)
        preview_assets[key] = {
            **record,
            "schema_version": schema_version,
            "media_type": media_type,
            "compression": "gzip" if filename.endswith(".gz") else "none",
        }
    preview = {
        "type": "STLMapAssetManifest",
        "schema_version": "1.0.0",
        "coordinate_reference": {"horizontal": "EPSG:6344", "axis_order": ["east", "north"]},
        "preview_frame": {
            "status": "temporary-display-frame-not-production-world-origin",
            "anchor": {
                "name": "Gateway Arch site-level locator",
                "source": "Library of Congress HAER MO-40",
                "latitude": 38.624523,
                "longitude": -90.184914,
            },
        },
        "assets": preview_assets,
        "summary": {"building_count": 1, "road_count": 1},
    }
    write_json(root / "map-manifest.json", preview)

    identity_registry = build_identity_registry([{
        "id": "building:microsoft:test-building-1",
        "kind": "building",
        "provenance": [{
            "provider": "Microsoft Global ML Building Footprints",
            "dataset": "building_footprints",
            "source_id": "test-building-1",
            "license": "CDLA-Permissive-2.0",
        }],
    }], release_id=release_id)
    write_json(root / "citywide-identities.json", identity_registry)
    write_json(root / "citywide-identity-build-report.json", {
        "type": "STLCitywideIdentityBuildReport",
        "release_id": release_id,
        "validation": {"identity_registry_valid": True},
        "summary_reconciliation": {"osm_poi_summary_status": "fixture_only"},
    })
    write_json(root / "world-release.json", {
        "type": "STLStaticWorldRelease",
        "schema_version": "1.0.0",
        "release_id": release_id,
        "status": "candidate_incomplete",
        "deployable": False,
        "layers": layers,
        "source_artifacts": {"source_run_id": "1", "business_run_id": "2"},
        "pipeline": {"commit": "test"},
        "coordinate_reference": {"horizontal": "EPSG:6344", "vertical": "EPSG:5703", "world_origin_status": "provisional"},
        "assets": [],
        "asset_count": 0,
        "total_asset_bytes": 0,
        "exclusions": [],
    })


class WorldPackageManifestTests(unittest.TestCase):
    def test_builds_canonical_manifest_and_excludes_address_and_preview_identity_terrain(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            manifest = build_world_package_manifest(root)
            result = validate_world_package(root)
            self.assertEqual(manifest["type"], "STLWorldPackageManifest")
            self.assertEqual(manifest["coordinate_frame"]["origin_status"], "provisional_game_coordinate_datum")
            self.assertFalse(manifest["features"]["address_lookup"])
            self.assertFalse(manifest["features"]["gameplay_overlay_included"])
            self.assertIn("persistent_identities", {item["id"] for item in manifest["components"]})
            self.assertIn("downtown_detail", {item["id"] for item in manifest["components"]})
            runtime_paths = {item["path"] for item in manifest["assets"]}
            self.assertNotIn("world-identities.json.gz", runtime_paths)
            self.assertNotIn("terrain-preview.bin.gz", runtime_paths)
            self.assertFalse(any(path.startswith("citywide-address-search/") for path in runtime_paths))
            self.assertTrue(result["valid"])

    def test_supports_explicit_adopted_terrain_schema_1_1(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root, terrain_schema="1.1.0")
            manifest = build_world_package_manifest(root)
            self.assertEqual(manifest["coordinate_frame"]["origin_status"], "adopted_game_coordinate_datum")
            self.assertEqual(manifest["quality_gates"]["coordinate_registration"], "validated_pixel_center_north_to_south_c_row_major")
            self.assertTrue(validate_world_package(root)["valid"])

    def test_rejects_inconsistent_adopted_terrain_row_registration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root, terrain_schema="1.1.0")
            terrain_path = root / "citywide-terrain" / "terrain-citywide.json"
            terrain = json.loads(terrain_path.read_text(encoding="utf-8"))
            terrain["row_order"] = "south_to_north"
            write_json(terrain_path, terrain)
            with self.assertRaisesRegex(WorldPackageManifestError, "row_order"):
                build_world_package_manifest(root)

    def test_rejects_address_search_runtime_assets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            manifest = build_world_package_manifest(root)
            manifest["assets"].append({
                "path": "citywide-address-search/addresses.json",
                "bytes": 1,
                "sha256": "a" * 64,
            })
            manifest["asset_count"] = len(manifest["assets"])
            manifest["total_asset_bytes"] += 1
            write_json(root / "world-package.json", manifest)
            with self.assertRaisesRegex(WorldPackageManifestError, "address-search"):
                validate_world_package(root)

    def test_rejects_component_dependency_cycles(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            manifest = build_world_package_manifest(root)
            components = {item["id"]: item for item in manifest["components"]}
            components["buildings"]["depends_on"] = ["roads", "persistent_identities"]
            components["roads"]["depends_on"] = ["buildings", "persistent_identities"]
            write_json(root / "world-package.json", manifest)
            with self.assertRaisesRegex(WorldPackageManifestError, "cycle"):
                validate_world_package(root)

    def test_finalizer_removes_address_search_and_builds_deterministic_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "release"
            root.mkdir()
            make_package(root)
            address_dir = root / "citywide-address-search"
            address_dir.mkdir()
            (address_dir / "address-index.json").write_text('{"addresses":[]}', encoding="utf-8")

            def fake_identity_builder(release_root: Path) -> None:
                registry = build_identity_registry([{
                    "id": "building:microsoft:test-building-1",
                    "kind": "building",
                    "provenance": [{
                        "provider": "Microsoft Global ML Building Footprints",
                        "dataset": "building_footprints",
                        "source_id": "test-building-1",
                        "license": "CDLA-Permissive-2.0",
                    }],
                }], release_id="stl-test-release")
                write_json(release_root / "citywide-identities.json", registry)
                write_json(release_root / "citywide-identity-build-report.json", {
                    "type": "STLCitywideIdentityBuildReport",
                    "release_id": "stl-test-release",
                    "validation": {"identity_registry_valid": True},
                    "summary_reconciliation": {},
                })

            archive = Path(temporary) / "final-world-package.zip"
            with patch.object(unified_builder, "_run_citywide_identity_builder", side_effect=fake_identity_builder):
                result = unified_builder.build_unified_world_package(root, archive)
            self.assertFalse(address_dir.exists())
            self.assertTrue(archive.is_file())
            self.assertFalse(result["address_search_included"])
            self.assertTrue(result["address_search_withheld"])
            self.assertTrue((root / "world-package.sha256").is_file())
            self.assertTrue((root / "world-release.sha256").is_file())
            self.assertTrue(validate_world_package(root)["valid"])

    def test_finalizer_archive_is_deterministic_and_verified(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "release"
            root.mkdir()
            make_package(root)

            def fake_identity_builder(release_root: Path) -> None:
                registry = build_identity_registry([{
                    "id": "building:microsoft:test-building-1",
                    "kind": "building",
                    "provenance": [{
                        "provider": "Microsoft Global ML Building Footprints",
                        "dataset": "building_footprints",
                        "source_id": "test-building-1",
                        "license": "CDLA-Permissive-2.0",
                    }],
                }], release_id="stl-test-release")
                write_json(release_root / "citywide-identities.json", registry)
                write_json(release_root / "citywide-identity-build-report.json", {
                    "type": "STLCitywideIdentityBuildReport",
                    "release_id": "stl-test-release",
                    "validation": {"identity_registry_valid": True},
                    "summary_reconciliation": {},
                })

            archive = Path(temporary) / "verified.zip"
            with patch.object(unified_builder, "_run_citywide_identity_builder", side_effect=fake_identity_builder):
                first = unified_builder.build_unified_world_package(root, archive)
                first_bytes = archive.read_bytes()
                second = unified_builder.build_unified_world_package(root, archive)
            self.assertEqual(first["archive_sha256"], second["archive_sha256"])
            self.assertEqual(first_bytes, archive.read_bytes())
            unified_builder._verify_archive(root, archive)

            with zipfile.ZipFile(archive, "a") as damaged:
                damaged.writestr("unexpected.txt", b"unmanifested")
            with self.assertRaisesRegex(WorldPackageManifestError, "inventory mismatch"):
                unified_builder._verify_archive(root, archive)

    def test_archive_verifier_rejects_traversal_symlinks_and_duplicate_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "release"
            root.mkdir()
            (root / "safe.txt").write_text("safe", encoding="utf-8")
            archive_path = Path(temporary) / "malicious.zip"

            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../escape.txt", b"escape")
            with self.assertRaisesRegex(WorldPackageManifestError, "unsafe"):
                unified_builder._verify_archive(root, archive_path)

            symlink_info = zipfile.ZipInfo("link")
            symlink_info.create_system = 3
            symlink_info.external_attr = 0o120777 << 16
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr(symlink_info, b"safe.txt")
            with self.assertRaisesRegex(WorldPackageManifestError, "symbolic link"):
                unified_builder._verify_archive(root, archive_path)

            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("safe.txt", b"safe")
                archive.writestr("safe.txt", b"duplicate")
            with self.assertRaisesRegex(WorldPackageManifestError, "duplicate"):
                unified_builder._verify_archive(root, archive_path)

    def test_rejects_symlinked_archive_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "release"
            root.mkdir()
            make_package(root)
            target = Path(temporary) / "protected.txt"
            target.write_text("keep", encoding="utf-8")
            link = Path(temporary) / "archive.zip"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks are unavailable on this runner")
            with self.assertRaisesRegex(WorldPackageManifestError, "cannot be a symlink"):
                unified_builder.build_unified_world_package(root, link)
            self.assertEqual(target.read_text(encoding="utf-8"), "keep")

    def test_allows_explicitly_skippable_optional_extension_component(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            manifest = build_world_package_manifest(root)
            manifest["components"].append({
                "id": "future_capability",
                "kind": "optional_extension",
                "role": "future_extension",
                "required": False,
                "runtime_enabled": True,
                "skip_if_unsupported": True,
                "priority": 0,
                "schema_version": "1.0.0",
                "manifest_path": "citywide-building-tiles/manifest.json",
                "asset_paths": ["citywide-building-tiles/manifest.json"],
                "depends_on": ["persistent_identities"],
                "runtime_policy": "Skip only when the importer does not recognize this optional extension.",
                "source": {},
                "summary": {},
            })
            manifest["build_id"] = _canonical_hash({key: value for key, value in manifest.items() if key != "build_id"})
            write_json(root / "world-package.json", manifest)
            self.assertTrue(validate_world_package(root)["valid"])

    def test_rejects_unknown_required_extension_component(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            manifest = build_world_package_manifest(root)
            manifest["components"].append({
                "id": "future_required_capability",
                "kind": "optional_extension",
                "role": "future_extension",
                "required": True,
                "runtime_enabled": True,
                "skip_if_unsupported": True,
                "priority": 0,
                "schema_version": "1.0.0",
                "manifest_path": "citywide-building-tiles/manifest.json",
                "asset_paths": ["citywide-building-tiles/manifest.json"],
                "depends_on": ["persistent_identities"],
                "runtime_policy": "Required extension.",
                "source": {},
                "summary": {},
            })
            write_json(root / "world-package.json", manifest)
            with self.assertRaisesRegex(WorldPackageManifestError, "skippable optional extension"):
                validate_world_package(root)

    def test_content_hash_uses_rfc8785_cross_language_canonicalization(self):
        self.assertEqual(
            rfc8785.dumps({"b": 1.0, "a": 1}),
            b'{"a":1,"b":1}',
        )
        self.assertEqual(
            _canonical_hash({"z": 1.0, "a": 0.000001}),
            _canonical_hash({"a": 1e-6, "z": 1}),
        )
        # JCS property ordering uses UTF-16 code units, not Unicode code points.
        self.assertEqual(
            rfc8785.dumps({"\U0001f600": 1, "\ue000": 2}),
            b'{"\xf0\x9f\x98\x80":1,"\xee\x80\x80":2}',
        )

    def test_strict_json_rejects_duplicate_keys_nonfinite_values_and_excessive_depth(self):
        for payload in ('{"a":1,"a":2}', '{"value":NaN}', '{"value":1e999}', "[" * 65 + "0" + "]" * 65):
            with self.subTest(payload=payload[:40]):
                with self.assertRaises(ValueError):
                    _strict_json_loads(payload)

    def test_validator_rejects_symlinked_directories(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "release"
            root.mkdir()
            make_package(root)
            outside = Path(temporary) / "outside"
            outside.mkdir()
            (outside / "secret.json").write_text('{"secret":true}', encoding="utf-8")
            link = root / "linked-directory"
            try:
                link.symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Directory symlinks are unavailable on this runner")
            with self.assertRaisesRegex(WorldPackageManifestError, "symlink"):
                validate_world_package(root)

    def test_rejects_windows_invalid_and_noncanonical_asset_paths(self):
        for path in ("CON/tile.json", "folder/NUL.bin", "folder/name. ", "folder\\tile.json", "folder/name?.json", "folder\\u0065\\u0301.json"):
            with self.subTest(path=path):
                with self.assertRaises(WorldPackageManifestError):
                    _safe_path(path, "test path")

    def test_rejects_manifest_changes_without_recomputing_content_build_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            manifest = build_world_package_manifest(root)
            manifest["coverage"]["context_policy"] = "tampered"
            write_json(root / "world-package.json", manifest)
            with self.assertRaisesRegex(WorldPackageManifestError, "build ID does not match"):
                validate_world_package(root)

    def test_rejects_runtime_asset_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            build_world_package_manifest(root)
            (root / "citywide-building-tiles" / "tile-index.json").write_text('{"tiles":[{"id":"tampered"}]}', encoding="utf-8")
            with self.assertRaisesRegex(WorldPackageManifestError, "integrity mismatch"):
                validate_world_package(root)


if __name__ == "__main__":
    unittest.main()
