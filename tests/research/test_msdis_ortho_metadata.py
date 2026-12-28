import gzip
import io
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.research.inspect_msdis_ortho_metadata import (
    _is_city_metadata,
    inspect_archive,
    inspect_seamline_shapefile,
    summarize_accuracy_workbook,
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




    def test_accuracy_workbook_summary_recomputes_horizontal_accuracy_and_flags_axis_order(self):
        parsed = {
            "sheets": [{
                "name": "NSSDA Accuracy Calculations",
                "records": [
                    {"Column2": "Project", "Column3": "2024 Missouri", "Column5": "Date:", "Column6": 45751},
                    {"Column2": "CKP51", "Column3": 4278828.0, "Column4": 745052.0, "Column7": 0.3, "Column8": 0.4, "Column11": "St Louis"},
                ],
            }]
        }
        summary = summarize_accuracy_workbook(parsed)["sheetSummaries"][0]
        self.assertEqual(summary["workbookDate"], "2025-04-04")
        self.assertEqual(summary["checkpointCount"], 1)
        self.assertAlmostEqual(summary["recomputedHorizontalAccuracy"]["rmseR_Meters"], 0.5)
        self.assertAlmostEqual(summary["recomputedHorizontalAccuracy"]["nssdaAccuracy95Meters_using1_7308Factor"], 0.8654)
        self.assertEqual(summary["coordinateColumnAssessment"], "values_appear_northing_easting_despite_E_N_headers")
        self.assertEqual(summary["StLouisNoteCheckpoints"][0]["id"], "CKP51")

    def test_seamline_shapefile_matches_arch_point_and_aoi(self):
        west, south, east, north = -90.2, 38.6, -90.1, 38.7
        points = [
            (west, south), (east, south), (east, north),
            (west, north), (west, south),
        ]
        content = (
            struct.pack("<i4dii", 5, west, south, east, north, 1, len(points))
            + struct.pack("<i", 0)
            + b"".join(struct.pack("<2d", x, y) for x, y in points)
        )
        file_length_words = (100 + 8 + len(content)) // 2
        header = (
            struct.pack(">i", 9994) + b"\x00" * 20
            + struct.pack(">i", file_length_words)
            + struct.pack("<ii4d4d", 1000, 5, west, south, east, north, 0, 0, 0, 0)
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_path = Path(temp_dir) / "seamline.zip"
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("seamlines.shp", header + struct.pack(">ii", 1, len(content) // 2) + content)
            with zipfile.ZipFile(archive_path, "r") as archive:
                info = archive.getinfo("seamlines.shp")
                result = inspect_seamline_shapefile(
                    archive,
                    info,
                    [{"SDATE": "2023-10-15", "EDATE": "2023-10-16"}],
                    (-90.196, 38.615, -90.1735, 38.634),
                    (-90.18497467, 38.6246123),
                )
        self.assertEqual(result["shapeRecordCount"], 1)
        self.assertTrue(result["recordCountsMatch"])
        self.assertEqual(result["aoiPolygonIntersectionCount"], 1)
        self.assertEqual(result["archPointMatchCount"], 1)
        self.assertEqual(result["archPointMatches"][0]["attributes"]["SDATE"], "2023-10-15")

    def test_inspect_archive_parses_accuracy_workbook_dbf_and_projection(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_path = Path(temp_dir) / "metadata.zip"
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("2024_Accuracy_Assessment/accuracy.xlsx", make_minimal_xlsx())
                archive.writestr("2024_Tile_Index/tiles.dbf", make_minimal_dbf())
                archive.writestr("2024_Tile_Index/tiles.prj", "NAD83 / UTM zone 15N")
            report = inspect_archive(archive_path)
        self.assertEqual(report["workbooks"][0]["sheetCount"], 1)
        self.assertEqual(report["workbooks"][0]["sheets"][0]["cityMatchingRows"][0]["County"], "St. Louis City")
        self.assertEqual(report["dbfDatasets"][0]["cityMatchingRecordCount"], 1)
        self.assertEqual(report["dbfDatasets"][0]["cityMatchingRecords"][0]["NAME"], "St. Louis City")
        self.assertIn("NAD83 / UTM zone 15N", report["projectionFiles"][0]["text"])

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



def make_minimal_xlsx():
    files = {
        "xl/workbook.xml": b"""<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Accuracy" sheetId="1" r:id="rId1"/></sheets></workbook>""",
        "xl/_rels/workbook.xml.rels": b"""<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>""",
        "xl/worksheets/sheet1.xml": b"""<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
          <row r="1"><c r="A1" t="inlineStr"><is><t>County</t></is></c><c r="B1" t="inlineStr"><is><t>FlightYear</t></is></c></row>
          <row r="2"><c r="A2" t="inlineStr"><is><t>St. Louis City</t></is></c><c r="B2"><v>2024</v></c></row>
        </sheetData></worksheet>""",
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return output.getvalue()


def make_minimal_dbf():
    field_name = b"NAME" + b"\x00" * 7
    descriptor = field_name + b"C" + b"\x00" * 4 + bytes([20, 0]) + b"\x00" * 14
    header = bytearray(32)
    header[0] = 3
    header[4:8] = (1).to_bytes(4, "little")
    header[8:10] = (65).to_bytes(2, "little")
    header[10:12] = (21).to_bytes(2, "little")
    return bytes(header) + descriptor + b"\x0d" + b" " + b"St. Louis City      " + b"\x1a"


if __name__ == "__main__":
    unittest.main()
