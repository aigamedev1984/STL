#!/usr/bin/env python3
"""Add deterministic, explicitly approximate residential height/roof attributes.

The input polygons remain unchanged. This research layer estimates only missing
render attributes from broad residential typology priors; it does not claim
measured height or roof shape. Stable source IDs make estimates reproducible.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Any


def _stable_unit_interval(feature_id: str, salt: str) -> float:
    digest = hashlib.sha256((feature_id + "|" + salt).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(2**64 - 1)


def estimate_attributes(feature: dict[str, Any]) -> dict[str, Any]:
    props = feature.get("properties") or {}
    feature_id = str(feature.get("id") or props.get("UUID") or "")
    if not feature_id:
        raise ValueError("Residential estimate feature requires a stable source ID.")
    source = str(props.get("SOURCE") or "")
    validation_method = str(props.get("VAL_METHOD") or "")
    source_tier = str(props.get("source_tier") or "")
    if props.get("OCC_CLS") != "Residential":
        raise ValueError("Only residential source candidates are eligible.")
    if source == "ORNL" and validation_method == "Manual":
        source_tier = source_tier or "ornl_manual_2024"
        confidence_scale = 1.0
    elif source == "NGA" and validation_method == "Unverified" and source_tier == "legacy_nga_unverified_2012":
        confidence_scale = 0.55
    else:
        raise ValueError("Candidate source/validation tier is not approved for residential approximation.")
    area = props.get("SQMETERS")
    if isinstance(area, bool) or not isinstance(area, (int, float)) or not math.isfinite(float(area)) or area <= 0:
        raise ValueError("Residential candidate must have a positive finite footprint area.")

    occupancy = str(props.get("PRIM_OCC") or "Unknown").casefold()
    area = float(area)
    jitter = _stable_unit_interval(feature_id, "height") - 0.5
    roof_jitter = _stable_unit_interval(feature_id, "roof") - 0.5

    if "multi" in occupancy or "apartment" in occupancy:
        base_height, spread = 8.2, 1.4
        storeys = 2 if area < 180 else 3
        roof_type = "flat_or_low_slope"
        confidence = 0.52 * confidence_scale
        method = "multifamily_typology_prior" if source == "ORNL" else "legacy_nga_unverified_multifamily_prior"
    elif "single family" in occupancy or "single-family" in occupancy:
        if area < 85:
            base_height, spread, storeys = 5.0, 1.0, 1
        elif area < 150:
            base_height, spread, storeys = 5.8, 1.2, 2
        else:
            base_height, spread, storeys = 6.3, 1.4, 2
        roof_type = "gable_or_hip"
        confidence = 0.48 * confidence_scale
        method = "single_family_typology_prior" if source == "ORNL" else "legacy_nga_unverified_single_family_prior"
    else:
        base_height, spread, storeys = 5.6, 1.6, 1
        roof_type = "simple_residential_unknown"
        confidence = 0.35 * confidence_scale
        method = "generic_residential_typology_prior" if source == "ORNL" else "legacy_nga_unverified_generic_prior"

    height = round(max(3.4, min(12.0, base_height + jitter * spread * 2)), 2)
    roof_pitch_degrees = round(18.0 + (roof_jitter + 0.5) * 16.0, 1) if roof_type == "gable_or_hip" else None
    return {
        "estimated_height_m": height,
        "estimated_storeys": storeys,
        "estimated_roof_type": roof_type,
        "estimated_roof_pitch_degrees": roof_pitch_degrees,
        "estimate_method": method,
        "estimate_confidence": confidence,
        "estimate_status": "research_only_not_measured",
        "estimate_model_version": "residential-typology-priors-1.1.0",
        "source_tier": source_tier,
        "source_validation_method": validation_method,
        "estimate_seed": hashlib.sha256(feature_id.encode("utf-8")).hexdigest()[:16],
    }


def run(input_path: Path | list[Path], output_path: Path, manifest_path: Path) -> dict[str, Any]:
    input_paths = [input_path] if isinstance(input_path, Path) else list(input_path)
    if not input_paths:
        raise ValueError("At least one residential candidate input is required.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    method_counts: dict[str, int] = {}
    source_tier_counts: dict[str, int] = {}
    with gzip.open(output_path, "wt", encoding="utf-8", compresslevel=9) as target:
        for input_file in input_paths:
            with gzip.open(input_file, "rt", encoding="utf-8") as source:
                for line_number, line in enumerate(source, 1):
                    feature = json.loads(line)
                    if not isinstance(feature, dict):
                        raise ValueError("Input line {} in {} is not a feature object.".format(line_number, input_file.name))
                    feature["properties"] = dict(feature.get("properties") or {})
                    estimate = estimate_attributes(feature)
                    feature["properties"].update(estimate)
                    target.write(json.dumps(feature, sort_keys=True, separators=(",", ":")) + "\n")
                    count += 1
                    method_counts[estimate["estimate_method"]] = method_counts.get(estimate["estimate_method"], 0) + 1
                    tier = estimate["source_tier"]
                    source_tier_counts[tier] = source_tier_counts.get(tier, 0) + 1
    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    manifest = {
        "package_type": "STLResidentialEstimatedAttributes",
        "schema_version": "1.0.0",
        "status": "research_only_not_measured_or_runtime_approved",
        "license": "ODbL-1.0 (conservative share-alike for the conflated source-derived candidate database)",
        "source_attribution": "National Geospatial-Intelligence Agency; Oak Ridge National Laboratory; FEMA Geospatial Response Office",
        "inputs": [path.name for path in input_paths],
        "output": output_path.name,
        "output_sha256": digest,
        "feature_count": count,
        "method_counts": dict(sorted(method_counts.items())),
        "source_tier_counts": dict(sorted(source_tier_counts.items())),
        "policy": {
            "geometry": "unchanged source residential candidate polygons",
            "height": "deterministic typology prior; not measured",
            "roof": "broad residential style prior; not imagery-derived",
            "automatic_runtime_approval": False,
            "source_attribution": "National Geospatial-Intelligence Agency; Oak Ridge National Laboratory; FEMA Geospatial Response Office",
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.input, args.output, args.manifest), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
