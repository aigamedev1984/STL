import unittest
from scripts.research.inspect_usgs_2012_metadata import summarize_metadata, tile_metadata_url


class Usgs2012MetadataTests(unittest.TestCase):
    def test_tile_metadata_url_is_stable_and_validates_range(self):
        self.assertTrue(tile_metadata_url(54).endswith("USGS_LPC_MO_STLOUIS_2012_000054.xml"))
        for value in (0, 100, -1, True, "54"):
            with self.assertRaises(ValueError):
                tile_metadata_url(value)

    def test_inventory_status_distinguishes_rate_limit_from_unexpected_failure(self):
        from scripts.research.inspect_usgs_2012_metadata import inventory_status
        self.assertEqual(inventory_status([], [{"error": "HTTP Error 429: Too Many Requests"}]), "rate_limited")
        self.assertEqual(inventory_status([{"tileNumber": 54}], [{"error": "HTTP Error 429: Too Many Requests"}]), "partial")
        self.assertEqual(inventory_status([{"tileNumber": 54}], []), "complete")
        self.assertEqual(inventory_status([], [{"error": "certificate failure"}]), "failed")

    def test_summarize_metadata_extracts_vertical_and_reference_fields(self):
        xml = b'''<root xmlns:gmd="urn:test"><gmd:verticalDatum>GEOID03</gmd:verticalDatum><gmd:referenceSystem>EPSG:26915</gmd:referenceSystem></root>'''
        result = summarize_metadata(xml)
        values = {item["element"]: item["text"] for item in result["matchingMetadataElements"]}
        self.assertEqual(result["rootElement"], "root")
        self.assertEqual(values["verticalDatum"], "GEOID03")
        self.assertEqual(values["referenceSystem"], "EPSG:26915")

    def test_malformed_metadata_xml_is_rejected(self):
        with self.assertRaises(ValueError):
            summarize_metadata(b"<broken>")


if __name__ == "__main__":
    unittest.main()
