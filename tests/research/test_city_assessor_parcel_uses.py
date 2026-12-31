import io
import tempfile
import unittest
from urllib.error import URLError
from unittest.mock import patch

import shapefile
from pathlib import Path

from scripts.research.export_city_assessor_parcel_uses import (
    _download,
    classify_assessor_landuse,
    load_landuse_vocabulary,
    load_parcel_zoning,
    ZONING_DISTRICTS,
    normalize_code,
    _parcel_address_keys,
)


class AssessorParcelUseTests(unittest.TestCase):
    def test_landuse_codes_map_to_game_categories(self):
        self.assertEqual(classify_assessor_landuse("5810", "Eating Places"), "food_and_drink")
        self.assertEqual(classify_assessor_landuse("1190", "Apartment Houses"), "residential")
        self.assertEqual(classify_assessor_landuse("6517", "Clinics"), "healthcare")
        self.assertEqual(classify_assessor_landuse("6110", "Banking"), "professional_services")
        self.assertEqual(classify_assessor_landuse("2000", "Manufacturing"), "industrial_logistics")
        self.assertEqual(classify_assessor_landuse("6911", "Churches"), "religious")

    def test_code_normalization_handles_csv_numeric_values(self):
        self.assertEqual(normalize_code("5810.0"), "5810")
        self.assertEqual(normalize_code(5810), "5810")
        self.assertIsNone(normalize_code(""))

    def test_parcel_zoning_dbf_joins_all_zone_fields_by_handle(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "par.dbf"
            writer = shapefile.Writer(dbf=str(path))
            writer.field("HANDLE", "C", size=12)
            writer.field("ZONING1", "C", size=3)
            writer.field("ZONING2", "C", size=3)
            writer.field("ZONING3", "C", size=3)
            writer.record("12345", "F", "G", "")
            writer.record("67890", "J", "", "")
            writer.close()

            zoning, summary = load_parcel_zoning(path)
            self.assertEqual([item["code"] for item in zoning["12345"]], ["F", "G"])
            self.assertEqual(zoning["12345"][0]["zoning_category"], "commercial_zoning")
            self.assertEqual(zoning["67890"][0]["district_name"], "Industrial District")
            self.assertEqual(summary["raw_parcel_row_count"], 2)
            self.assertEqual(summary["parcel_handle_count"], 2)

    def test_all_official_primary_zoning_districts_are_classified(self):
        self.assertTrue(set("ABCDEFGHIJKL").issubset(ZONING_DISTRICTS))
        self.assertEqual(ZONING_DISTRICTS["X"]["name"], "Not Zoned")
        self.assertEqual(ZONING_DISTRICTS["X"]["category"], "not_zoned")
        self.assertEqual(ZONING_DISTRICTS["A"]["category"], "residential_zoning")
        self.assertEqual(ZONING_DISTRICTS["F"]["category"], "commercial_zoning")
        self.assertEqual(ZONING_DISTRICTS["J"]["category"], "industrial_zoning")
        self.assertEqual(ZONING_DISTRICTS["K"]["category"], "unrestricted_zoning")
        self.assertEqual(ZONING_DISTRICTS["L"]["category"], "special_district_zoning")

    def test_parcel_address_prefers_structured_street_fields(self):
        row = {
            "LowAddrNum": "1234",
            "HighAddrNum": "1234",
            "StPreDir": "S",
            "StName": "Grand",
            "StType": "Boulevard",
            "StdUnitNum": "Suite 2",
            "SITEADDR": "1234 S Grand Blvd",
        }
        keys = _parcel_address_keys(row)
        self.assertEqual(keys["base"], _parcel_address_keys({"SITEADDR": "1234 South Grand Boulevard"})["base"])
        self.assertEqual(keys["unit"], _parcel_address_keys({"SITEADDR": "1234 S Grand Blvd", "StdUnitNum": "2"})["unit"])

    def test_landuse_vocabulary_accepts_value_and_description_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "vocab.json"
            rows = [{"value": str(code), "description": f"Use {code}"} for code in range(1000, 1110)]
            path.write_text(__import__("json").dumps({"elements": rows}))
            vocabulary = load_landuse_vocabulary(path)
            self.assertEqual(vocabulary["1000"], "Use 1000")

    def test_landuse_vocabulary_accepts_city_uppercase_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "vocab.json"
            rows = [{"IDENTIFIER": str(code), "TITLE": f"Use {code}"} for code in range(1000, 1110)]
            path.write_text(__import__("json").dumps(rows))
            vocabulary = load_landuse_vocabulary(path)
            self.assertEqual(vocabulary["1000"], "Use 1000")

    def test_landuse_vocabulary_requires_a_substantial_code_table(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "vocab.json"
            path.write_text('{"elements":[{"identifier":"5810","title":"Eating Places"}]}')
            with self.assertRaises(ValueError):
                load_landuse_vocabulary(path)

    @patch("scripts.research.export_city_assessor_parcel_uses.time.sleep")
    @patch("scripts.research.export_city_assessor_parcel_uses.urllib.request.urlopen")
    def test_download_retries_transient_connection_refusals(self, mock_urlopen, mock_sleep):
        mock_urlopen.side_effect = [
            URLError("connection refused"),
            URLError("connection reset"),
            io.BytesIO(b"verified city dataset"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "parcel-data.csv"
            result = _download("https://example.invalid/parcel-data.csv", path)
            self.assertEqual(path.read_bytes(), b"verified city dataset")
            self.assertEqual(result["download_attempts"], 3)
            self.assertEqual(result["bytes"], len(b"verified city dataset"))
            self.assertEqual(mock_urlopen.call_count, 3)
            self.assertEqual(mock_sleep.call_count, 2)
            self.assertFalse(path.with_name(path.name + ".part").exists())


if __name__ == "__main__":
    unittest.main()
