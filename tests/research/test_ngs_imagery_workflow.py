import unittest
from pathlib import Path


class NgsImageryWorkflowScopeTests(unittest.TestCase):
    def test_missouri_control_imagery_job_exports_only_covered_missouri_candidates(self):
        repository_root = Path(__file__).resolve().parents[2]
        workflow = (repository_root / ".github" / "workflows" / "usgs-lidar-preflight.yml").read_text(encoding="utf-8")
        self.assertIn("--sample-name aa8572", workflow)
        self.assertIn("--sample-name aa8573", workflow)
        self.assertIn("--sample-name aa8574", workflow)
        self.assertNotIn("--sample-name df7917", workflow)


if __name__ == "__main__":
    unittest.main()
