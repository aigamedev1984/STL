#!/usr/bin/env python3
"""Reconcile Overture buildings with current OSM identities without destructive merges.

Exact OSM object IDs are the only automatic identity join. Spatial overlaps are
recorded as candidates; low/no-overlap OSM features are emitted as supplemental
geometry candidates. Source snapshots remain immutable.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import Transformer
from scripts.world.coordinate_transform import configure_proj_data_directory
from shapely import transform as shapely_transform
from shapely.geometry import shape
from shapely.strtree import STRtree

ID_PATTERN = re.compile(r"^([nwr])(\d+)(?:@(\d+))?$")
OBJECT_TYPES = {"n": "node", "w": "way", "r": "relation"}
DEFAULT_SPATIAL_MATCH_IOU = 0.5
DEFAULT_HIGH_OVERLAP_IOU = 0.8
IDENTICAL_GEOMETRY_IOU = 0.999999


class ReconciliationError(ValueError):
    """Raised when source snapshots cannot be safely reconciled."""


def parse_osm_record_id(value: Any) -> tuple[str, str, int | None] | None:
    if not isinstance(value, str):
        return None
    match = ID_PATTERN.fullmatch(value)
    if not match:
        return None
    kind, object_id, version = match.groups()
    return OBJECT_TYPES[kind], object_id, int(version) if version is not None else None


def classify_spatial_iou(iou: float, threshold: float = DEFAULT_SPATIAL_MATCH_IOU,
                         high_threshold: float = DEFAULT_HIGH_OVERLAP_IOU) -> str:
    if not math.isfinite(iou) or iou < 0 or iou > 1:
        raise ValueError("IoU must be a finite value between 0 and 1")
    if iou >= high_threshold:
        return "high_overlap_candidate"
    if iou >= threshold:
        return "partial_overlap_candidate"
    return "supplemental_candidate"


def _project_geometry(geometry_data: dict[str, Any], transformer: Transformer):
    geometry = shape(geometry_data)
    if geometry.is_empty or not geometry.is_valid:
        raise ReconciliationError("source geometry is empty or invalid")
    projected = shapely_transform(
        geometry,
        lambda x, y: transformer.transform(x, y, errcheck=True),
        interleaved=False,
    )
    if projected.is_empty or not projected.is_valid:
        raise ReconciliationError("projected geometry is empty or invalid")
    if not all(math.isfinite(float(value)) for value in projected.bounds):
        raise ReconciliationError("projected geometry has non-finite bounds")
    return projected


def _geometry_overlap(first: Any, second: Any) -> dict[str, float]:
    intersection = first.intersection(second).area
    union = first.union(second).area
    iou = min(1.0, max(0.0, intersection / union if union > 0 else 1.0))
    smaller = min(first.area, second.area)
    larger = max(first.area, second.area)
    area_ratio = min(1.0, max(0.0, smaller / larger if larger > 0 else 1.0))
    centroid_distance = first.centroid.distance(second.centroid)
    return {
        "iou": float(iou),
        "area_ratio": float(area_ratio),
        "centroid_distance_m": float(centroid_distance),
    }


def _root_osm_sources(feature: dict[str, Any]) -> list[dict[str, Any]]:
    sources = []
    for source in feature.get("properties", {}).get("sources", []):
        if source.get("dataset") != "OpenStreetMap" or source.get("property") not in ("", None):
            continue
        parsed = parse_osm_record_id(source.get("record_id"))
        if parsed is None:
            continue
        object_type, object_id, version = parsed
        sources.append({
            "source_feature_id": f"osm:{object_type}:{object_id}",
            "object_type": object_type,
            "object_id": object_id,
            "version": version,
            "record_id": source.get("record_id"),
            "property": source.get("property", ""),
            "update_time": source.get("update_time"),
        })
    return sources


def _geometry_source_datasets(feature: dict[str, Any]) -> list[str]:
    return sorted({
        str(source.get("dataset"))
        for source in feature.get("properties", {}).get("sources", [])
        if source.get("dataset") and source.get("property") in ("", None)
    })


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


def _write_jsonl_gzip(path: Path, records: list[dict[str, Any]], sort_key: str) -> dict[str, Any]:
    records.sort(key=lambda record: str(record.get(sort_key, "")))
    digest = hashlib.sha256()
    count = 0
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0, filename="") as compressed:
            for record in records:
                line = _canonical_json(record) + b"\n"
                compressed.write(line)
                digest.update(line)
                count += 1
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "path": path.name,
        "feature_count": count,
        "compressed_bytes": path.stat().st_size,
        "compressed_sha256": file_hash,
        "uncompressed_sha256": digest.hexdigest(),
    }


def _read_jsonl_gzip(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                yield json.loads(line)
            except json.JSONDecodeError as error:
                raise ReconciliationError(f"{path.name}:{line_number} is invalid JSON") from error


def _load_overture_features(path: Path, transformer: Transformer):
    features = []
    geometries = []
    source_index: dict[tuple[str, str], list[tuple[int, dict[str, Any]]]] = {}
    for feature in _read_jsonl_gzip(path):
        index = len(features)
        features.append(feature)
        geometries.append(_project_geometry(feature["geometry"], transformer))
        for source in _root_osm_sources(feature):
            key = (source["object_type"], source["object_id"])
            source_index.setdefault(key, []).append((index, source))
    return features, geometries, source_index


def _spatial_best_match(
    geometry: Any,
    tree: STRtree,
    overture_geometries: list[Any],
    overture_features: list[dict[str, Any]],
) -> tuple[int | None, dict[str, float] | None]:
    candidates = tree.query(geometry, predicate="intersects")
    best_index = None
    best_overlap = None
    for candidate in candidates:
        index = int(candidate)
        overlap = _geometry_overlap(geometry, overture_geometries[index])
        if best_overlap is None or overlap["iou"] > best_overlap["iou"]:
            best_index = index
            best_overlap = overlap
    return best_index, best_overlap


def _build_exact_match_record(
    overture_feature: dict[str, Any],
    overture_source: dict[str, Any],
    osm_feature: dict[str, Any],
    overlap: dict[str, float],
) -> dict[str, Any]:
    osm_properties = osm_feature["properties"]
    current_version = osm_properties.get("source_version")
    source_version = overture_source.get("version")
    version_delta = (
        int(current_version) - int(source_version)
        if isinstance(current_version, int) and source_version is not None
        else None
    )
    return {
        "overture_feature_id": overture_feature["id"],
        "overture_source_record_id": overture_source["record_id"],
        "overture_source_property": overture_source.get("property", ""),
        "overture_source_version": source_version,
        "overture_source_update_time": overture_source.get("update_time"),
        "osm_source_feature_id": osm_properties["source_feature_id"],
        "osm_source_version": current_version,
        "osm_source_timestamp": osm_properties.get("source_timestamp"),
        "version_delta": version_delta,
        "version_changed": version_delta not in (None, 0),
        "match_method": "exact_osm_object_id",
        "geometry_iou": overlap["iou"],
        "geometry_identical": overlap["iou"] >= IDENTICAL_GEOMETRY_IOU,
        "area_ratio": overlap["area_ratio"],
        "centroid_distance_m": overlap["centroid_distance_m"],
        "overture_geometry_source_datasets": _geometry_source_datasets(overture_feature),
        "overture_boundary_relation": overture_feature["properties"].get("boundary_relation"),
        "osm_boundary_relation": osm_properties.get("boundary_relation"),
        "osm_layers": osm_properties.get("layers", []),
        "osm_tags": osm_properties.get("tags", {}),
    }


def _build_spatial_candidate(
    osm_feature: dict[str, Any],
    overture_feature: dict[str, Any],
    overlap: dict[str, float],
    threshold: float,
    high_threshold: float,
) -> dict[str, Any]:
    osm_properties = osm_feature["properties"]
    candidate_class = classify_spatial_iou(overlap["iou"], threshold, high_threshold)
    return {
        "osm_source_feature_id": osm_properties["source_feature_id"],
        "osm_source_object_type": osm_properties["source_object_type"],
        "osm_source_object_id": osm_properties["source_object_id"],
        "osm_source_version": osm_properties.get("source_version"),
        "overture_feature_id": overture_feature["id"],
        "candidate_class": candidate_class,
        "match_method": "spatial_overlap_candidate_only",
        "geometry_iou": overlap["iou"],
        "area_ratio": overlap["area_ratio"],
        "centroid_distance_m": overlap["centroid_distance_m"],
        "overture_geometry_source_datasets": _geometry_source_datasets(overture_feature),
        "overture_boundary_relation": overture_feature["properties"].get("boundary_relation"),
        "osm_boundary_relation": osm_properties.get("boundary_relation"),
        "osm_tags": osm_properties.get("tags", {}),
        "automatic_merge": False,
    }


def _supplemental_feature(
    osm_feature: dict[str, Any],
    best_overture: dict[str, Any] | None,
    overlap: dict[str, float] | None,
) -> dict[str, Any]:
    result = json.loads(json.dumps(osm_feature))
    properties = result["properties"]
    properties["reconciliation"] = {
        "candidate_class": "supplemental_candidate",
        "match_method": "no_exact_osm_id_and_low_or_no_spatial_overlap",
        "automatic_merge": False,
        "best_overture_feature_id": best_overture["id"] if best_overture else None,
        "best_geometry_iou": overlap["iou"] if overlap else 0.0,
        "best_area_ratio": overlap["area_ratio"] if overlap else None,
        "best_centroid_distance_m": overlap["centroid_distance_m"] if overlap else None,
    }
    return result


def reconcile_snapshots(
    overture_dir: Path,
    osm_dir: Path,
    output_dir: Path,
    spatial_match_iou: float = DEFAULT_SPATIAL_MATCH_IOU,
    high_overlap_iou: float = DEFAULT_HIGH_OVERLAP_IOU,
    proj_data_dir: str | None = None,
) -> dict[str, Any]:
    if not 0 <= spatial_match_iou < high_overlap_iou <= 1:
        raise ReconciliationError("spatial IoU thresholds must satisfy 0 <= match < high <= 1")

    overture_manifest = json.loads((overture_dir / "manifest.json").read_text(encoding="utf-8"))
    osm_manifest = json.loads((osm_dir / "manifest.json").read_text(encoding="utf-8"))
    if overture_manifest["boundary"]["geoid"] != osm_manifest["boundary"]["geoid"]:
        raise ReconciliationError("Overture and OSM snapshots use different Census boundaries")
    if overture_manifest["boundary"]["context_margin_m"] != osm_manifest["boundary"]["context_margin_m"]:
        raise ReconciliationError("Overture and OSM snapshots use different context margins")
    if overture_manifest["coordinate_reference_system"] != osm_manifest["coordinate_reference_system"]:
        raise ReconciliationError("source snapshots use different geographic coordinate systems")

    configure_proj_data_directory(proj_data_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    transformer = Transformer.from_crs(
        "OGC:CRS84", "EPSG:6344", always_xy=True,
        allow_ballpark=False, only_best=True,
    )
    operation_accuracy = float(transformer.accuracy)
    if not math.isfinite(operation_accuracy) or not 0 <= operation_accuracy <= 2.0:
        raise ReconciliationError("WGS84-to-EPSG:6344 source geometry transform exceeds the 2 m operation limit")

    overture_buildings, overture_building_geometries, building_source_index = _load_overture_features(
        overture_dir / "buildings.geojsonl.gz", transformer
    )
    overture_parts, overture_part_geometries, part_source_index = _load_overture_features(
        overture_dir / "building-parts.geojsonl.gz", transformer
    )
    building_tree = STRtree(overture_building_geometries)
    part_tree = STRtree(overture_part_geometries) if overture_part_geometries else None

    exact_building_records: list[dict[str, Any]] = []
    spatial_building_records: list[dict[str, Any]] = []
    supplemental_buildings: list[dict[str, Any]] = []
    stale_building_records: list[dict[str, Any]] = []
    exact_part_records: list[dict[str, Any]] = []
    spatial_part_records: list[dict[str, Any]] = []
    supplemental_parts: list[dict[str, Any]] = []
    stale_part_records: list[dict[str, Any]] = []

    matched_building_source_ids: set[tuple[str, str]] = set()
    matched_part_source_ids: set[tuple[str, str]] = set()
    building_iou_counts = Counter()
    building_version_geometry_counts = Counter()
    spatial_class_counts = Counter()
    spatial_source_dataset_counts = Counter()
    supplemental_boundary_counts = Counter()
    part_spatial_class_counts = Counter()
    osm_source_ids_all_layers: set[tuple[str, str]] = set()
    building_iou_bucket_counts = Counter()

    osm_building_count = 0
    osm_part_count = 0
    osm_feature_count = 0

    for osm_feature in _read_jsonl_gzip(osm_dir / "features.geojsonl.gz"):
        osm_feature_count += 1
        osm_properties = osm_feature["properties"]
        key = (osm_properties["source_object_type"], osm_properties["source_object_id"])
        osm_source_ids_all_layers.add(key)
        layers = set(osm_properties.get("layers", []))
        if "buildings" not in layers and "building_parts" not in layers:
            continue
        for is_part in (False, True):
            if is_part and "building_parts" not in layers:
                continue
            if not is_part and "buildings" not in layers:
                continue

            if is_part:
                osm_part_count += 1
                source_index = part_source_index
                overture_features = overture_parts
                overture_geometries = overture_part_geometries
                tree = part_tree
                exact_records = exact_part_records
                spatial_records = spatial_part_records
                supplemental_records = supplemental_parts
                matched_ids = matched_part_source_ids
            else:
                osm_building_count += 1
                source_index = building_source_index
                overture_features = overture_buildings
                overture_geometries = overture_building_geometries
                tree = building_tree
                exact_records = exact_building_records
                spatial_records = spatial_building_records
                supplemental_records = supplemental_buildings
                matched_ids = matched_building_source_ids

            if key in source_index:
                osm_geometry = _project_geometry(osm_feature["geometry"], transformer)
                matched_ids.add(key)
                for overture_index, source_record in source_index[key]:
                    overlap = _geometry_overlap(overture_geometries[overture_index], osm_geometry)
                    exact_records.append(_build_exact_match_record(
                        overture_features[overture_index], source_record, osm_feature, overlap
                    ))
                    if not is_part:
                        building_iou_counts["identical" if overlap["iou"] >= IDENTICAL_GEOMETRY_IOU else "different"] += 1
                        iou = overlap["iou"]
                        iou_bucket = (
                            "identical" if iou >= IDENTICAL_GEOMETRY_IOU
                            else "0.99_to_0.999999" if iou >= 0.99
                            else "0.90_to_0.99" if iou >= 0.90
                            else "0.80_to_0.90" if iou >= 0.80
                            else "0.50_to_0.80" if iou >= 0.50
                            else "below_0.50"
                        )
                        building_iou_bucket_counts[iou_bucket] += 1
                        current_version = osm_properties.get("source_version")
                        source_version = source_record.get("version")
                        version_class = (
                            "different_version" if isinstance(current_version, int) and source_version is not None and current_version != source_version
                            else "same_version"
                        )
                        geometry_class = "identical" if overlap["iou"] >= IDENTICAL_GEOMETRY_IOU else "changed"
                        building_version_geometry_counts[(version_class, geometry_class)] += 1
                continue

            osm_geometry = _project_geometry(osm_feature["geometry"], transformer)
            if tree is None:
                best_index, overlap = None, None
            else:
                best_index, overlap = _spatial_best_match(
                    osm_geometry, tree, overture_geometries, overture_features
                )
            if overlap and overlap["iou"] >= spatial_match_iou:
                overture_feature = overture_features[best_index]
                candidate = _build_spatial_candidate(
                    osm_feature, overture_feature, overlap, spatial_match_iou, high_overlap_iou
                )
                spatial_records.append(candidate)
                if not is_part:
                    spatial_class_counts[candidate["candidate_class"]] += 1
                    for dataset in candidate["overture_geometry_source_datasets"]:
                        spatial_source_dataset_counts[dataset] += 1
                else:
                    part_spatial_class_counts[candidate["candidate_class"]] += 1
            else:
                best_overture = overture_features[best_index] if best_index is not None else None
                supplemental_records.append(_supplemental_feature(osm_feature, best_overture, overlap))
                if not is_part:
                    supplemental_boundary_counts[osm_properties.get("boundary_relation", "unknown")] += 1

    for source_index, overture_features, matched_ids, stale_records in (
        (building_source_index, overture_buildings, matched_building_source_ids, stale_building_records),
        (part_source_index, overture_parts, matched_part_source_ids, stale_part_records),
    ):
        for key, references in source_index.items():
            if key in matched_ids:
                continue
            for overture_index, source_record in references:
                stale_records.append({
                    "overture_feature_id": overture_features[overture_index]["id"],
                    "overture_source_feature_id": f"osm:{key[0]}:{key[1]}",
                    "overture_source_record_id": source_record["record_id"],
                    "overture_source_version": source_record["version"],
                    "overture_source_update_time": source_record["update_time"],
                    "status": (
                        "present_in_current_osm_extract_without_matching_building_layer"
                        if key in osm_source_ids_all_layers
                        else "not_present_in_current_osm_extract"
                    ),
                    "delete_or_replace_geometry": False,
                })

    assets = {}
    output_specs = [
        ("building_enrichment", "building-enrichment.jsonl.gz", exact_building_records, "overture_feature_id"),
        ("building_spatial_candidates", "building-spatial-candidates.jsonl.gz", spatial_building_records, "osm_source_feature_id"),
        ("supplemental_buildings", "supplemental-buildings.geojsonl.gz", supplemental_buildings, "id"),
        ("stale_building_sources", "stale-building-sources.jsonl.gz", stale_building_records, "overture_feature_id"),
        ("building_part_enrichment", "building-part-enrichment.jsonl.gz", exact_part_records, "overture_feature_id"),
        ("building_part_spatial_candidates", "building-part-spatial-candidates.jsonl.gz", spatial_part_records, "osm_source_feature_id"),
        ("supplemental_building_parts", "supplemental-building-parts.geojsonl.gz", supplemental_parts, "id"),
        ("stale_building_part_sources", "stale-building-part-sources.jsonl.gz", stale_part_records, "overture_feature_id"),
    ]
    for key, filename, records, sort_key in output_specs:
        assets[key] = _write_jsonl_gzip(output_dir / filename, records, sort_key)

    manifest = {
        "schema_version": "1.0.0",
        "dataset": "stl-citywide-building-reconciliation",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
        "clip_crs": "EPSG:6344",
        "boundary_geoid": overture_manifest["boundary"]["geoid"],
        "context_margin_m": overture_manifest["boundary"]["context_margin_m"],
        "analysis_crs": "EPSG:6344",
        "coordinate_operation_accuracy_m": operation_accuracy,
        "spatial_match_threshold_iou": spatial_match_iou,
        "high_overlap_threshold_iou": high_overlap_iou,
        "identical_geometry_threshold_iou": IDENTICAL_GEOMETRY_IOU,
        "source_snapshots": {
            "overture": {
                "release": overture_manifest["release"],
                "schema_version": overture_manifest["collections"]["building"]["schema_version"],
                "license": overture_manifest["license"],
                "source_manifest_sha256": hashlib.sha256((overture_dir / "manifest.json").read_bytes()).hexdigest(),
            },
            "osm": {
                "pbf_url": osm_manifest["source"]["url"],
                "pbf_sha256": osm_manifest["source"]["sha256"],
                "extract_sha256": osm_manifest["extract"]["sha256"],
                "license": osm_manifest["license"],
                "source_manifest_sha256": hashlib.sha256((osm_dir / "manifest.json").read_bytes()).hexdigest(),
            },
        },
        "counts": {
            "overture_parent_buildings": len(overture_buildings),
            "overture_building_parts": len(overture_parts),
            "overture_osm_geometry_source_ids": len(building_source_index),
            "current_osm_building_features": osm_building_count,
            "current_osm_building_part_features": osm_part_count,
            "osm_features_scanned": osm_feature_count,
            "exact_building_id_matches": len(matched_building_source_ids),
            "exact_building_enrichment_records": len(exact_building_records),
            "stale_overture_building_source_ids": len(stale_building_records),
            "stale_building_sources_present_in_current_osm_extract": sum(
                record["status"] == "present_in_current_osm_extract_without_matching_building_layer"
                for record in stale_building_records
            ),
            "stale_building_sources_absent_from_current_osm_extract": sum(
                record["status"] == "not_present_in_current_osm_extract"
                for record in stale_building_records
            ),
            "osm_buildings_without_exact_id_match": len(spatial_building_records) + len(supplemental_buildings),
            "building_spatial_overlap_candidates": len(spatial_building_records),
            "building_supplemental_candidates": len(supplemental_buildings),
            "exact_building_part_id_matches": len(matched_part_source_ids),
            "exact_building_part_enrichment_records": len(exact_part_records),
            "stale_overture_part_source_ids": len(stale_part_records),
            "stale_building_part_sources_present_in_current_osm_extract": sum(
                record["status"] == "present_in_current_osm_extract_without_matching_building_layer"
                for record in stale_part_records
            ),
            "stale_building_part_sources_absent_from_current_osm_extract": sum(
                record["status"] == "not_present_in_current_osm_extract"
                for record in stale_part_records
            ),
            "osm_parts_without_exact_id_match": len(spatial_part_records) + len(supplemental_parts),
            "part_spatial_overlap_candidates": len(spatial_part_records),
            "part_supplemental_candidates": len(supplemental_parts),
        },
        "building_geometry_match_quality": {
            "exact_id_match_iou_counts": dict(sorted(building_iou_counts.items())),
            "exact_id_match_iou_buckets": dict(sorted(building_iou_bucket_counts.items())),
            "version_vs_geometry_counts": {
                f"{version_class}:{geometry_class}": count
                for (version_class, geometry_class), count in sorted(building_version_geometry_counts.items())
            },
            "spatial_candidate_class_counts": dict(sorted(spatial_class_counts.items())),
            "spatial_candidate_overture_geometry_source_counts": dict(sorted(spatial_source_dataset_counts.items())),
            "supplemental_boundary_relation_counts": dict(sorted(supplemental_boundary_counts.items())),
        },
        "part_spatial_candidate_class_counts": dict(sorted(part_spatial_class_counts.items())),
        "assets": assets,
        "policy": [
            "Exact OSM object IDs are the only automatic source-identity join.",
            "Spatial overlap candidates are recorded but never automatically merged.",
            "Overture features with stale/missing OSM source IDs are preserved; absence from a newer PBF is not grounds for deletion.",
            "Low/no-overlap OSM features are emitted as supplemental candidates, not promoted to canonical runtime geometry.",
            "Building-part relationships and parent geometry are not inferred from spatial overlap alone.",
        ],
        "limitations": [
            "Spatial overlap uses the documented 4 m NAD83/WGS84 research coordinate-operation fallback.",
            "IoU is a candidate-ranking signal, not proof of real-world building identity.",
            "No building geometry is altered or merged by this stage.",
        ],
    }
    (output_dir / "manifest.json").write_bytes(_canonical_json(manifest) + b"\n")
    print(json.dumps({
        "counts": manifest["counts"],
        "building_geometry_match_quality": manifest["building_geometry_match_quality"],
        "part_spatial_candidate_class_counts": manifest["part_spatial_candidate_class_counts"],
        "assets": manifest["assets"],
    }, indent=2, sort_keys=True))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overture-dir", type=Path, required=True)
    parser.add_argument("--osm-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--proj-data-dir", default=None, help="Directory containing pinned local PROJ grids")
    parser.add_argument("--spatial-match-iou", type=float, default=DEFAULT_SPATIAL_MATCH_IOU)
    parser.add_argument("--high-overlap-iou", type=float, default=DEFAULT_HIGH_OVERLAP_IOU)
    args = parser.parse_args()
    reconcile_snapshots(
        args.overture_dir,
        args.osm_dir,
        args.output_dir,
        spatial_match_iou=args.spatial_match_iou,
        high_overlap_iou=args.high_overlap_iou,
        proj_data_dir=args.proj_data_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
