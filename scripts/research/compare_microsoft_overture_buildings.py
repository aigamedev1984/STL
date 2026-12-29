#!/usr/bin/env python3
"""Compare the current Microsoft global footprints with Overture's ML subset.

Spatial overlap is used only to measure source-version differences. It never
creates identity joins or automatically replaces one source with another.
Both datasets are EPSG:4326; a shared local projection is used for area ratios.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely import transform as shapely_transform
from shapely.geometry import shape
from shapely.strtree import STRtree

COMPARISON_CRS = "EPSG:26915"
HIGH_OVERLAP_IOU = 0.8
NEAR_IDENTICAL_IOU = 0.99


class MicrosoftComparisonError(ValueError):
    """Raised when the Microsoft/Overture comparison inputs are invalid."""


def read_jsonl_gzip(path: Path) -> list[dict[str, Any]]:
    records = []
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise MicrosoftComparisonError(f"{path.name}:{line_number} is invalid JSON") from error
            if not isinstance(record, dict):
                raise MicrosoftComparisonError(f"{path.name}:{line_number} is not an object")
            records.append(record)
    return records


def _is_microsoft_overture_record(feature: dict[str, Any]) -> bool:
    properties = feature.get("properties") or {}
    return any(
        isinstance(source, dict) and source.get("dataset") == "Microsoft ML Buildings"
        for source in properties.get("sources") or []
    )


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _height_summary(features: list[dict[str, Any]]) -> dict[str, Any]:
    values = []
    missing = 0
    for feature in features:
        value = (feature.get("properties") or {}).get("height_m")
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) and value > 0:
            values.append(float(value))
        else:
            missing += 1
    return {
        "feature_count": len(features),
        "height_count": len(values),
        "height_missing_count": missing,
        "height_coverage_percent": round(100 * len(values) / len(features), 3) if features else 0.0,
        "minimum_m": min(values) if values else None,
        "median_m": statistics.median(values) if values else None,
        "p90_m": _percentile(values, 0.90),
        "p95_m": _percentile(values, 0.95),
        "maximum_m": max(values) if values else None,
    }


def _overlap_bucket(iou: float) -> str:
    if iou >= NEAR_IDENTICAL_IOU:
        return "0.99_to_1.0"
    if iou >= 0.90:
        return "0.90_to_0.99"
    if iou >= HIGH_OVERLAP_IOU:
        return "0.80_to_0.90"
    if iou >= 0.50:
        return "0.50_to_0.80"
    if iou > 0:
        return "0_to_0.50"
    return "no_intersection"


def _project_features(features: list[dict[str, Any]], transformer: Transformer) -> list[Any]:
    geometries = []
    for index, feature in enumerate(features):
        geometry_data = feature.get("geometry")
        if not isinstance(geometry_data, dict):
            raise MicrosoftComparisonError(f"feature {index} has no GeoJSON geometry")
        geometry = shape(geometry_data)
        if geometry.is_empty or not geometry.is_valid:
            raise MicrosoftComparisonError(f"feature {index} has invalid geometry")
        geometries.append(
            shapely_transform(geometry, transformer.transform, interleaved=False)
        )
    return geometries


def _best_spatial_matches(
    left_features: list[dict[str, Any]],
    left_geometries: list[Any],
    right_features: list[dict[str, Any]],
    right_geometries: list[Any],
) -> dict[str, Any]:
    tree = STRtree(right_geometries)
    buckets = Counter()
    best_matches = []
    candidate_pairs = 0
    matched_right_ids = set()
    ambiguous_left = 0

    for index, geometry in enumerate(left_geometries):
        candidates = tree.query(geometry)
        candidate_pairs += len(candidates)
        best_iou = 0.0
        best_right = None
        best_count = 0
        left_area = geometry.area
        if left_area <= 0:
            buckets["no_intersection"] += 1
            best_matches.append(None)
            continue
        for candidate in candidates:
            candidate_index = int(candidate)
            other = right_geometries[candidate_index]
            intersection_area = geometry.intersection(other).area
            if intersection_area <= 0:
                continue
            union_area = left_area + other.area - intersection_area
            iou = intersection_area / union_area if union_area > 0 else 0.0
            if iou > best_iou + 1e-12:
                best_iou = iou
                best_right = candidate_index
                best_count = 1
            elif abs(iou - best_iou) <= 1e-12 and iou > 0:
                best_count += 1
        bucket = _overlap_bucket(best_iou)
        buckets[bucket] += 1
        if best_count > 1:
            ambiguous_left += 1
        if best_right is not None:
            right_id = str((right_features[best_right].get("properties") or {}).get("source_feature_id")
                           or right_features[best_right].get("id"))
            matched_right_ids.add(right_id)
            best_matches.append({
                "right_index": best_right,
                "iou": best_iou,
                "right_source_id": right_id,
                "ambiguous_best_match": best_count > 1,
            })
        else:
            best_matches.append(None)

    return {
        "left_count": len(left_features),
        "right_count": len(right_features),
        "candidate_intersection_pairs": candidate_pairs,
        "best_match_overlap_counts": {
            key: buckets.get(key, 0)
            for key in (
                "0.99_to_1.0",
                "0.90_to_0.99",
                "0.80_to_0.90",
                "0.50_to_0.80",
                "0_to_0.50",
                "no_intersection",
            )
        },
        "left_features_with_iou_at_least_0_8": sum(
            count for key, count in buckets.items()
            if key in ("0.99_to_1.0", "0.90_to_0.99", "0.80_to_0.90")
        ),
        "left_features_with_iou_at_least_0_99": buckets.get("0.99_to_1.0", 0),
        "unique_right_features_selected_as_best_match": len(matched_right_ids),
        "left_features_with_ambiguous_equal_best_matches": ambiguous_left,
        "best_matches": best_matches,
    }


def _height_comparison(
    left_features: list[dict[str, Any]],
    right_features: list[dict[str, Any]],
    matches: list[dict[str, Any] | None],
) -> dict[str, Any]:
    differences = []
    exact_count = 0
    compared = 0
    for left, match in zip(left_features, matches):
        if match is None or match["iou"] < HIGH_OVERLAP_IOU:
            continue
        left_height = (left.get("properties") or {}).get("height_m")
        right_height = (right_features[match["right_index"]].get("properties") or {}).get("height_m")
        if not isinstance(left_height, (int, float)) or not isinstance(right_height, (int, float)):
            continue
        if not math.isfinite(float(left_height)) or not math.isfinite(float(right_height)):
            continue
        delta = float(left_height) - float(right_height)
        compared += 1
        if abs(delta) <= 1e-6:
            exact_count += 1
        differences.append(abs(delta))
    return {
        "matched_height_pairs_iou_at_least_0_8": compared,
        "height_values_equal_within_1e_6_m": exact_count,
        "height_values_equal_percent": round(100 * exact_count / compared, 5) if compared else None,
        "median_absolute_difference_m": statistics.median(differences) if differences else None,
        "mean_absolute_difference_m": statistics.fmean(differences) if differences else None,
        "p90_absolute_difference_m": _percentile(differences, 0.90),
        "maximum_absolute_difference_m": max(differences) if differences else None,
    }


def compare_snapshots(microsoft_dir: Path, overture_dir: Path) -> dict[str, Any]:
    microsoft_manifest = json.loads((microsoft_dir / "manifest.json").read_text(encoding="utf-8"))
    overture_manifest = json.loads((overture_dir / "manifest.json").read_text(encoding="utf-8"))
    if microsoft_manifest.get("coordinate_reference_system") != "EPSG:4326":
        raise MicrosoftComparisonError("Microsoft snapshot is not EPSG:4326")
    if overture_manifest.get("coordinate_reference_system") != "OGC:CRS84 (longitude, latitude)":
        raise MicrosoftComparisonError("Overture snapshot is not OGC:CRS84")
    if microsoft_manifest.get("aoi", {}).get("census_geoid") != overture_manifest.get("boundary", {}).get("geoid"):
        raise MicrosoftComparisonError("Microsoft and Overture snapshots use different Census boundaries")

    microsoft = read_jsonl_gzip(microsoft_dir / microsoft_manifest["assets"]["buildings"]["path"])
    overture_all = read_jsonl_gzip(overture_dir / overture_manifest["assets"]["buildings"]["path"])
    overture_microsoft = [feature for feature in overture_all if _is_microsoft_overture_record(feature)]
    if not microsoft or not overture_microsoft:
        raise MicrosoftComparisonError("one of the Microsoft/Overture source snapshots is empty")

    transformer = Transformer.from_crs(
        "EPSG:4326", COMPARISON_CRS, always_xy=True,
        allow_ballpark=True, only_best=False,
    )
    microsoft_geometries = _project_features(microsoft, transformer)
    overture_geometries = _project_features(overture_microsoft, transformer)

    direct_to_overture = _best_spatial_matches(
        microsoft, microsoft_geometries, overture_microsoft, overture_geometries
    )
    overture_to_direct = _best_spatial_matches(
        overture_microsoft, overture_geometries, microsoft, microsoft_geometries
    )
    height_comparison = _height_comparison(
        microsoft, overture_microsoft, direct_to_overture["best_matches"]
    )

    direct_to_overture.pop("best_matches")
    overture_to_direct.pop("best_matches")
    return {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "comparison_crs": COMPARISON_CRS,
        "comparison_transform_accuracy_m": transformer.accuracy,
        "source_versions": {
            "microsoft_index_release": microsoft_manifest.get("dataset_index_release"),
            "microsoft_index_sha256": microsoft_manifest.get("dataset_index_sha256"),
            "overture_release": overture_manifest.get("release"),
            "overture_schema_version": overture_manifest.get("collections", {}).get("building", {}).get("schema_version"),
        },
        "license_separation": {
            "microsoft": microsoft_manifest.get("license"),
            "overture": overture_manifest.get("license"),
            "note": "Source assets remain separate with their own licenses and attribution; this comparison does not create a combined derivative database.",
        },
        "inventory": {
            "microsoft": _height_summary(microsoft),
            "overture_microsoft_subset": _height_summary(overture_microsoft),
            "overture_all_parent_buildings": len(overture_all),
        },
        "spatial_comparison": {
            "microsoft_to_overture_microsoft": direct_to_overture,
            "overture_microsoft_to_microsoft": overture_to_direct,
            "interpretation": [
                "Spatial IoU is a source-version comparison signal, not an identity key or proof of absolute positional accuracy.",
                "Features with low or no overlap may be new, removed, split, merged, or geometrically revised; do not automatically delete or merge them.",
                "The two datasets substantially share geometry and height values, so they are not independent validation sources.",
            ],
        },
        "height_comparison": height_comparison,
        "limitations": [
            "Both sources are derived from Microsoft ML building footprints; this is a version/distribution comparison, not independent ground truth.",
            "The comparison CRS operation is used identically for both sources; it does not validate absolute source positioning.",
            "Microsoft height values are imagery-derived estimates, not surveyed heights.",
            "No residential/commercial use class is provided by Microsoft; use OSM semantics only when explicitly mapped and spatially unambiguous.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--microsoft-dir", type=Path, required=True)
    parser.add_argument("--overture-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("artifacts/microsoft-overture-comparison.json"))
    args = parser.parse_args()
    report = compare_snapshots(args.microsoft_dir, args.overture_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
