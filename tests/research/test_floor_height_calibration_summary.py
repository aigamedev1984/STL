from __future__ import annotations
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUMMARY = json.loads((ROOT / "research/results/floor-height-calibration-summary.json").read_text())

class FloorHeightCalibrationSummaryTests(unittest.TestCase):
    def test_summary_is_provenance_backed_and_rejects_floor_count_fallback(self):
        self.assertEqual(SUMMARY["source"]["release"], "2026-12-16.0")
        self.assertRegex(SUMMARY["source"]["featureDataSha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(SUMMARY["coverage"]["pairedCalibrationCount"], 49)
        self.assertEqual(SUMMARY["coverage"]["floorOnlyCandidatePoolCount"], 193)
        self.assertFalse(SUMMARY["qualityGate"]["candidateGenerationEnabled"])
        self.assertEqual(SUMMARY["qualityGate"]["floorOnlyRejectedByQualityGateCount"], 193)
        self.assertEqual(SUMMARY["qualityGate"]["candidateEstimateCount"], 0)
        self.assertEqual(SUMMARY["coverage"]["floorOnlyRejectedByQualityGateCount"], 193)
        self.assertEqual(SUMMARY["source"]["qualityGateVerification"]["workflowRunId"], 52357216040)
        self.assertEqual(SUMMARY["source"]["qualityGateVerification"]["featureDataSha256"],
                         SUMMARY["source"]["featureDataSha256"])
        self.assertGreater(SUMMARY["overallLeaveOneOut"]["meanAbsoluteErrorMeters"],
                           SUMMARY["qualityGate"]["thresholds"]["maxMeanAbsoluteErrorMeters"])
        self.assertGreater(SUMMARY["overallLeaveOneOut"]["p90AbsoluteErrorMeters"],
                           SUMMARY["qualityGate"]["thresholds"]["maxP90AbsoluteErrorMeters"])
        self.assertLess(SUMMARY["overallLeaveOneOut"]["within5MetersPercent"],
                        SUMMARY["qualityGate"]["thresholds"]["minimumWithin5MetersPercent"])
        self.assertTrue(all(value is False for value in SUMMARY["qualityGate"]["subtypeModelPass"].values()))

if __name__ == "__main__":
    unittest.main()
