import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from scripts.research.query_osm_parent_relations import ensure_repository_root_on_path, main


class OSMParentRelationCliTests(unittest.TestCase):
    def test_standalone_cli_adds_repository_root_to_python_path(self):
        with patch.object(sys, "path", ["/temporary/working/directory"]):
            repository_root = ensure_repository_root_on_path()
            self.assertEqual(sys.path[0], str(repository_root))
            self.assertTrue((repository_root / "scripts" / "research").is_dir())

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
