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
                        "PROP_ADDR": "4750 Hamburg Ave, St. Louis, MO 63123", "IMAGE_DATE": 1700000000000,
                    },
                    "geometry": {"rings": [[[1, 2], [2, 2], [2, 3], [1, 2]]]},
                },
                {"attributes": {"OBJECTID": 12, "OCC_CLS": "Commercial"}, "geometry": {"rings": []}},
            ],
        }
        report = MODULE.summarize(
            "4750 Hamburg Ave, St. Louis, MO 63123", -90.3, 38.63, "4750 Hamburg Ave, St. Louis, MO 63123, St. Louis, MO", result
        )
        self.assertEqual(report["result"]["featureCount"], 2)
        self.assertEqual(report["result"]["occupancyCounts"], {"Commercial": 1, "Residential": 1})
        self.assertEqual(report["result"]["addressAttributeMatches"], [11])
        self.assertIn("geometry", report["result"]["features"][0])
        self.assertEqual(report["source"]["documentedMinimumStructureAreaSquareFeet"], 450)

    def test_query_structures_uses_local_envelope_against_geoparquet(self):
        import sys
        from types import SimpleNamespace

        class FakeConnection:
            def __init__(self):
                self.rows = []
                self.sql = []
            def execute(self, statement, parameters=None):
                self.sql.append((statement, parameters))
                if statement.startswith("DESCRIBE"):
                    self.rows = [(name,) for name in ["OCC_CLS", "PROP_ADDR", "SQFEET", "geometry"]]
                else:
                    self.rows = [("Residential", "4750 Hamburg Ave, St. Louis, MO 63123", 1600.0,
                                  '{"type":"Polygon","coordinates":[[[1,2],[2,2],[2,3],[1,2]]]}')]
                return self
            def fetchall(self):
                return self.rows
            def close(self):
                pass

        fake_connection = FakeConnection()
        fake_module = SimpleNamespace(connect=lambda *_: fake_connection)
        with patch.dict(sys.modules, {"duckdb": fake_module}):
            result = MODULE.query_structures(-90.3, 38.63, 300)
        self.assertEqual(result["objectIdCount"], 1)
        self.assertEqual(result["sourceVintage"], "2025-09-13")
        self.assertEqual(result["features"][0]["attributes"]["PROP_ADDR"], "4750 Hamburg Ave, St. Louis, MO 63123")
        self.assertEqual(result["features"][0]["geometry"]["type"], "Polygon")
        query_sql, query_params = fake_connection.sql[-1]
        self.assertIn("ST_MakeEnvelope", query_sql)
        self.assertEqual(query_params[1:], [-90.3 - 300/(110500*__import__("math").cos(__import__("math").radians(38.63))),
                                            38.63 - 300/110500,
                                            -90.3 + 300/(110500*__import__("math").cos(__import__("math").radians(38.63))),
                                            38.63 + 300/110500])

    def test_exports_and_validates_missouri_aerial_png(self):
        class FakeResponse:
            headers = {"Content-Type": "image/png"}
            def __enter__(self):
                return self
            def __exit__(self, *_):
                return False
            def read(self):
                return bytes([137, 80, 78, 71, 13, 10, 26, 10]) + b"fake-image-data"

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "aerial.png"
            with patch.object(MODULE.urllib.request, "urlopen", return_value=FakeResponse()):
                metadata = MODULE.export_aerial_imagery(-90.2944, 38.6163, output)
            self.assertTrue(output.exists())
            self.assertEqual(output.read_bytes()[:8], bytes([137, 80, 78, 71, 13, 10, 26, 10]))
            self.assertEqual(metadata["license"], "CC BY 4.0")
            self.assertEqual(metadata["width"], 1024)

    def test_rejects_out_of_range_search_radius(self):
        # Guard is enforced by the CLI before network access.
        with patch.object(MODULE, "geocode_address") as geocode:
            with patch("sys.argv", ["audit", "--address", "x", "--radius-m", "1", "--output", "out.json", "--imagery-output", "out.png"]):
                with self.assertRaises(SystemExit):
                    MODULE.main()
            geocode.assert_not_called()


if __name__ == "__main__":
    unittest.main()
