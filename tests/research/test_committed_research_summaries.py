import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class CommittedResearchSummaryTests(unittest.TestCase):
    def load_json(self, relative_path):
        with (ROOT / relative_path).open(encoding="utf-8") as handle:
            return json.load(handle)

    def test_osm_overture_unmatched_summary_is_bounded_and_provenanced(self):
        data = self.load_json("research/results/osm-overture-unmatched-source-audit-2026-12-28.json")
        self.assertEqual(data["schemaVersion"], 1)
        self.assertEqual(data["counts"]["unmatchedOsmParents"], 1)
        self.assertEqual(data["counts"]["unmatchedOsmParts"], 1)
        parent = data["unmatchedOsmParents"][0]
        part = data["unmatchedOsmBuildingParts"][0]
        self.assertGreater(parent["sameTypeOvertureUnionCoveragePercent"], 0)
        self.assertLess(parent["sameTypeOvertureUnionCoveragePercent"], 100)
        self.assertEqual(part["parentBuildingUnionCoveragePercent"], 99.998)
        self.assertEqual(part["sameTypeOvertureUnionCoveragePercent"], 0)

    def test_ngs_inventory_candidates_have_accuracy_and_recovery_metadata(self):
        data = self.load_json("research/results/ngs-control-5km-summary.json")
        self.assertEqual(data["inventory"]["records"], 61)
        self.assertEqual(len(data["selectedMissouriCandidates"]), 3)
        for mark in data["selectedMissouriCandidates"]:
            self.assertEqual(mark["datum"], "NAD 83(2011)")
            self.assertLess(mark["horizontalNetworkAccuracy95PercentCm"], 2.0)
            self.assertEqual(mark["condition"], "GOOD")
            self.assertTrue(mark["lastRecovered"])

    def test_gateway_arch_reference_contains_published_shape_parameters(self):
        data = self.load_json("research/results/gateway-arch-design-reference-summary.json")
        self.assertEqual(data["overallDimensions"]["heightFeet"], 630)
        self.assertEqual(data["overallDimensions"]["widthFeet"], 630)
        self.assertEqual(data["crossSection"]["sideAtBaseFeet"], 54)
        self.assertEqual(data["crossSection"]["sideAtApexFeet"], 17)
        self.assertEqual(data["construction"]["sectionCount"], 142)
        self.assertAlmostEqual(data["centroidCurve"]["AFeet"], 68.7672)

    def test_msdis_overlay_and_relation_audit_summary_preserves_limitations(self):
        data = self.load_json("research/results/msdis-footprint-overlay-qa-2026-12-28.json")
        self.assertEqual(data["provenance"]["workflowRunId"], 52323448100)
        self.assertEqual(data["samples"][0]["osmFootprints"], 11)
        self.assertEqual(data["samples"][1]["overtureFootprints"], 75)
        self.assertFalse(data["relationAudit"]["succeeded"])
        self.assertEqual(data["coordinateOperation"]["providerAccuracyEstimateMeters"], 4.0)


if __name__ == "__main__":
    unittest.main()
