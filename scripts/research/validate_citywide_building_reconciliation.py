#!/usr/bin/env python3
"""Validate exact-ID building enrichment, spatial candidates, and supplemental geometry."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from shapely.geometry import shape

from scripts.research.reconcile_citywide_buildings import (
    DEFAULT_HIGH_OVERLAP_IOU,
    DEFAULT_SPATIAL_MATCH_IOU,
    IDENTICAL_GEOMETRY_IOU,
)


class BuildingReconciliationValidationError(ValueError):
    """Raised when the reconciliation artifact violates its contract."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_jsonl(path: Path, asset: dict[str, Any]):
    if _sha256_file(path) != asset.get("compressed_sha256"):
        raise BuildingReconciliationValidationError(f"{path.name} compressed checksum mismatch")
    digest = hashlib.sha256()
    count = 0
    with gzip.open(path, "rb") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.endswith(b"\n"):
                raise BuildingReconciliationValidationError(f"{path.name}:{line_number} is not newline terminated")
            digest.update(line)
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise BuildingReconciliationValidationError(f"{path.name}:{line_number} is invalid JSON") from error
            count += 1
            yield record
    if count != asset.get("feature_count"):
        raise BuildingReconciliationValidationError(f"{path.name} record count mismatch")
    if digest.hexdigest() != asset.get("uncompressed_sha256"):
        raise BuildingReconciliationValidationError(f"{path.name} uncompressed checksum mismatch")


def _load_ids(path: Path) -> set[str]:
    result = set()
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            result.add(json.loads(line)["id"])
    return result


def validate_reconciliation(
    input_dir: Path,
    overture_dir: Path,
    osm_dir: Path,
) -> dict[str, Any]:
    manifest_path = input_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    overture_manifest = json.loads((overture_dir / "manifest.json").read_text(encoding="utf-8"))
    osm_manifest = json.loads((osm_dir / "manifest.json").read_text(encoding="utf-8"))

    if manifest["source_snapshots"]["overture"]["source_manifest_sha256"] != hashlib.sha256((overture_dir / "manifest.json").read_bytes()).hexdigest():
        raise BuildingReconciliationValidationError("Overture source manifest hash mismatch")
    if manifest["source_snapshots"]["osm"]["source_manifest_sha256"] != hashlib.sha256((osm_dir / "manifest.json").read_bytes()).hexdigest():
        raise BuildingReconciliationValidationError("OSM source manifest hash mismatch")
    if overture_manifest["boundary"]["geoid"] != osm_manifest["boundary"]["geoid"]:
        raise BuildingReconciliationValidationError("source boundary GEOIDs differ")
    if manifest["boundary_geoid"] != overture_manifest["boundary"]["geoid"]:
        raise BuildingReconciliationValidationError("reconciliation boundary GEOID differs")
    if manifest.get("analysis_crs") != "EPSG:6344":
        raise BuildingReconciliationValidationError("reconciliation analysis CRS must be EPSG:6344")
    for source_name, source_manifest in (("Overture", overture_manifest), ("OSM", osm_manifest)):
        boundary = source_manifest.get("boundary", {})
        if boundary.get("clip_crs") != "EPSG:6344" or boundary.get("analysis_crs") != "EPSG:6344":
            raise BuildingReconciliationValidationError(f"{source_name} boundary classification is not in EPSG:6344")
        if boundary.get("boundary_transform_accuracy_m") is None or boundary["boundary_transform_accuracy_m"] > 0.2:
            raise BuildingReconciliationValidationError(f"{source_name} Census boundary operation exceeds 0.2 m")
        if boundary.get("source_transform_accuracy_m") is None or boundary["source_transform_accuracy_m"] > 2.0:
            raise BuildingReconciliationValidationError(f"{source_name} WGS84 source operation exceeds 2 m")
        if boundary.get("query_bbox_transform_accuracy_m") is None or boundary["query_bbox_transform_accuracy_m"] > 2.0:
            raise BuildingReconciliationValidationError(f"{source_name} query-bbox operation exceeds 2 m")
    if manifest["context_margin_m"] != overture_manifest["boundary"]["context_margin_m"] or manifest["context_margin_m"] != osm_manifest["boundary"]["context_margin_m"]:
        raise BuildingReconciliationValidationError("source context margins differ")
    if manifest["source_snapshots"]["overture"]["release"] != overture_manifest["release"]:
        raise BuildingReconciliationValidationError("Overture release metadata differs")
    if manifest["source_snapshots"]["osm"]["pbf_sha256"] != osm_manifest["source"]["sha256"]:
        raise BuildingReconciliationValidationError("OSM PBF checksum metadata differs")

    uncertainty = manifest["coordinate_operation_accuracy_m"]
    if not isinstance(uncertainty, (int, float)) or not math.isfinite(float(uncertainty)) or not 0 <= uncertainty <= 2.0:
        raise BuildingReconciliationValidationError("WGS84-to-EPSG:6344 coordinate-operation accuracy exceeds 2 m")

    overture_building_ids = _load_ids(overture_dir / "buildings.geojsonl.gz")
    overture_part_ids = _load_ids(overture_dir / "building-parts.geojsonl.gz")
    osm_building_ids = set()
    osm_part_ids = set()
    osm_all_source_ids = set()
    with gzip.open(osm_dir / "features.geojsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            properties = json.loads(line)["properties"]
            osm_all_source_ids.add(properties["source_feature_id"])
            layers = set(properties.get("layers", []))
            if "building_parts" in layers:
                osm_part_ids.add(properties["source_feature_id"])
            if "buildings" in layers:
                osm_building_ids.add(properties["source_feature_id"])

    assets = manifest["assets"]
    exact_building_ids = set()
    exact_building_count = 0
    exact_iou_buckets = Counter()
    for record in _read_jsonl(input_dir / assets["building_enrichment"]["path"], assets["building_enrichment"]):
        exact_building_count += 1
        if record.get("match_method") != "exact_osm_object_id":
            raise BuildingReconciliationValidationError("building enrichment is not an exact-ID join")
        if record.get("overture_feature_id") not in overture_building_ids:
            raise BuildingReconciliationValidationError("building enrichment references unknown Overture feature")
        if record.get("osm_source_feature_id") not in osm_building_ids:
            raise BuildingReconciliationValidationError("building enrichment references unknown OSM source feature")
        iou = record.get("geometry_iou")
        if not isinstance(iou, (int, float)) or not 0 <= iou <= 1:
            raise BuildingReconciliationValidationError("exact-match geometry IoU is invalid")
        if record.get("geometry_identical") is not (iou >= IDENTICAL_GEOMETRY_IOU):
            raise BuildingReconciliationValidationError("exact-match geometry-identical flag is inconsistent")
        bucket = (
            "identical" if iou >= IDENTICAL_GEOMETRY_IOU
            else "0.99_to_0.999999" if iou >= 0.99
            else "0.90_to_0.99" if iou >= 0.90
            else "0.80_to_0.90" if iou >= 0.80
            else "0.50_to_0.80" if iou >= 0.50
            else "below_0.50"
        )
        exact_iou_buckets[bucket] += 1
        if not isinstance(record.get("osm_tags"), dict):
            raise BuildingReconciliationValidationError("exact-match OSM tags are missing")
        exact_building_ids.add(record["osm_source_feature_id"])

    spatial_count = 0
    spatial_classes = set()
    for record in _read_jsonl(input_dir / assets["building_spatial_candidates"]["path"], assets["building_spatial_candidates"]):
        spatial_count += 1
        if record.get("match_method") != "spatial_overlap_candidate_only" or record.get("automatic_merge") is not False:
            raise BuildingReconciliationValidationError("spatial overlap candidate is marked as an automatic merge")
        if record.get("overture_feature_id") not in overture_building_ids:
            raise BuildingReconciliationValidationError("spatial candidate references unknown Overture feature")
        if record.get("osm_source_feature_id") not in osm_building_ids:
            raise BuildingReconciliationValidationError("spatial candidate references unknown OSM feature")
        if record.get("osm_source_feature_id") in exact_building_ids:
            raise BuildingReconciliationValidationError("spatial candidate also appears in exact-ID enrichment")
        iou = record.get("geometry_iou")
        if not isinstance(iou, (int, float)) or iou < manifest["spatial_match_threshold_iou"] or iou > 1:
            raise BuildingReconciliationValidationError("spatial candidate IoU is outside its threshold")
        expected = (
            "high_overlap_candidate" if iou >= manifest["high_overlap_threshold_iou"]
            else "partial_overlap_candidate"
        )
        if record.get("candidate_class") != expected:
            raise BuildingReconciliationValidationError("spatial candidate class does not match IoU")
        spatial_classes.add(expected)

    supplemental_count = 0
    for feature in _read_jsonl(input_dir / assets["supplemental_buildings"]["path"], assets["supplemental_buildings"]):
        supplemental_count += 1
        properties = feature.get("properties") or {}
        reconciliation = properties.get("reconciliation") or {}
        if reconciliation.get("candidate_class") != "supplemental_candidate" or reconciliation.get("automatic_merge") is not False:
            raise BuildingReconciliationValidationError("supplemental building is not safely flagged")
        source_id = properties.get("source_feature_id")
        if not isinstance(source_id, str) or source_id in exact_building_ids:
            raise BuildingReconciliationValidationError("supplemental building has an invalid or already-matched source ID")
        geometry = shape(feature["geometry"])
        if geometry.is_empty or not geometry.is_valid:
            raise BuildingReconciliationValidationError("supplemental building geometry is invalid")
        iou = reconciliation.get("best_geometry_iou")
        if not isinstance(iou, (int, float)) or iou >= manifest["spatial_match_threshold_iou"]:
            raise BuildingReconciliationValidationError("supplemental building exceeds the spatial-match threshold")

    stale_count = 0
    for record in _read_jsonl(input_dir / assets["stale_building_sources"]["path"], assets["stale_building_sources"]):
        stale_count += 1
        if record.get("overture_feature_id") not in overture_building_ids:
            raise BuildingReconciliationValidationError("stale source references unknown Overture building")
        source_id = record.get("overture_source_feature_id")
        expected_status = (
            "present_in_current_osm_extract_without_matching_building_layer"
            if source_id in osm_all_source_ids
            else "not_present_in_current_osm_extract"
        )
        if record.get("status") != expected_status:
            raise BuildingReconciliationValidationError("stale source presence status disagrees with the full OSM extract")
        if record.get("delete_or_replace_geometry") is not False:
            raise BuildingReconciliationValidationError("stale source policy must preserve Overture geometry")

    exact_part_ids = set()
    exact_part_count = 0
    for record in _read_jsonl(input_dir / assets["building_part_enrichment"]["path"], assets["building_part_enrichment"]):
        exact_part_count += 1
        if record.get("overture_feature_id") not in overture_part_ids:
            raise BuildingReconciliationValidationError("part enrichment references unknown Overture part")
        if record.get("osm_source_feature_id") not in osm_part_ids:
            raise BuildingReconciliationValidationError("part enrichment references unknown OSM feature")
        exact_part_ids.add(record["osm_source_feature_id"])

    part_spatial_count = 0
    for record in _read_jsonl(input_dir / assets["building_part_spatial_candidates"]["path"], assets["building_part_spatial_candidates"]):
        part_spatial_count += 1
        if record.get("automatic_merge") is not False:
            raise BuildingReconciliationValidationError("part spatial candidate must not auto-merge")
        if record.get("osm_source_feature_id") in exact_part_ids:
            raise BuildingReconciliationValidationError("part spatial candidate also appears in exact-ID enrichment")
        iou = record.get("geometry_iou")
        if not isinstance(iou, (int, float)) or iou < manifest["spatial_match_threshold_iou"] or iou > 1:
            raise BuildingReconciliationValidationError("part spatial candidate IoU is outside its threshold")
        expected = (
            "high_overlap_candidate" if iou >= manifest["high_overlap_threshold_iou"]
            else "partial_overlap_candidate"
        )
        if record.get("candidate_class") != expected:
            raise BuildingReconciliationValidationError("part spatial candidate class does not match IoU")
        if record.get("overture_feature_id") not in overture_part_ids:
            raise BuildingReconciliationValidationError("part spatial candidate references unknown Overture part")
        if record.get("osm_source_feature_id") not in osm_part_ids:
            raise BuildingReconciliationValidationError("part spatial candidate references unknown OSM feature")

    supplemental_part_count = 0
    for feature in _read_jsonl(input_dir / assets["supplemental_building_parts"]["path"], assets["supplemental_building_parts"]):
        supplemental_part_count += 1
        properties = feature.get("properties") or {}
        reconciliation = properties.get("reconciliation") or {}
        if reconciliation.get("candidate_class") != "supplemental_candidate" or reconciliation.get("automatic_merge") is not False:
            raise BuildingReconciliationValidationError("supplemental building part is not safely flagged")
        source_id = properties.get("source_feature_id")
        if not isinstance(source_id, str) or source_id in exact_part_ids:
            raise BuildingReconciliationValidationError("supplemental building part has an invalid or already-matched source ID")
        geometry = shape(feature["geometry"])
        if geometry.is_empty or not geometry.is_valid:
            raise BuildingReconciliationValidationError("supplemental building part geometry is invalid")
        iou = reconciliation.get("best_geometry_iou")
        if not isinstance(iou, (int, float)) or iou >= manifest["spatial_match_threshold_iou"]:
            raise BuildingReconciliationValidationError("supplemental building part exceeds spatial-match threshold")

    stale_part_count = 0
    for record in _read_jsonl(input_dir / assets["stale_building_part_sources"]["path"], assets["stale_building_part_sources"]):
        stale_part_count += 1
        if record.get("overture_feature_id") not in overture_part_ids:
            raise BuildingReconciliationValidationError("stale source references unknown Overture part")
        source_id = record.get("overture_source_feature_id")
        expected_status = (
            "present_in_current_osm_extract_without_matching_building_layer"
            if source_id in osm_all_source_ids
            else "not_present_in_current_osm_extract"
        )
        if record.get("status") != expected_status:
            raise BuildingReconciliationValidationError("stale part source presence status disagrees with the full OSM extract")
        if record.get("delete_or_replace_geometry") is not False:
            raise BuildingReconciliationValidationError("stale part source policy must preserve Overture geometry")

    counts = manifest["counts"]
    observed = {
        "exact_building_id_matches": len(exact_building_ids),
        "stale_overture_building_source_ids": stale_count,
        "stale_building_sources_present_in_current_osm_extract": sum(
            1 for record in _read_jsonl(input_dir / assets["stale_building_sources"]["path"], assets["stale_building_sources"])
            if record.get("status") == "present_in_current_osm_extract_without_matching_building_layer"
        ),
        "stale_building_sources_absent_from_current_osm_extract": sum(
            1 for record in _read_jsonl(input_dir / assets["stale_building_sources"]["path"], assets["stale_building_sources"])
            if record.get("status") == "not_present_in_current_osm_extract"
        ),
        "building_spatial_overlap_candidates": spatial_count,
        "building_supplemental_candidates": supplemental_count,
        "exact_building_part_id_matches": len(exact_part_ids),
        "stale_overture_part_source_ids": stale_part_count,
        "stale_building_part_sources_present_in_current_osm_extract": sum(
            1 for record in _read_jsonl(input_dir / assets["stale_building_part_sources"]["path"], assets["stale_building_part_sources"])
            if record.get("status") == "present_in_current_osm_extract_without_matching_building_layer"
        ),
        "stale_building_part_sources_absent_from_current_osm_extract": sum(
            1 for record in _read_jsonl(input_dir / assets["stale_building_part_sources"]["path"], assets["stale_building_part_sources"])
            if record.get("status") == "not_present_in_current_osm_extract"
        ),
        "part_spatial_overlap_candidates": part_spatial_count,
        "part_supplemental_candidates": supplemental_part_count,
    }
    for key, value in observed.items():
        if counts.get(key) != value:
            raise BuildingReconciliationValidationError(f"{key} differs from manifest")
    if counts.get("exact_building_enrichment_records") != exact_building_count:
        raise BuildingReconciliationValidationError("exact building enrichment record count differs from manifest")
    if counts.get("exact_building_part_enrichment_records") != exact_part_count:
        raise BuildingReconciliationValidationError("exact building-part enrichment record count differs from manifest")
    if manifest["building_geometry_match_quality"].get("exact_id_match_iou_buckets") != dict(sorted(exact_iou_buckets.items())):
        raise BuildingReconciliationValidationError("exact-ID geometry IoU buckets differ from manifest")
    report = {
        "validation_schema_version": "1.0.0",
        "status": "passed",
        "boundary_geoid": manifest["boundary_geoid"],
        "analysis_crs": manifest["analysis_crs"],
        "coordinate_operation_accuracy_m": uncertainty,
        "source_overture_release": manifest["source_snapshots"]["overture"]["release"],
        "source_osm_pbf_sha256": manifest["source_snapshots"]["osm"]["pbf_sha256"],
        "observed_counts": observed,
        "exact_building_enrichment_records": exact_building_count,
        "exact_building_part_enrichment_records": exact_part_count,
        "spatial_candidate_classes": sorted(spatial_classes),
        "asset_count": len(assets),
        "automatic_spatial_merges": 0,
        "exact_building_iou_buckets": dict(sorted(exact_iou_buckets.items())),
    }
    (input_dir / "validation-report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--overture-dir", type=Path, required=True)
    parser.add_argument("--osm-dir", type=Path, required=True)
    args = parser.parse_args()
    validate_reconciliation(args.input_dir, args.overture_dir, args.osm_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
