from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.world.compile_citywide_address_search_index import (
    AddressSearchIndexError,
    compile_address_search_index,
    validate_address_search_index,
)


BASE_A = "a" * 64
BASE_B = "b" * 64
UNIT_A = "c" * 64


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class CitywideAddressSearchIndexTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source" / "osm"
        self.output = self.root / "output"
        self.source.mkdir(parents=True)
        self._write_source()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _write_source(self, license_name: str = "ODbL-1.0") -> None:
        features = [
            {
                "type": "Feature",
                "id": "osm:way:1:area",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [-90.201, 38.600], [-90.199, 38.600],
                        [-90.199, 38.602], [-90.201, 38.602],
                        [-90.201, 38.600],
                    ]],
                },
                "properties": {
                    "source_feature_id": "osm:way:1",
                    "source_license": "ODbL-1.0",
                    "geometry_role": "area",
                    "boundary_relation": "inside",
                    "address_base_key_sha256": BASE_A,
                    "address_unit_key_sha256": None,
                },
            },
            {
                "type": "Feature",
                "id": "osm:node:2:point",
                "geometry": {"type": "Point", "coordinates": [-90.2001, 38.601]},
                "properties": {
                    "source_feature_id": "osm:node:2",
                    "source_license": "ODbL-1.0",
                    "geometry_role": "point",
                    "boundary_relation": "inside",
                    "address_base_key_sha256": BASE_A,
                    "address_unit_key_sha256": UNIT_A,
                },
            },
            {
                "type": "Feature",
                "id": "osm:way:3:area",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [-90.202, 38.600], [-90.201, 38.600],
                        [-90.201, 38.601], [-90.202, 38.601],
                        [-90.202, 38.600],
                    ]],
                },
                "properties": {
                    "source_feature_id": "osm:way:3",
                    "source_license": "ODbL-1.0",
                    "geometry_role": "area",
                    "boundary_relation": "context",
                    "address_base_key_sha256": BASE_B,
                    "address_unit_key_sha256": None,
                },
            },
            {
                "type": "Feature",
                "id": "osm:node:4:point",
                "geometry": {"type": "Point", "coordinates": [-90.202, 38.602]},
                "properties": {
                    "source_feature_id": "osm:node:4",
                    "source_license": "ODbL-1.0",
                    "geometry_role": "point",
                    "boundary_relation": "crosses",
                    "address_base_key_sha256": BASE_B,
                    "address_unit_key_sha256": None,
                },
            },
            {
                "type": "Feature",
                "id": "osm:node:5:point",
                "geometry": {"type": "Point", "coordinates": [-90.203, 38.603]},
                "properties": {
                    "source_feature_id": "osm:node:5",
                    "source_license": "ODbL-1.0",
                    "geometry_role": "point",
                    "boundary_relation": "inside",
                    "tags": {"addr:housenumber": "100", "addr:street": "Private Test Street"},
                },
            },
        ]
        raw = b"".join((json.dumps(feature, sort_keys=True) + "\n").encode("utf-8") for feature in features)
        compressed = gzip.compress(raw, mtime=0)
        (self.source / "features.geojsonl.gz").write_bytes(compressed)
        write_json(self.source / "manifest.json", {
            "schema_version": "1.1.0",
            "license": license_name,
            "source": {"sha256": "d" * 64},
            "assets": {
                "features": {
                    "compressed_bytes": len(compressed),
                    "compressed_sha256": hashlib.sha256(compressed).hexdigest(),
                    "uncompressed_sha256": hashlib.sha256(raw).hexdigest(),
                    "feature_count": len(features),
                }
            },
        })

    def test_compiles_only_hashed_in_city_address_keys(self) -> None:
        manifest = compile_address_search_index(self.source, self.output)
        result = validate_address_search_index(self.output)
        self.assertEqual(manifest["summary"]["record_count"], 3)
        self.assertEqual(manifest["summary"]["unique_base_key_count"], 2)
        self.assertEqual(manifest["summary"]["duplicate_base_key_count"], 1)
        self.assertEqual(manifest["summary"]["unit_key_count"], 1)
        self.assertEqual(result["record_count"], 3)

        index = json.loads((self.output / "address-search-index.json").read_text(encoding="utf-8"))
        self.assertTrue(all("address" not in record and "street" not in record for record in index["records"]))
        self.assertTrue(all("base_key_sha256" in record for record in index["records"]))
        self.assertEqual({record["base_key_sha256"] for record in index["records"]}, {BASE_A, BASE_B})
        self.assertTrue(all(record["source_feature_id"].startswith("osm:") for record in index["records"]))

    def test_rejects_source_without_odbl_license(self) -> None:
        self._write_source(license_name="Proprietary")
        with self.assertRaisesRegex(AddressSearchIndexError, "schema/license"):
            compile_address_search_index(self.source, self.output)

    def test_rejects_source_stream_with_bad_uncompressed_hash(self) -> None:
        manifest = json.loads((self.source / "manifest.json").read_text(encoding="utf-8"))
        manifest["assets"]["features"]["uncompressed_sha256"] = "0" * 64
        write_json(self.source / "manifest.json", manifest)
        with self.assertRaisesRegex(AddressSearchIndexError, "uncompressed integrity"):
            compile_address_search_index(self.source, self.output)

    def test_rejects_corrupt_compiled_index(self) -> None:
        compile_address_search_index(self.source, self.output)
        path = self.output / "address-search-index.json"
        path.write_text("{invalid json", encoding="utf-8")
        with self.assertRaises(AddressSearchIndexError):
            validate_address_search_index(self.output)


if __name__ == "__main__":
    unittest.main()
