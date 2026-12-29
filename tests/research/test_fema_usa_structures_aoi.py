import gzip
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "extract_fema_usa_structures_aoi.py"
SPEC = importlib.util.spec_from_file_location("extract_fema_usa_structures_aoi", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FemaAoiExtractionTests(unittest.TestCase):
    def test_extracts_geojsonl_and_reports_source_quality_dimensions(self):
        class FakeConnection:
            def __init__(self):
                self.rows = []
            def execute(self, statement, parameters=None):
                if statement.startswith("DESCRIBE"):
                    self.rows = [(name,) for name in ["UUID", "OCC_CLS", "SOURCE", "VAL_METHOD", "IMAGE_DATE", "geometry"]]
                else:
                    self.rows = [(
                        "uuid-1", "Residential", "ORNL", "Manual", "2024-10-09",
                        '{"type":"Polygon","coordinates":[[[0,0],[1,0],[1,1],[0,0]]]}',
                    )]
                return self
            def fetchall(self):
                return self.rows
            def close(self):
                pass

        fake_connection = FakeConnection()
        fake_module = SimpleNamespace(connect=lambda *_: fake_connection)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "fema-aoi.geojsonl.gz"
            summary_path = Path(directory) / "summary.json"
            with patch.dict("sys.modules", {"duckdb": fake_module}):
                report = MODULE.extract_aoi(output, summary_path)
            with gzip.open(output, "rt", encoding="utf-8") as stream:
                feature = json.loads(stream.readline())
            self.assertEqual(feature["id"], "uuid-1")
            self.assertEqual(feature["geometry"]["type"], "Polygon")
            self.assertEqual(report["summary"]["featureCount"], 1)
            self.assertEqual(report["summary"]["residentialCount"], 1)
            self.assertEqual(report["summary"]["validationMethodCounts"], {"Manual": 1})
            self.assertEqual(json.loads(summary_path.read_text())["source"]["missouriDeliveryVintage"], "2025-09-13")

    def test_aoi_matches_citywide_microsoft_context_bounds(self):
        self.assertEqual(len(MODULE.STL_AOI_BBOX), 4)
        self.assertLess(MODULE.STL_AOI_BBOX[0], MODULE.STL_AOI_BBOX[2])
        self.assertLess(MODULE.STL_AOI_BBOX[1], MODULE.STL_AOI_BBOX[3])


if __name__ == "__main__":
    unittest.main()
