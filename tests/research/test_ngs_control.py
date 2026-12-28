import unittest

from scripts.research.query_ngs_control import build_report, datasheet_url, ncat_transform_url, normalize_ncat_input_datum, normalize_records, pid_query_url, records_from_payload, select_datasheet_pids


class NgsControlInventoryTests(unittest.TestCase):
    def test_records_from_array_and_single_record(self):
        record = {"pid": "AB1234", "lat": "38.62", "lon": "-90.18"}
        self.assertEqual(records_from_payload([record]), [record])
        self.assertEqual(records_from_payload(record), [record])

    def test_records_from_wrapped_response(self):
        records = [{"pid": "AB1234"}, {"pid": "CD5678"}]
        self.assertEqual(records_from_payload({"results": records}), records)

    def test_unknown_response_shape_fails_closed(self):
        with self.assertRaises(ValueError):
            records_from_payload({"message": "unexpected"})

    def test_normalization_deduplicates_and_marks_invalid_positions(self):
        records = normalize_records([
            {"pid": "CD5678", "lat": "38.6", "lon": "-90.2", "posDatum": "NAD 83(2011)"},
            {"pid": "AB1234", "lat": "not-a-number", "lon": "-90.2"},
            {"pid": "CD5678", "lat": "38.6", "lon": "-90.2"},
        ])
        self.assertEqual([item["pid"] for item in records], ["AB1234", "CD5678"])
        self.assertFalse(records[0]["hasValidPosition"])
        self.assertTrue(records[1]["hasValidPosition"])

    def test_pid_query_url_sorts_and_deduplicates_identifiers(self):
        url = pid_query_url(["jc0191", "JC0188", "JC0191"])
        self.assertIn("pid=JC0188%2CJC0191", url)
        with self.assertRaises(ValueError):
            pid_query_url([])

    def test_missouri_1997_realization_maps_to_ncat_harn_frame(self):
        self.assertEqual(
            normalize_ncat_input_datum("NAD 83(1997)", "MO,C OF ST LOUIS"),
            "nad83(harn)",
        )
        self.assertEqual(
            normalize_ncat_input_datum("NAD 83(1986)", "MO,C OF ST LOUIS"),
            "nad83(1986)",
        )
        self.assertEqual(
            normalize_ncat_input_datum("NAD 83(1997)", "AR,WASHINGTON"),
            "nad83(1997)",
        )

    def test_ncat_transform_url_uses_explicit_frames_and_utm_zone(self):
        url = ncat_transform_url(38.6, -90.2, "NAD 83(1997)")
        self.assertIn("inDatum=nad83%281997%29", url)
        self.assertIn("outDatum=nad83%282011%29", url)
        self.assertIn("utmZone=15", url)
        with self.assertRaises(ValueError):
            ncat_transform_url(91.0, -90.2, "NAD 83(1997)")

    def test_datasheet_url_uses_encoded_pid_parameter(self):
        self.assertIn("PidBox=JC1598", datasheet_url("jc1598"))
        with self.assertRaises(ValueError):
            datasheet_url(" ")

    def test_datasheet_selection_includes_adjusted_marks_and_nearest_held1(self):
        details = [
            {"pid": "JC0188", "lat": "38.62415", "lon": "-90.18511", "posSource": "HD_HELD1"},
            {"pid": "JC1171", "lat": "38.63355", "lon": "-90.18146", "posSource": "HD_HELD1"},
            {"pid": "JC1598", "posSource": "ADJUSTED"},
            {"pid": "JC1590", "posSource": "ADJUSTED"},
        ]
        self.assertEqual(
            select_datasheet_pids(details, 38.6246128, -90.1849746704),
            ["JC0188", "JC1590", "JC1598"],
        )

    def test_report_flags_possible_api_truncation_at_limit(self):
        records = [{"pid": "P{:05d}".format(i), "lat": "38.6", "lon": "-90.2"} for i in range(500)]
        report = build_report(records, 38.6, -90.2, 2500)
        self.assertTrue(report["mayBeTruncatedAtApiLimit"])

    def test_report_labels_search_center_as_not_world_origin(self):
        report = build_report(
            [{"pid": "AB1234", "lat": "38.62", "lon": "-90.18", "posDatum": "NAD 83(2011)"}],
            38.6246, -90.185, 2500,
        )
        self.assertEqual(report["recordCount"], 1)
        self.assertIn("not the approved world origin", report["search"]["centerDescription"])
        self.assertIn("not proof", report["interpretation"][0])


if __name__ == "__main__":
    unittest.main()
