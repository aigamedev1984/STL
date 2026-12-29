import unittest

from scripts.research.inspect_kartaview_coverage import extract_photo_records, select_spaced_photos


class KartaViewCoverageTests(unittest.TestCase):
    def test_extracts_records_from_documented_response_shape(self):
        payload = {"status": {"apiCode": 600}, "result": {"data": [{"id": 1}, {"id": 2}]}}
        self.assertEqual([item["id"] for item in extract_photo_records(payload)], [1, 2])

    def test_rejects_api_error_even_when_http_payload_is_json(self):
        with self.assertRaises(RuntimeError):
            extract_photo_records({"status": {"apiCode": 401, "apiMessage": "unauthorized"}, "result": {"data": []}})

    def test_selects_nearest_spaced_frames(self):
        records = [
            {"id": 1, "lat": 38.0, "lng": -90.0, "distance": 5},
            {"id": 2, "lat": 38.00001, "lng": -90.0, "distance": 6},
            {"id": 3, "lat": 38.0002, "lng": -90.0, "distance": 7},
        ]
        selected = select_spaced_photos(records, maximum=3, minimum_spacing_m=8)
        self.assertEqual([item["id"] for item in selected], [1, 3])

    def test_ignores_records_without_coordinates(self):
        self.assertEqual(select_spaced_photos([{"id": 1, "distance": 1}], maximum=1), [])


if __name__ == "__main__":
    unittest.main()
