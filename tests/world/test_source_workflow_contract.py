from pathlib import Path
import unittest


WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "microsoft-residential-context.yml"


class SourceWorkflowContractTests(unittest.TestCase):
    def test_pull_requests_do_not_attempt_external_source_acquisition(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("if: github.event_name != 'pull_request'", workflow)
        self.assertIn("  pull_request:", workflow)
        self.assertIn("  push:", workflow)
        self.assertIn("  workflow_dispatch:", workflow)


if __name__ == "__main__":
    unittest.main()
