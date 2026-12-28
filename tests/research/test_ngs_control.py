import unittest

from scripts.research.query_ngs_control import build_report, normalize_records, records_from_payload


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
