from __future__ import annotations

import csv
import io
import unittest

from pyproj import Transformer
from shapely import transform as shapely_transform
from shapely.geometry import box

from scripts.research.export_microsoft_citywide_buildings import (
    MicrosoftExportError,
    normalize_record,
    parse_dataset_index,
    quadkey_for_tile,
    quadkeys_for_bbox,
    tile_xy,
    _validate_microsoft_blob_url,
)


class MicrosoftBuildingFootprintTests(unittest.TestCase):
    def test_bing_quadkey_known_zoom_one_tiles(self):
        self.assertEqual(quadkey_for_tile(0, 0, 1), "0")
        self.assertEqual(quadkey_for_tile(1, 0, 1), "1")
        self.assertEqual(quadkey_for_tile(0, 1, 1), "2")
        self.assertEqual(quadkey_for_tile(1, 1, 1), "3")

    def test_tile_xy_clamps_mercator_poles(self):
        self.assertEqual(tile_xy(0, 90, 9), tile_xy(0, 85.05112878, 9))
        self.assertEqual(tile_xy(180, -90, 9), (511, 511))

    def test_quadkey_selection_returns_l9_keys(self):
        keys = quadkeys_for_bbox(-90.25, 38.55, -90.15, 38.70)
        self.assertTrue(keys)
        self.assertTrue(all(len(key) == 9 for key in keys))

    def test_index_selects_only_required_us_tiles(self):
        csv_text = (
            "Location,QuadKey,Url,Size\n"
            "UnitedStates,032010203,https://bfppub.z5.web.core.windows.net/a.csv.gz,2 MB\n"
            "UnitedStates,032010204,https://bfppub.z5.web.core.windows.net/b.csv.gz,3 MB\n"
            "Canada,032010203,https://bfppub.z5.web.core.windows.net/c.csv.gz,1 MB\n"
            "UnitedStates,999999999,https://bfppub.z5.web.core.windows.net/d.csv.gz,1 MB\n"
        )
        rows, digest = parse_dataset_index(
            csv_text.encode("utf-8"), {"032010203", "032010204"}
        )
        self.assertEqual([row["quadkey"] for row in rows], ["032010203", "032010204"])
        self.assertEqual(len(digest), 64)

    def test_index_rejects_missing_columns(self):
        with self.assertRaises(MicrosoftExportError):
            parse_dataset_index(b"Location,Url\nUnitedStates,https://bfppub.z5.web.core.windows.net/a", {"1"})

    def test_tile_index_rejects_non_microsoft_hosts(self):
        csv_text = (
            "Location,QuadKey,Url,Size\n"
            "UnitedStates,032010203,https://example.com/a.csv.gz,2 MB\n"
        )
        with self.assertRaises(MicrosoftExportError):
            parse_dataset_index(csv_text.encode("utf-8"), {"032010203"})

    def test_microsoft_blob_url_allowlist(self):
        _validate_microsoft_blob_url("https://bfppub.blob.core.windows.net/$web/file.csv")
        _validate_microsoft_blob_url("https://bfppub.z5.web.core.windows.net/file.csv")
        with self.assertRaises(MicrosoftExportError):
            _validate_microsoft_blob_url("http://bfppub.z5.web.core.windows.net/file.csv")
        with self.assertRaises(MicrosoftExportError):
            _validate_microsoft_blob_url("https://example.com/file.csv")

    def setUp(self):
        source_to_project = Transformer.from_crs(
            "EPSG:4326", "EPSG:26915", always_xy=True
        )
        city_wgs84 = box(-90.22, 38.61, -90.17, 38.65)
        city_projected = shapely_transform(
            city_wgs84, source_to_project.transform, interleaved=False
        )
        self.aoi = {
            "source_transformer": source_to_project,
            "city_projected": city_projected,
            "context_projected": city_projected.buffer(1500),
            "source_transform_accuracy_m": 2.0,
            "boundary_transform_accuracy_m": 0.0,
        }

    def test_normalize_retains_polygon_and_estimates_with_provenance(self):
        record = {
            "geometry": {
                "type": "Polygon",
                "coordinates": [[
                    [-90.205, 38.62],
                    [-90.2049, 38.62],
                    [-90.2049, 38.6201],
                    [-90.205, 38.6201],
                    [-90.205, 38.62],
                ]],
            },
            "height": 8.4,
            "confidence": 0.91,
            "capture_date": "2024-03-01",
        }
        feature, rejected = normalize_record(record, "032010203", 1, self.aoi)
        self.assertIsNone(rejected)
        self.assertEqual(feature["properties"]["height_m"], 8.4)
        self.assertEqual(feature["properties"]["confidence"], 0.91)
        self.assertEqual(feature["properties"]["capture_date"], "2024-03-01")
        self.assertEqual(feature["properties"]["boundary_relation"], "inside")
        self.assertEqual(feature["properties"]["source_id_method"], "geometry_hash_fallback")
        self.assertEqual(feature["geometry"]["type"], "Polygon")

    def test_missing_or_legacy_negative_height_and_confidence_are_null(self):
        record = {
            "geometry": {
                "type": "Polygon",
                "coordinates": [[
                    [-90.205, 38.62],
                    [-90.2049, 38.62],
                    [-90.2049, 38.6201],
                    [-90.205, 38.6201],
                    [-90.205, 38.62],
                ]],
            },
            "height": -1,
            "confidence": -1,
        }
        feature, rejected = normalize_record(record, "032010203", 2, self.aoi)
        self.assertIsNone(rejected)
        self.assertIsNone(feature["properties"]["height_m"])
        self.assertIsNone(feature["properties"]["confidence"])

    def test_outside_geometry_is_not_quarantined_or_exported(self):
        record = {
            "geometry": {
                "type": "Polygon",
                "coordinates": [[
                    [-91.0, 38.62],
                    [-90.999, 38.62],
                    [-90.999, 38.621],
                    [-91.0, 38.621],
                    [-91.0, 38.62],
                ]],
            }
        }
        feature, rejected = normalize_record(record, "032010203", 3, self.aoi)
        self.assertIsNone(feature)
        self.assertIsNone(rejected)

    def test_invalid_geometry_is_quarantined(self):
        record = {
            "geometry": {
                "type": "Polygon",
                "coordinates": [[
                    [-90.205, 38.62],
                    [-90.2049, 38.6201],
                    [-90.2049, 38.62],
                    [-90.205, 38.6201],
                    [-90.205, 38.62],
                ]],
            }
        }
        feature, rejected = normalize_record(record, "032010203", 4, self.aoi)
        self.assertIsNone(feature)
        self.assertIn("invalid source geometry", rejected["reason"])


if __name__ == "__main__":
    unittest.main()
