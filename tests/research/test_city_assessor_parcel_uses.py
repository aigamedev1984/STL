import tempfile
import unittest
from pathlib import Path

from scripts.research.export_city_assessor_parcel_uses import (
    classify_assessor_landuse,
    load_landuse_vocabulary,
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


if __name__ == "__main__":
    unittest.main()
