import io
import struct
import unittest
import zipfile

from scripts.research.inspect_usgs_accuracy import (
    column_index,
    extract_accuracy_metrics,
    metadata_prefix,
    metric_context_snippets,
    parse_dbf,
    parse_shp_points,
    parse_xlsx,
    summarize_dem_samples,
)


class UsgsAccuracyInspectionTests(unittest.TestCase):
    def make_dbf(self):
        header_length = 65
        record_length = 9
        values = (0.1, -0.2, 0.05)
        data = bytearray(header_length + len(values) * record_length)
        data[0] = 3
        struct.pack_into("<I", data, 4, len(values))
        struct.pack_into("<H", data, 8, header_length)
        struct.pack_into("<H", data, 10, record_length)
        descriptor = 32
        data[descriptor : descriptor + 11] = b"Z_DIFF".ljust(11, b"\x00")
        data[descriptor + 11] = ord("N")
        data[descriptor + 16] = 8
        data[descriptor + 17] = 3
        data[64] = 0x0D
        cursor = header_length
        for value in values:
            data[cursor : cursor + 1] = b" "
            data[cursor + 1 : cursor + 9] = ("{:8.3f}".format(value)).encode("ascii")
            cursor += record_length
        return bytes(data)

    def make_xlsx(self):
        buffer = io.BytesIO()
        main_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        package_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "xl/workbook.xml",
                '<workbook xmlns="{}" xmlns:r="{}"><sheets><sheet name="QC" sheetId="1" r:id="rId1"/></sheets></workbook>'.format(main_ns, rel_ns),
            )
            archive.writestr(
                "xl/_rels/workbook.xml.rels",
                '<Relationships xmlns="{}"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="worksheet"/></Relationships>'.format(package_ns),
            )
            archive.writestr(
                "xl/sharedStrings.xml",
                '<sst xmlns="{}"><si><t>Point ID</t></si><si><t>Z residual</t></si><si><t>P1</t></si></sst>'.format(main_ns),
            )
            archive.writestr(
                "xl/worksheets/sheet1.xml",
                '<worksheet xmlns="{}"><sheetData>'
                '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>0.12</v></c></row>'
                '</sheetData></worksheet>'.format(main_ns),
            )
        return buffer.getvalue()

    def test_parses_dbf_fields_and_vertical_residual_statistics(self):
        report = parse_dbf(self.make_dbf())
        self.assertEqual(report["recordCount"], 3)
        self.assertEqual(report["activeRecordCount"], 3)
        self.assertEqual([row["Z_DIFF"] for row in report["records"]], [0.1, -0.2, 0.05])
        stats = report["candidateResidualStatistics"]["Z_DIFF"]
        self.assertAlmostEqual(stats["mean"], -0.0166666667)
        self.assertAlmostEqual(stats["rmse"], 0.1322875656)
        self.assertAlmostEqual(stats["p95Absolute"], 0.2)

    def test_parses_xlsx_shared_strings_and_numeric_cells(self):
        report = parse_xlsx(self.make_xlsx())
        self.assertEqual(report["sheetCount"], 1)
        self.assertEqual(report["sheets"][0]["name"], "QC")
        self.assertEqual(report["sheets"][0]["headers"], ["Point ID", "Z residual"])
        self.assertEqual(report["sheets"][0]["records"], [{"Point ID": "P1", "Z residual": 0.12}])

    def test_parses_pointz_shapefile_geometry(self):
        content_length = 36
        total_length = 100 + 8 + content_length
        data = bytearray(total_length)
        struct.pack_into(">i", data, 0, 9994)
        struct.pack_into(">i", data, 24, total_length // 2)
        struct.pack_into("<i", data, 28, 1000)
        struct.pack_into("<i", data, 32, 11)
        struct.pack_into("<4d", data, 36, 744000.0, 4277000.0, 746000.0, 4281000.0)
        struct.pack_into("<2d", data, 68, 100.0, 300.0)
        struct.pack_into("<2d", data, 84, 0.0, 0.0)
        struct.pack_into(">ii", data, 100, 1, content_length // 2)
        struct.pack_into("<i", data, 108, 11)
        struct.pack_into("<4d", data, 112, 745000.0, 4279000.0, 145.5, 0.0)
        report = parse_shp_points(bytes(data))
        self.assertEqual(report["fileCode"], 9994)
        self.assertEqual(report["shapeType"], 11)
        self.assertEqual(report["recordCount"], 1)
        self.assertEqual(report["points"][0]["x"], 745000.0)
        self.assertEqual(report["points"][0]["z"], 145.5)

    def test_summarizes_dem_samples_against_surveyed_nva_heights(self):
        checkpoints = [
            {"id": "T201", "z": 100.0},
            {"id": "T202", "z": 100.0},
            {"id": "T203", "z": 100.0},
        ]
        samples = [
            {"locationId": 1, "value": "100.100", "resolution": 1},
            {"locationId": 2, "value": "99.800", "resolution": 1},
            {"locationId": 3, "value": "100.050", "resolution": 1},
        ]
        report = summarize_dem_samples(checkpoints, samples)
        self.assertEqual(report["validSampleCount"], 3)
        self.assertAlmostEqual(report["statistics"]["meanBiasMeters"], -0.0166666667)
        self.assertAlmostEqual(report["statistics"]["rmseMeters"], 0.1322875656)
        self.assertAlmostEqual(report["statistics"]["percentile95AbsoluteMeters"], 0.2)
        self.assertEqual(report["missingLocationIds"], [])

    def test_dem_sample_summary_preserves_returned_spatial_reference(self):
        checkpoints = [{"id": "T201", "z": 100.0}]
        samples = [
            {
                "locationId": 1,
                "value": "100.05",
                "location": {"spatialReference": {"wkid": 102384}},
            }
        ]
        report = summarize_dem_samples(checkpoints, samples)
        self.assertEqual(report["sampleLocationSpatialReferences"], [102384])

    def test_dem_sample_summary_tracks_nodata_points(self):
        checkpoints = [{"id": "T201", "z": 100.0}, {"id": "T202", "z": 101.0}]
        samples = [
            {"locationId": 1, "value": "100.1"},
            {"locationId": 2, "value": "NoData"},
        ]
        report = summarize_dem_samples(checkpoints, samples)
        self.assertEqual(report["validSampleCount"], 1)
        self.assertEqual(report["missingLocationIds"], [2])

    def test_metadata_prefix_decodes_s3_query(self):
        value = metadata_prefix("https://example.gov/index.html?prefix=StagedProducts%2Ffoo%2Fbar")
        self.assertEqual(value, "StagedProducts/foo/bar/")

    def test_extracts_structured_accuracy_metrics_and_compliance(self):
        text = (
            "Swath Lidar Control Accuracy Results\n"
            "The field survey control consisted of 35 NVA control points.\n"
            "Stat NVA\nCount 20\nRMSEz (meters) 0.020\n"
            "95 Confidence Level (meters) 0.035\n"
            "Lidar QC Check\n"
            "Unclassified Swath LAS QC Accuracy Results\n"
            "Stat NVA\nCount 35\nRMSEz (meters) 0.033\n"
            "95% Confidence Level (meters) 0.064\n"
            "DEM QC Accuracy Results\n"
            "Stat Overall NVA VVA\nCount 60 35 25\n"
            "RMSEz (meter) 0.040 0.037 0.044\n"
            "95% Confidence Level (meter)\n0.078 0.072 0.086\n"
            "95th Percentile (meter)\n0.079 0.079 0.080\n"
            "Horizontal Check for Ground Point matching Lidar points"
        )
        metrics = extract_accuracy_metrics(text)
        self.assertEqual(metrics["swathControl"]["count"], 20)
        self.assertAlmostEqual(metrics["unclassifiedSwathNVA"]["rmsezMeters"], 0.033)
        self.assertEqual(metrics["derivedDEM"]["vva"]["count"], 25)
        self.assertAlmostEqual(metrics["derivedDEM"]["vva"]["percentile95Meters"], 0.080)
        self.assertTrue(all(metrics["compliance"].values()))
        self.assertEqual(metrics["controlCountNarrativeDiscrepancy"]["narrativeCount"], 35)

    def test_metric_context_includes_adjacent_accuracy_table_values(self):
        text = (
            "RMSEz (meter) 0.040 0.037 0.044\\n"
            "95% Confidence Level (meter)\\n"
            "0.078 0.073 0.086\\n"
            "95th Percentile (meter)\\n"
            "0.221"
        )
        snippets = metric_context_snippets(text)
        self.assertTrue(any("0.078 0.073 0.086" in snippet for snippet in snippets))
        self.assertTrue(any("0.221" in snippet for snippet in snippets))

    def test_column_index_supports_multi_letter_columns(self):
        self.assertEqual(column_index("AA12"), 26)


if __name__ == "__main__":
    unittest.main()
