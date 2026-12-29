import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "audit_fema_usa_structures.py"
SPEC = importlib.util.spec_from_file_location("audit_fema_usa_structures", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FemaUsaStructuresAuditTests(unittest.TestCase):
    def test_summarize_preserves_geometry_and_classifies_occupancy(self):
        result = {
            "radiusMeters": 250,
            "features": [
                {
                    "attributes": {
                        "OBJECTID": 11, "OCC_CLS": "Residential",
                        "PROP_ADDR": "2185 Clifton Ave", "IMAGE_DATE": 1700000000000,
                    },
                    "geometry": {"rings": [[[1, 2], [2, 2], [2, 3], [1, 2]]]},
                },
                {"attributes": {"OBJECTID": 12, "OCC_CLS": "Commercial"}, "geometry": {"rings": []}},
            ],
        }
        report = MODULE.summarize(
            "2185 Clifton Ave", -90.3, 38.63, "2185 Clifton Ave, St. Louis, MO", result
        )
        self.assertEqual(report["result"]["featureCount"], 2)
        self.assertEqual(report["result"]["occupancyCounts"], {"Commercial": 1, "Residential": 1})
        self.assertEqual(report["result"]["addressAttributeMatches"], [11])
        self.assertIn("geometry", report["result"]["features"][0])
        self.assertEqual(report["source"]["documentedMinimumStructureAreaSquareFeet"], 450)

    def test_query_structures_uses_bounded_radius_and_paginates_ids(self):
        calls = []
        def fake_json_request(url, timeout=45):
            calls.append(url)
            if len(calls) == 1:
                return {"objectIds": list(range(1, 502))}
            return {"features": [{"attributes": {"OBJECTID": int(value)}} for value in
                    __import__("urllib.parse", fromlist=["parse_qs"]).parse_qs(
                        __import__("urllib.parse", fromlist=["urlparse"]).urlparse(url).query
                    )["objectIds"][0].split(",")]}
        with patch.object(MODULE, "_json_request", side_effect=fake_json_request):
            result = MODULE.query_structures(-90.3, 38.63, 300)
        self.assertEqual(result["objectIdCount"], 501)
        self.assertEqual(len(result["features"]), 501)
        self.assertEqual(len(calls), 3)
        self.assertIn("distance=300", calls[0])
        self.assertIn("outSR=4326", calls[1])

    def test_rejects_out_of_range_search_radius(self):
        # Guard is enforced by the CLI before network access.
        with patch.object(MODULE, "geocode_address") as geocode:
            with patch("sys.argv", ["audit", "--address", "x", "--radius-m", "1", "--output", "out.json"]):
                with self.assertRaises(SystemExit):
                    MODULE.main()
            geocode.assert_not_called()


if __name__ == "__main__":
    unittest.main()
