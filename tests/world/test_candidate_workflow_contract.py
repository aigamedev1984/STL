from pathlib import Path
import unittest


WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "build-static-world-candidate.yml"


class CandidateWorkflowContractTests(unittest.TestCase):
    def test_download_and_package_use_verified_source_and_business_run_ids(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        source_run = "${{ steps.source-provenance.outputs.source_run_id }}"
        business_run = "${{ steps.source-provenance.outputs.business_run_id }}"
        self.assertIn(f"run-id: {source_run}", workflow)
        self.assertIn(f'--source-run-id "{source_run}"', workflow)
        self.assertIn(f'--business-run-id "{business_run}"', workflow)
        self.assertNotIn('--source-run-id "${{ env.SOURCE_RUN_ID }}"', workflow)
        self.assertNotIn('--business-run-id "${{ env.BUSINESS_RUN_ID }}"', workflow)


if __name__ == "__main__":
    unittest.main()
