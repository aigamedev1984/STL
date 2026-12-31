from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import struct
import unittest
from pathlib import Path

from scripts.world.validate_citywide_terrain import (
    CitywideTerrainValidationError,
    validate_citywide_terrain,
)


def make_package(root: Path, schema_version: str = "1.1.0") -> dict:
    raw = struct.pack("<4f", 0.0, 1.0, 2.0, 3.0)
    compressed = gzip.compress(raw, mtime=0)
    header = {
        "type": "STLCitywideTerrainGrid",
        "schema_version": schema_version,
        "data_file": "terrain-citywide.bin.gz",
        "width": 2,
        "height": 2,
        "data_bytes": len(raw),
        "data_gzip_bytes": len(compressed),
        "data_sha256": hashlib.sha256(raw).hexdigest(),
        "data_gzip_sha256": hashlib.sha256(compressed).hexdigest(),
        "no_data_count": 0,
        "valid_pixel_count": 4,
        "elevation_min_relative_metres": 0.0,
        "elevation_max_relative_metres": 3.0,
        "coordinate_reference": {
            "horizontal": "EPSG:6344",
            "vertical": "EPSG:5703",
            "horizontal_axis_order": ["east", "north"],
        },
        "source": {
            "provider": "U.S. Geological Survey 3D Elevation Program",
            "license": "US Government Public Domain",
            "catalog_intersection_candidates": [{"name": "MO_SaintLouis_2017"}],
            "vertical_datums": ["North American Vertical Datum of 1988 (NAVD 88)"],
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
            "anchor_easting": 10.0,
            "anchor_northing": 20.0,
        },
        "grid_registration": "pixel_center",
        "origin_reference": "centre_of_sample_at_row_0_column_0",
        "row_order": "north_to_south",
        "column_order": "west_to_east",
        "array_order": "C_row_major",
        "column_step_east_m": 1.0,
        "row_step_north_m": -1.0,
        "spacing_east": 1.0,
        "spacing_north": 1.0,
        "origin_east": 1.0,
        "origin_north": 1.0,
        "origin_east_absolute": 11.0,
        "origin_north_absolute": 21.0,
        "data_encoding": "gzip-compressed little-endian float32 C-order row-major; row 0 is northmost and columns increase eastward",
        "vertical_base": "relative_to_game_coordinate_datum_elevation",
    }
    if schema_version == "1.0.0":
        header["preview_frame"] = {"status": "provisional_not_production_world_origin"}
        for key in (
            "grid_registration", "origin_reference", "row_order", "column_order",
            "array_order", "column_step_east_m", "row_step_north_m",
            "spacing_east", "spacing_north", "origin_east", "origin_north",
            "origin_east_absolute", "origin_north_absolute", "data_encoding",
        ):
            header.pop(key, None)
    root.mkdir(parents=True, exist_ok=True)
    (root / "terrain-citywide.json").write_text(json.dumps(header), encoding="utf-8")
    (root / "terrain-citywide.bin.gz").write_bytes(compressed)
    return header


class CitywideTerrainValidationTests(unittest.TestCase):
    def test_accepts_explicit_game_datum_and_raster_sample_contract(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root)
            report = validate_citywide_terrain(root)
        self.assertTrue(report["valid"])
        self.assertEqual(report["schema_version"], "1.1.0")
        self.assertEqual(report["grid_registration"], "pixel_center")
        self.assertEqual(report["row_order"], "north_to_south")

    def test_rejects_wrong_row_orientation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            header = make_package(root)
            header["row_order"] = "south_to_north"
            (root / "terrain-citywide.json").write_text(json.dumps(header), encoding="utf-8")
            with self.assertRaisesRegex(CitywideTerrainValidationError, "row_order"):
                validate_citywide_terrain(root)

    def test_rejects_decompression_overrun(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            header = make_package(root)
            oversized = gzip.compress(b"x" * (1024 * 1024), mtime=0)
            (root / "terrain-citywide.bin.gz").write_bytes(oversized)
            header["data_gzip_bytes"] = len(oversized)
            header["data_gzip_sha256"] = hashlib.sha256(oversized).hexdigest()
            (root / "terrain-citywide.json").write_text(json.dumps(header), encoding="utf-8")
            with self.assertRaisesRegex(CitywideTerrainValidationError, "decompressed terrain payload exceeds"):
                validate_citywide_terrain(root)

    def test_rejects_missing_transform_grid_manifest_provenance(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            header = make_package(root)
            header["preview_frame"]["anchor_transform_grid_manifest_sha256"] = "not-a-sha256"
            (root / "terrain-citywide.json").write_text(json.dumps(header), encoding="utf-8")
            with self.assertRaisesRegex(CitywideTerrainValidationError, "grid manifest SHA-256"):
                validate_citywide_terrain(root)

    def test_rejects_survey_control_claim(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            header = make_package(root)
            header["preview_frame"]["survey_control"] = True
            (root / "terrain-citywide.json").write_text(json.dumps(header), encoding="utf-8")
            with self.assertRaisesRegex(CitywideTerrainValidationError, "not survey control"):
                validate_citywide_terrain(root)

    def test_accepts_legacy_schema_as_explicitly_provisional_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_package(root, "1.0.0")
            report = validate_citywide_terrain(root)
        self.assertEqual(report["schema_version"], "1.0.0")
        self.assertEqual(report["grid_registration"], "legacy_unstated")


if __name__ == "__main__":
    unittest.main()
