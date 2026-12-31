from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from scripts.world.validate_citywide_terrain import CitywideTerrainValidationError, validate_citywide_terrain


def write_package(root: Path) -> None:
    raw = np.array([0.0, 1.0, np.nan, 3.0], dtype="<f4").tobytes()
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    header = {
        "type": "STLCitywideTerrainGrid",
        "schema_version": "1.0.0",
        "width": 2,
        "height": 2,
        "data_bytes": len(raw),
        "data_gzip_bytes": len(compressed),
        "data_sha256": hashlib.sha256(raw).hexdigest(),
        "data_gzip_sha256": hashlib.sha256(compressed).hexdigest(),
        "coordinate_reference": {"horizontal": "EPSG:6344"},
        "no_data_count": 1,
        "valid_pixel_count": 3,
        "elevation_min_relative_metres": 0.0,
        "elevation_max_relative_metres": 3.0,
        "source": {
            "provider": "U.S. Geological Survey 3D Elevation Program",
            "license": "US Government Public Domain",
            "catalog_intersection_candidates": [{"dataset_id": "example"}],
            "vertical_datums": ["NAVD88 GEOID12B"],
        },
        "preview_frame": {"status": "provisional_not_production_world_origin"},
    }
    (root / "terrain-citywide.json").write_text(json.dumps(header), encoding="utf-8")
    (root / "terrain-citywide.bin.gz").write_bytes(compressed)


class CitywideTerrainValidatorTests(unittest.TestCase):
    def test_validates_payload_and_provenance(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_package(root)
            report = validate_citywide_terrain(root)
        self.assertTrue(report["valid"])
        self.assertEqual(report["valid_pixel_count"], 3)
        self.assertEqual(report["no_data_count"], 1)
        self.assertEqual(report["source_catalog_candidate_count"], 1)

    def test_rejects_compressed_payload_corruption(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_package(root)
            (root / "terrain-citywide.bin.gz").write_bytes(b"not gzip")
            with self.assertRaises(CitywideTerrainValidationError):
                validate_citywide_terrain(root)

    def test_rejects_missing_vertical_datum_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_package(root)
            path = root / "terrain-citywide.json"
            header = json.loads(path.read_text(encoding="utf-8"))
            header["source"]["vertical_datums"] = []
            path.write_text(json.dumps(header), encoding="utf-8")
            with self.assertRaises(CitywideTerrainValidationError):
                validate_citywide_terrain(root)


if __name__ == "__main__":
    unittest.main()
