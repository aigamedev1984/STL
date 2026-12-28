import unittest
from pathlib import Path


class WorkflowOptInConditionTests(unittest.TestCase):
    def test_ngs_and_relation_refreshes_install_imagery_environment(self):
        workflow = Path(".github/workflows/usgs-lidar-preflight.yml").read_text(encoding="utf-8")
        dependency_step = workflow.split("name: Validate isolated orthophoto overlay dependencies and tests", 1)[1]
        dependency_condition = dependency_step.split("run:", 1)[0]
        self.assertIn("[refresh-ngs-control-imagery]", dependency_condition)
        self.assertIn("[refresh-osm-relations]", dependency_condition)

    def test_projection_environment_is_reserved_for_msdis_projection_refresh(self):
        workflow = Path(".github/workflows/usgs-lidar-preflight.yml").read_text(encoding="utf-8")
        dependency_step = workflow.split("name: Validate isolated projection research dependencies", 1)[1]
        dependency_condition = dependency_step.split("run:", 1)[0]
        self.assertIn("[refresh-msdis-imagery]", dependency_condition)
        self.assertNotIn("[refresh-ngs-control-imagery]", dependency_condition)

    def test_ngs_and_relation_commands_use_imagery_environment(self):
        workflow = Path(".github/workflows/usgs-lidar-preflight.yml").read_text(encoding="utf-8")
        self.assertIn(".venv-imagery/bin/python scripts/research/export_msdis_qa_sample.py --output-dir artifacts/ngs-control-5km-qa/aa8572", workflow)
        self.assertIn(".venv-imagery/bin/python scripts/research/query_osm_parent_relations.py", workflow)


if __name__ == "__main__":
    unittest.main()
