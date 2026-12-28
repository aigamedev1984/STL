import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.query_osm_parent_relations import main


class OSMParentRelationCliTests(unittest.TestCase):
    def test_cli_import_fallback_is_present_for_direct_execution(self):
        repository_root = Path(__file__).resolve().parents[2]
        source = (repository_root / "scripts" / "research" / "query_osm_parent_relations.py").read_text(encoding="utf-8")
        self.assertIn("from inspect_msdis_footprint_alignment import query_osm_api_parent_relations", source)
        self.assertIn("except ModuleNotFoundError as exc", source)

    def test_writes_successful_api_report(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "nested" / "relations.json"
            result = main(["--output", str(output)], lambda: {
                "querySucceeded": True,
                "queryMethod": "osm_api",
                "relationCount": 1,
                "parentRelations": [{"relationId": 10}],
            })
            self.assertEqual(result, 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["parentRelations"][0]["relationId"], 10)

    def test_writes_diagnostic_and_returns_failure_when_api_unavailable(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "relations.json"
            result = main(["--output", str(output)], lambda: {
                "querySucceeded": False,
                "queryMethod": "osm_api",
                "apiErrors": [{"wayId": 123, "error": "unavailable"}],
            })
            self.assertEqual(result, 1)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertFalse(report["querySucceeded"])


if __name__ == "__main__":
    unittest.main()
