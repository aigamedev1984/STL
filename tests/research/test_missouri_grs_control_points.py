from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from scripts.research.audit_missouri_grs_control_points import (
    ControlAuditError,
    SEARCH_CENTER_X,
    SEARCH_CENTER_Y,
    _normalize_features,
    _query_parameters,
    _finite_number,
    _haversine_distance_m,
    build_audit,
    download_station_documents,
    extract_ngs_photo_urls,
    fetch_control_points,
    fetch_ngs_radial_records,
    fetch_ngs_records,
)


class MissouriGRSControlPointTests(unittest.TestCase):
    def test_haversine_distance_uses_geodesic_surface_distance(self) -> None:
        distance = _haversine_distance_m(38.62415, -90.1851111111, 38.6338296, -90.1826926)
        self.assertGreater(distance, 1000)
        self.assertLess(distance, 1200)

    def test_finite_number_accepts_ngs_numeric_strings(self) -> None:
        self.assertEqual(_finite_number("38.6241500000"), 38.62415)
        self.assertEqual(_finite_number("-90.1851111111"), -90.1851111111)
        self.assertIsNone(_finite_number(" "))
        self.assertIsNone(_finite_number("not-a-number"))

    def test_query_uses_epsg26915_envelope_and_pagination(self) -> None:
        params = _query_parameters(SEARCH_CENTER_X, SEARCH_CENTER_Y, 5000.0, 500, 500)
        envelope = json.loads(params["geometry"])
        self.assertEqual(params["inSR"], "26915")
        self.assertEqual(params["outSR"], "26915")
        self.assertEqual(params["geometryType"], "esriGeometryEnvelope")
        self.assertEqual(params["resultOffset"], "500")
        self.assertEqual(params["resultRecordCount"], "500")
        self.assertEqual(envelope["spatialReference"]["wkid"], 26915)
        self.assertAlmostEqual(envelope["xmin"], SEARCH_CENTER_X - 5000.0)
        self.assertAlmostEqual(envelope["ymax"], SEARCH_CENTER_Y + 5000.0)

    def test_normalize_filters_radius_and_sorts_nearest_first(self) -> None:
        raw = [
            {
                "attributes": {"OBJECTID": 2, "PID": "B", "STANAME": "Far", "HZ_ORDER": "3"},
                "geometry": {"x": SEARCH_CENTER_X + 4000, "y": SEARCH_CENTER_Y},
            },
            {
                "attributes": {"OBJECTID": 1, "PID": "A", "STANAME": "Near", "HZ_ORDER": "2"},
                "geometry": {"x": SEARCH_CENTER_X + 10, "y": SEARCH_CENTER_Y},
            },
            {
                "attributes": {"OBJECTID": 3, "PID": "C", "STANAME": "Outside"},
                "geometry": {"x": SEARCH_CENTER_X + 6000, "y": SEARCH_CENTER_Y},
            },
        ]
        features, missing = _normalize_features(raw, SEARCH_CENTER_X, SEARCH_CENTER_Y, 5000)
        self.assertEqual(missing, 0)
        self.assertEqual([item["station_name"] for item in features], ["Near", "Far"])
        self.assertEqual(features[0]["distance_from_search_center_m"], 10.0)

    def test_missing_geometry_is_counted_and_not_promoted(self) -> None:
        raw = [
            {"attributes": {"OBJECTID": 1, "STANAME": "No Geometry"}},
            {
                "attributes": {"OBJECTID": 2, "STANAME": "Good"},
                "geometry": {"x": SEARCH_CENTER_X, "y": SEARCH_CENTER_Y},
            },
        ]
        features, missing = _normalize_features(raw, SEARCH_CENTER_X, SEARCH_CENTER_Y, 5000)
        self.assertEqual(missing, 1)
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0]["station_name"], "Good")

    def test_pagination_collects_all_pages_and_deduplicates(self) -> None:
        calls: list[str] = []
        page_one = {
            "spatialReference": {"wkid": 26915},
            "features": [
                {"attributes": {"OBJECTID": 1, "STANAME": "A"}, "geometry": {"x": SEARCH_CENTER_X, "y": SEARCH_CENTER_Y}},
                {"attributes": {"OBJECTID": 2, "STANAME": "B"}, "geometry": {"x": SEARCH_CENTER_X + 10, "y": SEARCH_CENTER_Y}},
            ],
            "exceededTransferLimit": True,
        }
        page_two = {
            "spatialReference": {"wkid": 26915},
            "features": [
                {"attributes": {"OBJECTID": 1, "STANAME": "A"}, "geometry": {"x": SEARCH_CENTER_X, "y": SEARCH_CENTER_Y}},
                {"attributes": {"OBJECTID": 3, "STANAME": "C"}, "geometry": {"x": SEARCH_CENTER_X + 20, "y": SEARCH_CENTER_Y}},
            ],
            "exceededTransferLimit": False,
        }

        def fake_request(url: str) -> dict:
            calls.append(url)
            if len(calls) == 1:
                return page_one
            if len(calls) == 2:
                return page_two
            return {"spatialReference": {"wkid": 26915}, "features": []}

        features, missing = fetch_control_points(
            SEARCH_CENTER_X, SEARCH_CENTER_Y, 5000, request_json=fake_request, page_size=2
        )
        self.assertEqual(len(calls), 3)
        self.assertEqual(missing, 0)
        self.assertEqual([item["object_id"] for item in features], [1, 2, 3])

    def test_ngs_pid_cross_reference_uses_unique_pids(self) -> None:
        requested_pids: list[str] = []

        def fake_request(url: str) -> list[dict]:
            pid = parse_qs(urlparse(url).query)["pid"][0]
            requested_pids.append(pid)
            return [{"pid": pid, "posDatum": "NAD 83(2011)", "posOrder": "1"}]

        records, errors = fetch_ngs_records(
            ["AA8573", "AA8572", "AA8572"], request_json=fake_request
        )
        self.assertEqual(requested_pids, ["AA8572", "AA8573"])
        self.assertEqual([record["pid"] for record in records], ["AA8572", "AA8573"])
        self.assertEqual(errors, {})

    def test_invalid_ngs_pid_does_not_suppress_other_records(self) -> None:
        def fake_request(url: str) -> list[dict]:
            pid = parse_qs(urlparse(url).query)["pid"][0]
            if pid == "AA8572":
                raise ControlAuditError("ArcGIS service error: Invalid pid; process terminated.")
            return [{"pid": pid, "posDatum": "NAD 83(2011)", "posOrder": "1"}]

        records, errors = fetch_ngs_records(
            ["AA8572", "AA8573"], request_json=fake_request
        )
        self.assertEqual([record["pid"] for record in records], ["AA8573"])
        self.assertIn("AA8572", errors)
        self.assertNotIn("AA8573", errors)

    def test_unexpected_ngs_response_shape_is_recorded(self) -> None:
        def fake_request(url: str) -> dict:
            return {"unexpected": "object"}

        records, errors = fetch_ngs_records(["AA8572"], request_json=fake_request)
        self.assertEqual(records, [])
        self.assertIn("JSON array", errors["AA8572"])

    def test_ngs_radial_query_uses_meter_radius(self) -> None:
        requested_urls: list[str] = []

        def fake_request(url: str) -> list[dict]:
            requested_urls.append(url)
            return [{"pid": "AA8572", "posDatum": "NAD 83(2011)", "netAccHz": "1.44"}]

        records = fetch_ngs_radial_records(38.62415, -90.1851111111, 5000, request_json=fake_request)
        query = parse_qs(urlparse(requested_urls[0]).query)
        self.assertEqual(query["lat"], ["38.6241500000"])
        self.assertEqual(query["lon"], ["-90.1851111111"])
        self.assertEqual(query["radius"], ["5000.0"])
        self.assertEqual(query["units"], ["METER"])
        self.assertEqual(records[0]["pid"], "AA8572")

    def test_ngs_radial_query_rejects_unexpected_shape(self) -> None:
        def fake_request(url: str) -> dict:
            return {"unexpected": "object"}

        with self.assertRaisesRegex(ControlAuditError, "radial API"):
            fetch_ngs_radial_records(38.62415, -90.1851111111, 5000, request_json=fake_request)

    def test_ngs_photo_index_extracts_only_matching_station_images(self) -> None:
        page = """
        <html><body>
          <a href="/cgi-bin/get_image.prl?PROCESSING=get_image&PID=AA8574&
          filename=AA8574-1.jpg">photo</a>
          <a href="/cgi-bin/get_image.prl?PROCESSING=get_image&PID=AA8573&filename=AA8573-1.jpg">other station</a>
          <a href="/cgi-bin/ds_mark.prl?PidBox=AA8574.pdf">datasheet</a>
        </body></html>
        """
        urls = extract_ngs_photo_urls(page, "AA8574")
        self.assertEqual(len(urls), 1)
        self.assertIn("AA8574-1.jpg", urls[0])
        self.assertIn("geodesy.noaa.gov", urls[0])

    def test_candidate_station_documents_are_downloaded_to_research_artifact(self) -> None:
        features = [
            {
                "pid": "AA8572", "horizontal_order": "1",
                "station_details_url": "https://agriculture.mo.gov/weights/landsurvey/AA8572.pdf",
            },
            {
                "pid": "JC0188", "horizontal_order": "N/A",
                "station_details_url": "https://www.ngs.noaa.gov/cgi-bin/ds_mark.prl?PidBox=JC0188.pdf",
            },
            {
                "pid": "AA8575", "horizontal_order": "1",
                "station_details_url": "https://agriculture.mo.gov/weights/landsurvey/AA8575.pdf",
            },
        ]
        ngs_records = [
            {"pid": "AA8572", "posOrder": " ", "netAccHz": "1.44"},
            {"pid": "JC0188", "posOrder": " ", "netAccHz": " "},
        ]
        radial_records = [
            {"pid": "JC1598", "posOrder": "3", "netAccHz": " "},
            {
                "pid": "JC0044", "posOrder": " ", "netAccHz": " ",
                "vertOrder": "1", "vertClass": "1", "condition": "GOOD",
                "lastRecovered": "20260516", "distance_from_search_center_m": 589.55,
            },
        ]
        requested: list[str] = []

        def fake_download(url: str) -> tuple[bytes, str]:
            requested.append(url)
            return b"%PDF-1.7 test document", "application/pdf"

        with tempfile.TemporaryDirectory() as directory:
            results = download_station_documents(
                features, ngs_records, radial_records, Path(directory), fetch_bytes=fake_download
            )
            self.assertEqual(len(results), 15)
            self.assertTrue(all(item["status"] == "downloaded" for item in results))
            self.assertEqual(len(requested), 15)
            self.assertEqual(len(list(Path(directory).iterdir())), 15)
            self.assertEqual(
                sum(item["source"] == "noaa_ngs_local_accuracy" for item in results), 5
            )
            self.assertEqual(
                sum(item["source"] == "noaa_ngs_photo_list" for item in results), 4
            )

    def test_wrong_output_crs_is_rejected(self) -> None:
        def fake_request(url: str) -> dict:
            return {"spatialReference": {"wkid": 4326}, "features": []}

        with self.assertRaisesRegex(ControlAuditError, "Expected EPSG:26915"):
            fetch_control_points(request_json=fake_request)

    def test_api_error_is_rejected(self) -> None:
        def fake_request(url: str) -> dict:
            return {"error": {"code": 400, "message": "Bad query"}}

        with self.assertRaises(ControlAuditError):
            fetch_control_points(request_json=fake_request)

    def test_audit_attaches_ngs_metadata_without_interpreting_it(self) -> None:
        feature = {"pid": "AA8572", "station_name": "CSL-12", "horizontal_order": "1"}
        ngs_record = {
            "pid": "AA8572", "posDatum": "NAD 83(2011)", "epoch": "2010.00",
            "posOrder": "1", "netAccHz": "0.02", "stability": "B",
        }
        radial_record = {"pid": "AA8572", "name": "CSL-12", "netAccHz": "1.44"}
        vertical_record = {
            "pid": "JC0044", "name": "A 226", "vertOrder": "1", "vertClass": "1",
            "vertDatum": "NAVD 88", "orthoHt": "138.167", "condition": "GOOD",
            "stability": "B", "lastRecovered": "20260516",
            "distance_from_search_center_m": 589.55,
        }
        audit = build_audit(
            [feature], 0, SEARCH_CENTER_X, SEARCH_CENTER_Y, 5000, "2026-12-28T00:00:00Z",
            ngs_records=[ngs_record], ngs_status={"status": "success", "matched_pid_count": 1},
            ngs_radial_records=[radial_record, vertical_record], ngs_radial_status={"status": "success"},
        )
        self.assertEqual(feature["ngs_record"], ngs_record)
        self.assertEqual(audit["ngs_cross_reference"]["position_datum_counts"], {"NAD 83(2011)": 1})
        self.assertEqual(audit["ngs_cross_reference"]["horizontal_order_counts"], {"1": 1})
        self.assertEqual(audit["ngs_accuracy_metadata"]["netAccHz_units"], "cm")
        self.assertEqual(audit["ngs_radial_search"]["records_with_network_accuracy"][0]["netAccHz_units"], "cm")
        self.assertEqual(audit["ngs_radial_search"]["records_with_network_accuracy"][0]["netAccHz_confidence"], "95% (FGDC)")
        self.assertEqual(audit["ngs_radial_search"]["vertical_order_counts"], {"1": 1})
        self.assertEqual(
            audit["ngs_radial_search"]["nearby_vertical_control_candidates"][0]["pid"], "JC0044"
        )
        self.assertIn("blank licenseInfo", audit["source"]["license_status"])

    def test_audit_keeps_search_center_limitation_explicit(self) -> None:
        audit = build_audit([], 0, SEARCH_CENTER_X, SEARCH_CENTER_Y, 5000, "2026-12-28T00:00:00Z")
        self.assertIn("blank licenseInfo", audit["source"]["license_status"])
        self.assertIn("not the Gateway Arch midpoint", audit["query"]["search_center"]["reference"])
        self.assertEqual(audit["summary"]["feature_count"], 0)


if __name__ == "__main__":
    unittest.main()
