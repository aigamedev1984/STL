"""Research-only local floor-count/height calibration audit."""
from __future__ import annotations
import argparse, hashlib, json, math, statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GATEWAY_ARCH_PARENT_ID = "a185e8da-ec77-4bbb-bb7e-55b882691d51"
MIN_OVERALL_PAIRS, MIN_SUBTYPE_PAIRS = 30, 10
MAX_LOO_MAE_METERS = 3.0
MAX_LOO_P90_METERS = 6.0
MIN_WITHIN_5_METERS_PERCENT = 80.0

def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None

def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower, upper = math.floor(position), math.ceil(position)
    return ordered[lower] if lower == upper else ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)

def _feature_data_sha256(document: dict[str, Any]) -> str:
    results = document.get("aoiResults") or {}
    normalized = {}
    for feature_type in ("building", "building_part"):
        records = (results.get(feature_type) or {}).get("featureAudit") or []
        normalized[feature_type] = sorted(records, key=lambda item: str(item.get("id", "")))
    payload = json.dumps({"release": document.get("release"), "features": normalized},
                         sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()

def _osm_only(record: dict[str, Any]) -> bool:
    datasets = {str(item.get("dataset")) for item in (record.get("sources") or [])
                if isinstance(item, dict) and item.get("dataset")}
    return datasets == {"OpenStreetMap"}

def _selected_features(document: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    results = document.get("aoiResults") or {}
    parents = (results.get("building") or {}).get("featureAudit") or []
    parts = (results.get("building_part") or {}).get("featureAudit") or []
    if not isinstance(parents, list) or not isinstance(parts, list):
        raise ValueError("input must contain building and building_part featureAudit arrays")
    parent_ids = {str(item.get("buildingId")) for item in parts
                  if isinstance(item, dict) and item.get("buildingId") is not None}
    selected, replaced = [], 0
    for item in parents:
        if not isinstance(item, dict) or item.get("id") is None:
            continue
        if str(item["id"]) in parent_ids:
            replaced += 1
            continue
        selected.append({**item, "featureType": "building"})
    for item in parts:
        if isinstance(item, dict) and item.get("id") is not None:
            selected.append({**item, "featureType": "building_part"})
    selected.sort(key=lambda item: (item["featureType"], str(item["id"])))
    return selected, {"parentFeatureCount": len(parents), "buildingPartFeatureCount": len(parts),
                      "parentRecordsReplacedByParts": replaced, "selectedFeatureCount": len(selected)}

def _model(samples: list[dict[str, Any]]) -> dict[str, Any]:
    ratios = [item["metresPerFloor"] for item in samples]
    median = statistics.median(ratios)
    return {"sampleCount": len(samples), "medianMetersPerFloor": median,
            "p10MetersPerFloor": _percentile(ratios, .10), "p90MetersPerFloor": _percentile(ratios, .90),
            "medianAbsoluteDeviationMetersPerFloor": statistics.median([abs(x-median) for x in ratios]),
            "minimumMetersPerFloor": min(ratios), "maximumMetersPerFloor": max(ratios)}

def _leave_one_out(samples: list[dict[str, Any]]) -> dict[str, Any] | None:
    if len(samples) < 10:
        return None
    errors = []
    for sample in samples:
        remaining = [item["metresPerFloor"] for item in samples if item is not sample]
        if len(remaining) >= 9:
            errors.append(sample["numFloors"] * statistics.median(remaining) - sample["heightMeters"])
    if not errors:
        return None
    absolute = [abs(x) for x in errors]
    return {"sampleCount": len(errors), "meanBiasMeters": statistics.fmean(errors),
            "meanAbsoluteErrorMeters": statistics.fmean(absolute),
            "medianAbsoluteErrorMeters": statistics.median(absolute),
            "p90AbsoluteErrorMeters": _percentile(absolute, .90),
            "within3MetersPercent": 100*sum(x<=3 for x in absolute)/len(absolute),
            "within5MetersPercent": 100*sum(x<=5 for x in absolute)/len(absolute),
            "within10MetersPercent": 100*sum(x<=10 for x in absolute)/len(absolute)}

def build_floor_height_report(document: dict[str, Any], *,
                              minimum_overall_pairs: int = MIN_OVERALL_PAIRS,
                              minimum_subtype_pairs: int = MIN_SUBTYPE_PAIRS) -> dict[str, Any]:
    if not isinstance(document, dict) or not isinstance(document.get("release"), str):
        raise ValueError("input must be an Overture AOI document with a pinned release")
    selected, selection = _selected_features(document)
    calibration, floor_only = [], []
    exclusions: Counter[str] = Counter()
    selected_osm, with_height, with_floors = 0, 0, 0
    for record in selected:
        fid = str(record["id"])
        parent_id = str(record.get("buildingId") or fid)
        if fid == GATEWAY_ARCH_PARENT_ID or parent_id == GATEWAY_ARCH_PARENT_ID:
            exclusions["gateway_arch_dedicated_landmark"] += 1
            continue
        if not _osm_only(record):
            exclusions["source_lineage_not_osm_only"] += 1
            continue
        selected_osm += 1
        raw_floors, raw_height = record.get("numFloors"), record.get("heightMeters")
        floors, height = _number(raw_floors), _number(raw_height)
        if raw_height is not None and height is None:
            exclusions["invalid_height_value"] += 1
            continue
        if height is not None and height > 0:
            with_height += 1
        if floors is not None and floors > 0:
            with_floors += 1
        if floors is None:
            exclusions["missing_or_invalid_floor_count"] += 1
            continue
        if floors < 1 or floors > 50:
            exclusions["floor_count_outside_1_to_50"] += 1
            continue
        common = {"featureId": fid, "featureType": record["featureType"],
                  "parentBuildingId": parent_id, "numFloors": floors,
                  "subtype": str(record.get("subtype") or "unspecified"),
                  "sourceRecordIds": sorted({str(s.get("record_id")) for s in (record.get("sources") or [])
                                             if isinstance(s, dict) and s.get("record_id")})}
        if height is None:
            floor_only.append(common)
            continue
        if height < 2 or height > 150:
            exclusions["height_outside_2_to_150_meters"] += 1
            continue
        ratio = height / floors
        if ratio < 2 or ratio > 8:
            exclusions["height_to_floor_ratio_outside_2_to_8"] += 1
            continue
        calibration.append({**common, "heightMeters": height, "metresPerFloor": ratio})
    by_subtype: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in calibration:
        by_subtype[sample["subtype"]].append(sample)
    overall = _model(calibration) if len(calibration) >= minimum_overall_pairs else None
    subtype_models = {key: _model(values) for key, values in sorted(by_subtype.items())
                      if len(values) >= minimum_subtype_pairs}
    overall_validation = _leave_one_out(calibration)
    subtype_validation = {key: _leave_one_out(values) for key, values in sorted(by_subtype.items())}
    def passes_quality(validation: dict[str, Any] | None) -> bool:
        return bool(validation is not None
            and validation["meanAbsoluteErrorMeters"] <= MAX_LOO_MAE_METERS
            and validation["p90AbsoluteErrorMeters"] <= MAX_LOO_P90_METERS
            and validation["within5MetersPercent"] >= MIN_WITHIN_5_METERS_PERCENT)
    overall_pass = passes_quality(overall_validation)
    subtype_pass = {key: passes_quality(value) for key, value in subtype_validation.items()}
    candidates, unmodelled, rejected_by_quality = [], 0, 0
    for item in floor_only:
        model = subtype_models.get(item["subtype"]) if overall is not None else None
        validation = subtype_validation.get(item["subtype"])
        level = "subtype"
        if model is None or not passes_quality(validation):
            model, validation, level = overall, overall_validation, "local_overall"
        if model is None:
            unmodelled += 1
            continue
        if not passes_quality(validation):
            rejected_by_quality += 1
            continue
        floors = item["numFloors"]
        candidates.append({**item, "estimatedHeightMeters": floors*model["medianMetersPerFloor"],
            "empiricalRangeMeters": [floors*model["p10MetersPerFloor"], floors*model["p90MetersPerFloor"]],
            "calibrationModel": level, "calibrationSampleCount": model["sampleCount"],
            "calibrationLeaveOneOut": validation,
            "confidence": "low", "reviewState": "unreviewed", "productionEligible": False})
    return {
        "schemaVersion": 1, "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "Overture Maps Foundation", "release": document["release"],
        "method": {
            "purpose": "Evaluate floor-count coverage as a possible low-confidence height-estimation fallback.",
            "sourceLineage": "Only features whose source dataset set is exactly OpenStreetMap are used; mixed OSM/Microsoft records are excluded because field-level provenance is ambiguous.",
            "parentPartPolicy": "Use building parts instead of parent footprints whenever any part references that parent.",
            "landmarkExclusions": [GATEWAY_ARCH_PARENT_ID],
            "heightSemantics": "Source-tagged Overture height values are calibration observations; ground/eave/ridge/top reference is not independently verified.",
            "filters": {"heightMeters": [2,150], "numFloors": [1,50], "metersPerFloor": [2,8]},
            "model": "Median metres-per-floor ratio; subtype model requires at least the minimum subtype sample count; otherwise use the local overall model.",
            "validation": "Leave-one-out internal consistency only. OSM/Overture source lineage is not independent validation.",
            "disposition": "Only candidates whose local leave-one-out model passes the conservative screening gate are emitted; all emitted candidates remain low-confidence, unreviewed, and not production-eligible. Failed models emit no candidates.",
        },
        "selection": selection,
        "coverage": {"selectedOsmOnlyFeatureCount": selected_osm, "selectedWithExplicitHeightCount": with_height,
            "selectedWithFloorCount": with_floors, "pairedCalibrationCount": len(calibration),
            "floorOnlyCandidatePoolCount": len(floor_only), "floorOnlyWithModelCount": len(candidates),
            "floorOnlyWithoutModelCount": unmodelled,
            "floorOnlyRejectedByQualityGateCount": rejected_by_quality},
        "calibration": {"minimumOverallPairs": minimum_overall_pairs, "minimumSubtypePairs": minimum_subtype_pairs,
            "overallModel": overall, "overallLeaveOneOut": overall_validation,
            "subtypeModels": subtype_models, "subtypeLeaveOneOut": subtype_validation,
            "qualityGate": {
                "thresholds": {"maxMeanAbsoluteErrorMeters": MAX_LOO_MAE_METERS,
                    "maxP90AbsoluteErrorMeters": MAX_LOO_P90_METERS,
                    "minimumWithin5MetersPercent": MIN_WITHIN_5_METERS_PERCENT},
                "overallModelPass": overall_pass,
                "subtypeModelPass": subtype_pass,
                "candidateGenerationEnabled": overall_pass or any(subtype_pass.values()),
                "floorOnlyRejectedByQualityGateCount": rejected_by_quality,
                "note": "A passing internal consistency screen still does not constitute independent validation or production acceptance."
            },
            "excludedReasonCounts": dict(sorted(exclusions.items())),
            "candidateEstimates": candidates},
    }

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    input_bytes = Path(args.input).read_bytes()
    report = build_floor_height_report(json.loads(input_bytes.decode("utf-8")))
    report["sourceInputSha256"] = hashlib.sha256(input_bytes).hexdigest()
    report["sourceFeatureDataSha256"] = _feature_data_sha256(json.loads(input_bytes.decode("utf-8")))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
