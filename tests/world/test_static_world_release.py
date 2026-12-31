from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import struct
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
        self.business = self.root / "business-reference"
        self.business_open = self.root / "business-open"
        self.places = self.root / "places"
        self.residential_manifest = self.root / "residential.json"
        self.residential_dir = self.root / "residential-package"
        self.address_dir = self.root / "address-package"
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
                {"horizontal": "EPSG:6344", "vertical": "EPSG:5703", "horizontal_axis_order": ["east", "north"]}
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
            if layer_id == "terrain":
                layer_dir.mkdir(parents=True, exist_ok=True)
                raw = struct.pack("<4f", 0.0, 1.0, 2.0, 3.0)
                compressed = gzip.compress(raw, mtime=0)
                manifest.update({
                    "schema_version": "1.1.0",
                    "width": 2, "height": 2, "data_file": "terrain-citywide.bin.gz",
                    "data_bytes": len(raw), "data_gzip_bytes": len(compressed),
                    "data_sha256": hashlib.sha256(raw).hexdigest(),
                    "data_gzip_sha256": hashlib.sha256(compressed).hexdigest(),
                    "no_data_count": 0, "valid_pixel_count": 4,
                    "elevation_min_relative_metres": 0.0, "elevation_max_relative_metres": 3.0,
                    "source": {
                        "provider": "U.S. Geological Survey 3D Elevation Program",
                        "license": "US Government Public Domain",
                        "catalog_intersection_candidates": [{"name": "MO_SaintLouis_2017"}],
                        "vertical_datums": ["NAVD88"],
                    },
                    "preview_frame": {
                        "status": "adopted_game_coordinate_datum",
                        "anchor_precision_class": "site_level_locator",
                        "anchor_source": "Library of Congress HAER MO-40",
                        "survey_control": False,
                        "anchor_transform_accuracy_m": 2.0,
                        "anchor_transform_operation": "axis order change + approved NAD83(2011) to UTM zone 15N operation",
                        "anchor_transform_grid_manifest_sha256": "a" * 64,
                        "anchor_transform_pyproj_version": "3.7.0",
                        "anchor_easting": ANCHOR[0], "anchor_northing": ANCHOR[1],
                    },
                    "grid_registration": "pixel_center",
                    "origin_reference": "centre_of_sample_at_row_0_column_0",
                    "row_order": "north_to_south", "column_order": "west_to_east",
                    "array_order": "C_row_major",
                    "column_step_east_m": 1.0, "row_step_north_m": -1.0,
                    "spacing_east": 1.0, "spacing_north": 1.0,
                    "origin_east": 1.0, "origin_north": 1.0,
                    "origin_east_absolute": ANCHOR[0] + 1.0,
                    "origin_north_absolute": ANCHOR[1] + 1.0,
                    "data_encoding": "gzip-compressed little-endian float32 C-order row-major; row 0 is northmost and columns increase eastward",
                    "vertical_base": "relative_to_game_coordinate_datum_elevation",
                })
                (layer_dir / "terrain-citywide.bin.gz").write_bytes(compressed)
            write_json(layer_dir / manifest_name, manifest)
            (layer_dir / "one-tile.json.gz").write_bytes(b"fixture")

        # A raw source tree is deliberately present in the input artifact. It must not be copied.
        raw_source = self.source / "source" / "osm"
        raw_source.mkdir(parents=True)
        (raw_source / "missouri.osm.pbf").write_bytes(b"raw source data")
        write_json(raw_source / "manifest.json", {"license": "ODbL-1.0", "source": {"sha256": OSM_SHA}})
        osm_manifest_sha = hashlib.sha256((raw_source / "manifest.json").read_bytes()).hexdigest()

        self.business.mkdir()
        self.business_open.mkdir()
        self.places.mkdir()
        places_manifest = {"type": "STLCitywideOverturePlacesSnapshot", "schema_version": "1.0.0"}
        write_json(self.places / "manifest.json", places_manifest)
        places_manifest_sha = hashlib.sha256((self.places / "manifest.json").read_bytes()).hexdigest()
        write_json(self.business / "manifest.json", {
            "type": "STLCitywideBusinessSemanticIndex",
            "schema_version": "1.0.0",
            "source": {
                "building_tile_index_sha256": BUILDING_INDEX_SHA,
                "places_manifest_sha256": places_manifest_sha,
            },
        })

        feature = {
            "id": "microsoft:fixture:building-1",
            "places": [],
            "assessor_game_categories": [],
            "zoning_primary_category": None,
            "zoning_categories": [],
            "zoning_districts": [],
        }
        raw_tile = (json.dumps({
            "type": "STLCitywideBusinessSemanticTile",
            "schema_version": "1.0.0",
            "tile_id": "business/0/0",
            "feature_count": 1,
            "features": [feature],
        }, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        compressed_tile = gzip.compress(raw_tile, mtime=0)
        tile_path = self.business_open / "tiles" / "business_0_0.json.gz"
        tile_path.parent.mkdir(parents=True)
        tile_path.write_bytes(compressed_tile)
        tile_entry = {
            "tile_id": "business/0/0",
            "tile_x": 0,
            "tile_y": 0,
            "bounds_local_m": [0.0, 0.0, 500.0, 500.0],
            "feature_count": 1,
            "asset": {
                "file": "tiles/business_0_0.json.gz",
                "bytes": len(compressed_tile),
                "sha256": hashlib.sha256(compressed_tile).hexdigest(),
                "uncompressed_bytes": len(raw_tile),
                "uncompressed_sha256": hashlib.sha256(raw_tile).hexdigest(),
                "compression": "gzip",
            },
        }
        coordinate_reference = {
            "projected": "EPSG:6344",
            "units": "metres",
            "axis_order": ["east", "north"],
            "preview_anchor_projected_m": ANCHOR,
        }
        license_metadata = {
            "additional_terms": [],
            "source_licenses": ["ODbL-1.0", "CDLA-Permissive-2.0", "Apache-2.0", "CC0-1.0"],
        }
        summary = {
            "city_building_count": 1,
            "tile_count": 1,
            "buildings_with_assessor_use": 0,
            "buildings_with_zoning": 0,
        }
        index = {
            "type": "STLCitywideBusinessSemanticIndex",
            "schema_version": "1.0.0",
            "coordinate_reference": coordinate_reference,
            "license": license_metadata,
            "summary": summary,
            "tiles": [tile_entry],
        }
        index_bytes = (json.dumps(index, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        (self.business_open / "business-tile-index.json").write_bytes(index_bytes)
        manifest = {
            **index,
            "source": {
                "building_tile_index_sha256": BUILDING_INDEX_SHA,
                "places_manifest_sha256": places_manifest_sha,
                "osm_manifest_sha256": osm_manifest_sha,
            },
            "assets": {"tiles": [tile_entry]},
            "index_sha256": hashlib.sha256(index_bytes).hexdigest(),
        }
        write_json(self.business_open / "manifest.json", manifest)
        write_json(self.residential_manifest, {
            "status": "research_only_not_measured_or_runtime_approved",
            "policy": {"automatic_runtime_approval": False},
        })
        self.residential_dir.mkdir()
        residential_index = {
            "type": "STLResidentialEstimateTileIndex",
            "schema_version": "1.0.0",
            "tiles": [],
            "summary": {"tile_count": 0, "feature_count": 0},
        }
        residential_index_bytes = (json.dumps(residential_index, sort_keys=True) + "\n").encode("utf-8")
        (self.residential_dir / "residential-estimate-tile-index.json").write_bytes(residential_index_bytes)
        write_json(self.residential_dir / "manifest.json", {
            **residential_index,
            "source": {"license": "ODbL-1.0"},
            "package_status": "approximate_residential_layer_separate_from_observed_source_layers",
            "runtime_height_policy": "estimated_residential heights are low-confidence rendering priors, not measured building heights",
            "index_sha256": hashlib.sha256(residential_index_bytes).hexdigest(),
        })
        self.address_dir.mkdir()
        address_source = {
            "provider": "OpenStreetMap",
            "source_snapshot_sha256": OSM_SHA,
            "osm_manifest_sha256": osm_manifest_sha,
            "license": "ODbL-1.0",
            "attribution": "© OpenStreetMap contributors",
        }
        address_index = {
            "type": "STLCitywideAddressSearchIndex",
            "schema_version": "1.0.0",
            "source": address_source,
            "coordinate_reference": {
                "coordinates": "OGC:CRS84",
                "axis_order": ["longitude", "latitude"],
            },
            "summary": {"record_count": 1},
            "records": [{
                "base_key_sha256": "f" * 64,
                "unit_key_sha256": None,
                "source_feature_id": "osm:way:77",
                "geometry_role": "area",
                "boundary_relation": "inside",
                "longitude": -90.2,
                "latitude": 38.6,
            }],
        }
        address_raw = (json.dumps(address_index, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        (self.address_dir / "address-search-index.json").write_bytes(address_raw)
        write_json(self.address_dir / "manifest.json", {
            "type": "STLCitywideAddressSearchPackage",
            "schema_version": "1.0.0",
            "source": address_source,
            "coordinate_reference": {
                "coordinates": "OGC:CRS84",
                "axis_order": ["longitude", "latitude"],
            },
            "summary": {"record_count": 1},
            "assets": {"index": {
                "file": "address-search-index.json",
                "bytes": len(address_raw),
                "sha256": hashlib.sha256(address_raw).hexdigest(),
                "uncompressed_bytes": len(address_raw),
                "uncompressed_sha256": hashlib.sha256(address_raw).hexdigest(),
                "compression": "none",
            }},
            "privacy_policy": {"raw_addresses_included": False},
        })


    def _package(self, suffix: str = "one") -> tuple[Path, Path, dict]:
        output = self.root / f"output-{suffix}"
        archive = self.root / f"world-{suffix}.zip"
        result = package_static_world_release(
            preview_data_dir=self.preview,
            source_package_dir=self.source,
            business_semantics_dir=self.business_open,
            business_reference_dir=self.business,
            places_root=self.places,
            residential_estimates_manifest=self.residential_manifest,
            residential_estimates_dir=self.residential_dir,
            address_search_dir=self.address_dir,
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
        self.assertTrue((output / "citywide-business-semantics" / "manifest.json").is_file())
        self.assertTrue((output / "citywide-residential-estimates" / "manifest.json").is_file())
        self.assertTrue(archive.is_file())
        release = json.loads((output / "world-release.json").read_text(encoding="utf-8"))
        self.assertFalse(release["deployable"])
        self.assertIn("business_semantics", release["layers"])
        self.assertEqual(release["layers"]["business_semantics"]["status"], "included_partial_open_sources")
        self.assertEqual(release["layers"]["assessor_enrichment"]["status"], "withheld_pending_redistribution_review")
        self.assertEqual(release["layers"]["residential_estimates"]["status"], "included_non_authoritative_estimate")
        self.assertEqual(release["layers"]["address_search"]["status"], "included_static_privacy_preserving_hash_index")
        with zipfile.ZipFile(archive) as package:
            names = set(package.namelist())
            self.assertNotIn("source/osm/missouri.osm.pbf", names)
            self.assertIn("world-release.json", names)
            self.assertIn("citywide-road-tiles/manifest.json", names)

    def test_rejects_business_semantics_from_different_building_snapshot(self) -> None:
        write_json(self.business / "manifest.json", {
            "type": "STLCitywideBusinessSemanticIndex",
            "schema_version": "1.0.0",
            "source": {
                "building_tile_index_sha256": "c" * 64,
                "places_manifest_sha256": hashlib.sha256((self.places / "manifest.json").read_bytes()).hexdigest(),
            },
        })
        with self.assertRaisesRegex(StaticWorldPackageError, "Reference business semantics do not match"):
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
