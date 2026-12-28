import gzip
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.research.inspect_msdis_ortho_metadata import (
    _is_city_metadata,
    inspect_archive,
    summarize_xml,
)


class MsdisOrthoMetadataTests(unittest.TestCase):
    def test_summarize_fgdc_style_city_metadata(self):
        xml = b"""<?xml version="1.0"?>
        <metadata>
          <idinfo>
            <citation><citeinfo>
              <title>St. Louis City 2024 Orthophotography</title>
              <pubdate>2024</pubdate>
            </citeinfo></citation>
            <descript><abstract>Six inch imagery for St. Louis City.</abstract></descript>
          </idinfo>
          <dataqual>
            <posacc><horizpa><horizpar>RMSE 0.30 meters</horizpar></horizpa></posacc>
          </dataqual>
          <spref><horizsys><planar><mapproj>
            <utm><utmzone>15</utmzone></utm>
          </mapproj></planar><geodetic><horizdn>NAD83</horizdn></geodetic></horizsys></spref>
          <distinfo><stdorder><digform><digtinfo><formname>GeoTIFF</formname></digtinfo></digform></stdorder></distinfo>
        </metadata>"""
        result = summarize_xml(xml, "StLouisCity.xml")
        self.assertIn("St. Louis City 2024 Orthophotography", result["title"])
        self.assertEqual(result["dateFields"]["pubdate"], ["2024"])
        self.assertIn("RMSE 0.30 meters", result["accuracyFields"]["horizpar"])
        self.assertIn("NAD83", result["projectionFields"]["horizdn"])

    def test_city_filename_is_recognized_without_city_text(self):
        self.assertTrue(_is_city_metadata("StLouisCity/metadata.xml", b"<metadata/>"))

    def test_city_name_in_xml_is_recognized(self):
        self.assertTrue(_is_city_metadata("county_123.xml", b"<title>City of St. Louis</title>"))

    def test_non_city_metadata_is_not_selected(self):
        self.assertFalse(_is_city_metadata("GreeneCounty.xml", b"<title>Greene County</title>"))

    def test_inspect_archive_selects_only_city_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_path = Path(temp_dir) / "metadata.zip"
            city_xml = b"<metadata><title>StLouisCity 2024</title><pubdate>2024</pubdate></metadata>"
            other_xml = b"<metadata><title>Greene County</title><pubdate>2024</pubdate></metadata>"
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("metadata/StLouisCity.xml", city_xml)
                archive.writestr("metadata/GreeneCounty.xml", other_xml)
                archive.writestr("imagery/StLouisCity_UTM.zip", b"not downloaded imagery")
            report = inspect_archive(archive_path)
        self.assertEqual(report["xmlMembersScanned"], 2)
        self.assertEqual(report["textMembersScanned"], 2)
        self.assertEqual(report["cityMetadataRecordCount"], 1)
        self.assertEqual(report["cityMetadataRecords"][0]["member"], "metadata/StLouisCity.xml")
        self.assertEqual(len(report["cityNamedArchiveMembers"]), 2)
        self.assertEqual(report["archiveMemberCount"], 3)
        self.assertTrue(any(item["name"].endswith("StLouisCity_UTM.zip") for item in report["cityNamedArchiveMembers"]))


    def test_inspect_archive_finds_city_reference_in_text_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_path = Path(temp_dir) / "metadata.zip"
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("readme.txt", "County metadata covers St. Louis City imagery.")
                archive.writestr("GreeneCounty.xml", b"<metadata><title>Greene County</title></metadata>")
            report = inspect_archive(archive_path)
        self.assertEqual(len(report["cityTextMatches"]), 1)
        self.assertEqual(report["cityTextMatches"][0]["member"], "readme.txt")
        self.assertIn("St. Louis City", report["cityTextMatches"][0]["snippet"])

    def test_inspect_archive_reads_gzipped_xml_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_path = Path(temp_dir) / "metadata.zip"
            xml = b"<metadata><title>St. Louis City</title><caldate>20231015</caldate></metadata>"
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("StLouisCity.xml.gz", gzip.compress(xml))
            report = inspect_archive(archive_path)
        self.assertEqual(report["cityMetadataRecordCount"], 1)
        self.assertEqual(report["cityMetadataRecords"][0]["dateFields"]["caldate"], ["20231015"])


if __name__ == "__main__":
    unittest.main()
