import unittest

from scripts.world.address_matching import (
    address_match_keys,
    address_match_keys_from_osm_tags,
    parse_site_address,
)


class AddressMatchingTests(unittest.TestCase):
    def test_normalizes_directionals_and_street_suffixes(self):
        a = address_match_keys("1234", "South Grand Boulevard")
        b = address_match_keys("1234", "S Grand Blvd")
        self.assertEqual(a["base"], b["base"])

    def test_unit_is_separate_from_base_address(self):
        base = address_match_keys("100", "N Broadway")
        unit = address_match_keys("100", "North Broadway", "Suite 120")
        self.assertEqual(base["base"], unit["base"])
        self.assertNotEqual(unit["unit"], base["base"])

    def test_parses_parcel_and_place_freeform_addresses(self):
        parcel = parse_site_address("1000 S 4th Street", "Suite 2")
        place = parse_site_address("1000 South 4th St, St. Louis, MO 63102, USA", "2")
        self.assertEqual(parcel["base"], place["base"])
        self.assertEqual(parcel["unit"], place["unit"])

    def test_osm_address_tags_are_hashed_without_retaining_raw_address(self):
        result = address_match_keys_from_osm_tags({
            "addr:housenumber": "200A",
            "addr:street": "North Grand Boulevard",
            "addr:unit": "Unit 3",
        })
        self.assertEqual(len(result["base"]), 64)
        self.assertEqual(len(result["unit"]), 64)


if __name__ == "__main__":
    unittest.main()
