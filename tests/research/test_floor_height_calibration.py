from __future__ import annotations
import unittest
from scripts.research.analyze_floor_height_calibration import GATEWAY_ARCH_PARENT_ID, build_floor_height_report

def sources(*datasets):
    return [{"dataset": dataset, "record_id": "way:1"} for dataset in (datasets or ("OpenStreetMap",))]

def fixture(count=30):
    records = [{"id": f"b{i}", "heightMeters": 9.0, "numFloors": 3,
                "subtype": "residential", "sources": sources()} for i in range(count)]
    records.append({"id": "missing", "heightMeters": None, "numFloors": 4,
                    "subtype": "residential", "sources": sources()})
    return {"release": "2026-12-16.0", "aoiResults": {
        "building": {"featureAudit": records}, "building_part": {"featureAudit": []}}}

class FloorHeightCalibrationTests(unittest.TestCase):
    def test_builds_low_confidence_unreviewed_candidate(self):
        report = build_floor_height_report(fixture())
        self.assertEqual(report["coverage"]["pairedCalibrationCount"], 30)
        self.assertEqual(report["coverage"]["floorOnlyWithModelCount"], 1)
        candidate = report["calibration"]["candidateEstimates"][0]
        self.assertEqual(candidate["featureId"], "missing")
        self.assertAlmostEqual(candidate["estimatedHeightMeters"], 12.0)
        self.assertEqual(candidate["confidence"], "low")
        self.assertFalse(candidate["productionEligible"])

    def test_parent_with_parts_is_replaced_by_parts(self):
        data = fixture()
        data["aoiResults"]["building"]["featureAudit"].append({
            "id": "parent", "heightMeters": 20, "numFloors": 5, "sources": sources()})
        data["aoiResults"]["building_part"]["featureAudit"].append({
            "id": "part", "buildingId": "parent", "heightMeters": 12,
            "numFloors": 3, "subtype": "office", "sources": sources()})
        report = build_floor_height_report(data)
        self.assertEqual(report["selection"]["parentRecordsReplacedByParts"], 1)
        self.assertEqual(report["coverage"]["pairedCalibrationCount"], 31)

    def test_excludes_arch_and_mixed_lineage(self):
        data = fixture()
        data["aoiResults"]["building"]["featureAudit"].extend([
            {"id": GATEWAY_ARCH_PARENT_ID, "heightMeters": 192, "numFloors": 63, "sources": sources()},
            {"id": "mixed", "heightMeters": 12, "numFloors": 4,
             "sources": sources("OpenStreetMap", "Microsoft ML Buildings")}])
        report = build_floor_height_report(data)
        excluded = report["calibration"]["excludedReasonCounts"]
        self.assertEqual(excluded["gateway_arch_dedicated_landmark"], 1)
        self.assertEqual(excluded["source_lineage_not_osm_only"], 1)

    def test_filters_implausible_floor_and_ratio_values(self):
        data = fixture()
        data["aoiResults"]["building"]["featureAudit"].extend([
            {"id": "ratio", "heightMeters": 100, "numFloors": 5, "sources": sources()},
            {"id": "floors", "heightMeters": 12, "numFloors": 70, "sources": sources()}])
        excluded = build_floor_height_report(data)["calibration"]["excludedReasonCounts"]
        self.assertEqual(excluded["height_to_floor_ratio_outside_2_to_8"], 1)
        self.assertEqual(excluded["floor_count_outside_1_to_50"], 1)

    def test_small_sample_does_not_generate_candidates(self):
        report = build_floor_height_report(fixture(8))
        self.assertIsNone(report["calibration"]["overallModel"])
        self.assertEqual(report["coverage"]["floorOnlyWithoutModelCount"], 1)

    def test_subtype_model_used_when_sample_count_is_sufficient(self):
        data = fixture()
        for i in range(10):
            data["aoiResults"]["building"]["featureAudit"].append({
                "id": f"office{i}", "heightMeters": 15, "numFloors": 3,
                "subtype": "office", "sources": sources()})
        data["aoiResults"]["building"]["featureAudit"].append({
            "id": "office-missing", "heightMeters": None, "numFloors": 5,
            "subtype": "office", "sources": sources()})
        report = build_floor_height_report(data)
        candidate = next(x for x in report["calibration"]["candidateEstimates"] if x["featureId"] == "office-missing")
        self.assertEqual(candidate["calibrationModel"], "subtype")
        self.assertAlmostEqual(candidate["estimatedHeightMeters"], 25.0)

    def test_poor_leave_one_out_fit_blocks_candidate_generation(self):
        data = fixture(20)
        records = data["aoiResults"]["building"]["featureAudit"]
        for index in range(10):
            records.append({"id": f"tall-floor-ratio-{index}", "heightMeters": 18,
                "numFloors": 3, "subtype": "residential", "sources": sources()})
        report = build_floor_height_report(data)
        self.assertFalse(report["calibration"]["qualityGate"]["overallModelPass"])
        self.assertFalse(report["calibration"]["qualityGate"]["subtypeModelPass"]["residential"])
        self.assertEqual(report["calibration"]["candidateEstimates"], [])
        self.assertEqual(report["coverage"]["floorOnlyRejectedByQualityGateCount"], 1)

    def test_falls_back_to_passing_overall_model_when_subtype_fails(self):
        data = fixture(100)
        records = data["aoiResults"]["building"]["featureAudit"]
        for index in range(10):
            records.append({"id": f"office-pair-{index}", "heightMeters": 9 if index < 5 else 24,
                "numFloors": 3, "subtype": "office", "sources": sources()})
        records.append({"id": "office-floor-only", "heightMeters": None,
            "numFloors": 5, "subtype": "office", "sources": sources()})
        report = build_floor_height_report(data)
        self.assertFalse(report["calibration"]["qualityGate"]["subtypeModelPass"]["office"])
        self.assertTrue(report["calibration"]["qualityGate"]["overallModelPass"])
        candidate = next(x for x in report["calibration"]["candidateEstimates"] if x["featureId"] == "office-floor-only")
        self.assertEqual(candidate["calibrationModel"], "local_overall")
        self.assertAlmostEqual(candidate["estimatedHeightMeters"], 15.0)

    def test_requires_pinned_release(self):
        with self.assertRaises(ValueError):
            build_floor_height_report({"aoiResults": {}})

if __name__ == "__main__":
    unittest.main()
