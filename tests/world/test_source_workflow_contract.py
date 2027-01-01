from pathlib import Path
import unittest


WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "microsoft-residential-context.yml"


class SourceWorkflowContractTests(unittest.TestCase):
    def test_pull_requests_do_not_attempt_external_source_acquisition(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        job = "  build-and-validate:\n    # Pull requests run the offline contract/unit suite; external source acquisition is main-push/manual only.\n    if: github.event_name != 'pull_request'\n"
        self.assertIn(job, workflow)
        self.assertIn("  pull_request:", workflow)
        self.assertIn("  push:", workflow)
        self.assertIn("  workflow_dispatch:", workflow)


if __name__ == "__main__":
    unittest.main()
