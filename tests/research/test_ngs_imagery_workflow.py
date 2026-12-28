import unittest
from pathlib import Path


class NgsImageryWorkflowScopeTests(unittest.TestCase):
    def test_ngs_and_relation_tokens_install_imagery_environment(self):
        repository_root = Path(__file__).resolve().parents[2]
        workflow = (repository_root / ".github" / "workflows" / "usgs-lidar-preflight.yml").read_text(encoding="utf-8")
        dependency_step = workflow.split("name: Validate isolated orthophoto overlay dependencies and tests", 1)[1]
        dependency_condition = dependency_step.split("run:", 1)[0]
        self.assertIn("[refresh-ngs-control-imagery]", dependency_condition)
        self.assertIn("[refresh-osm-relations]", dependency_condition)

    def test_projection_environment_is_not_installed_for_ngs_only_refresh(self):
        repository_root = Path(__file__).resolve().parents[2]
        workflow = (repository_root / ".github" / "workflows" / "usgs-lidar-preflight.yml").read_text(encoding="utf-8")
        dependency_step = workflow.split("name: Validate isolated projection research dependencies", 1)[1]
        dependency_condition = dependency_step.split("run:", 1)[0]
        self.assertIn("[refresh-msdis-imagery]", dependency_condition)
        self.assertNotIn("[refresh-ngs-control-imagery]", dependency_condition)

    def test_missouri_control_imagery_job_exports_only_covered_missouri_candidates(self):
        repository_root = Path(__file__).resolve().parents[2]
        workflow = (repository_root / ".github" / "workflows" / "usgs-lidar-preflight.yml").read_text(encoding="utf-8")
        self.assertIn("--sample-name aa8572", workflow)
        self.assertIn("--sample-name aa8573", workflow)
        self.assertIn("--sample-name aa8574", workflow)
        self.assertNotIn("--sample-name df7917", workflow)


if __name__ == "__main__":
    unittest.main()
