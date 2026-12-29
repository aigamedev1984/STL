#!/usr/bin/env python3
"""Validate a generated citywide Overture GeoJSONL snapshot before promotion."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from shapely import get_coordinates
from shapely.geometry import shape


class SnapshotValidationError(ValueError):
    """Raised when a source snapshot violates its manifest or geometry contract."""


def _finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _valid_json_pointer(value: Any) -> bool:
    if value is None or value == "":
        return True
    if not isinstance(value, str) or not value.startswith("/"):
        return False
    return re.search(r"~(?![01])", value) is None


def validate_feature(
    feature: dict[str, Any],
    feature_type: str,
    release: str,
    schema_version: str,
) -> tuple[Any, int]:
    if feature.get("type") != "Feature":
        raise SnapshotValidationError("record is not a GeoJSON Feature")
    source_id = feature.get("id")
    expected_prefix = f"overture:{feature_type}:"
    if not isinstance(source_id, str) or not source_id.startswith(expected_prefix):
        raise SnapshotValidationError("feature ID is missing its stable collection namespace")

    properties = feature.get("properties")
    if not isinstance(properties, dict):
        raise SnapshotValidationError("feature properties are missing")
    if properties.get("source_collection") != feature_type:
        raise SnapshotValidationError("feature collection does not match its asset")
    if properties.get("source_release") != release:
        raise SnapshotValidationError("feature release does not match the manifest")
    if properties.get("source_schema_version") != schema_version or schema_version == "unknown":
        raise SnapshotValidationError("feature schema version is missing or inconsistent")
    if properties.get("source_feature_id") != source_id[len(expected_prefix):]:
        raise SnapshotValidationError("source feature ID does not match the namespaced ID")

    relation = properties.get("boundary_relation")
    if relation not in ("inside", "crosses", "context"):
        raise SnapshotValidationError("unknown boundary relation")
    uncertainty = properties.get("boundary_relation_uncertainty_m")
    if not _finite_number(uncertainty) or not 0 <= uncertainty <= 2.0:
        raise SnapshotValidationError("boundary relation uncertainty exceeds the 2 m EPSG:6344 operation limit")

    for field in ("height_m", "min_height_m", "num_floors", "roof_height_m"):
        value = properties.get(field)
        if value is not None and not _finite_number(value):
            raise SnapshotValidationError(f"{field} is not a finite number")
    for field in ("height_m", "num_floors", "roof_height_m"):
        value = properties.get(field)
        if value is not None and value <= 0:
            raise SnapshotValidationError(f"{field} must be positive when present")

    sources = properties.get("sources")
    if not isinstance(sources, list):
        raise SnapshotValidationError("source provenance must be a list")
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("dataset"), str) or not source["dataset"]:
            raise SnapshotValidationError("source record has no dataset name")
        if not _valid_json_pointer(source.get("property")):
            raise SnapshotValidationError("source property is not a valid JSON Pointer")
        confidence = source.get("confidence")
        if confidence is not None and not _finite_number(confidence):
            raise SnapshotValidationError("source confidence is not finite")

    if feature_type == "building_part":
        parent_id = properties.get("building_id")
        if not isinstance(parent_id, str) or not parent_id:
            raise SnapshotValidationError("building part has no parent building ID")

    geometry_data = feature.get("geometry")
    if not isinstance(geometry_data, dict):
        raise SnapshotValidationError("feature geometry is missing")
    geometry = shape(geometry_data)
    if geometry.is_empty or not geometry.is_valid:
        raise SnapshotValidationError("feature geometry is empty or invalid")
    if geometry.geom_type not in ("Polygon", "MultiPolygon"):
        raise SnapshotValidationError("building geometry is not Polygon or MultiPolygon")
    bounds = geometry.bounds
    if len(bounds) != 4 or not all(math.isfinite(float(value)) for value in bounds):
        raise SnapshotValidationError("geometry bounds contain non-finite coordinates")
    west, south, east, north = bounds
    if west < -180 or east > 180 or south < -90 or north > 90:
        raise SnapshotValidationError("geometry coordinates are outside OGC:CRS84 bounds")
    coordinates = get_coordinates(geometry)
    if coordinates.size == 0 or not all(math.isfinite(float(value)) for value in coordinates.flat):
        raise SnapshotValidationError("geometry contains non-finite coordinates")
    return geometry, int(len(coordinates))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _validate_jsonl_asset(
    path: Path,
    asset: dict[str, Any],
    feature_type: str | None,
    release: str,
    schema_version: str | None,
    parent_ids: set[str] | None = None,
) -> dict[str, Any]:
    compressed_hash = _sha256_file(path)
    if compressed_hash != asset.get("compressed_sha256"):
        raise SnapshotValidationError(f"{path.name} compressed SHA-256 does not match manifest")

    count = 0
    uncompressed_hash = hashlib.sha256()
    relation_counts = Counter()
    geometry_types = Counter()
    source_datasets = Counter()
    source_property_paths = Counter()
    heights = 0
    floors = 0
    vertex_count = 0
    source_ids: set[str] = set()
    part_parent_ids: set[str] = set()

    with gzip.open(path, "rb") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.endswith(b"\n"):
                raise SnapshotValidationError(f"{path.name}:{line_number} is not newline terminated")
            uncompressed_hash.update(line)
            try:
                feature = json.loads(line)
            except json.JSONDecodeError as error:
                raise SnapshotValidationError(f"{path.name}:{line_number} is invalid JSON") from error

            if feature_type is None:
                if not isinstance(feature, dict) or not feature.get("feature_type") or not feature.get("source_feature_id"):
                    raise SnapshotValidationError("quarantine entry is missing its feature identity")
                count += 1
                continue

            geometry, vertices = validate_feature(feature, feature_type, release, schema_version or "unknown")
            count += 1
            vertex_count += vertices
            geometry_types[geometry.geom_type] += 1
            properties = feature["properties"]
            relation_counts[properties["boundary_relation"]] += 1
            if properties.get("height_m") is not None:
                heights += 1
            if properties.get("num_floors") is not None:
                floors += 1
            source_id = properties["source_feature_id"]
            if source_id in source_ids:
                raise SnapshotValidationError(f"{path.name} contains duplicate source ID {source_id}")
            source_ids.add(source_id)
            if feature_type == "building_part":
                part_parent_ids.add(properties["building_id"])
            for source in properties["sources"]:
                source_datasets[source["dataset"]] += 1
                source_property_paths[source.get("property", "<missing>")] += 1

    if count != asset.get("feature_count"):
        raise SnapshotValidationError(f"{path.name} feature count does not match manifest")
    if uncompressed_hash.hexdigest() != asset.get("uncompressed_sha256"):
        raise SnapshotValidationError(f"{path.name} uncompressed SHA-256 does not match manifest")

    missing_parents = 0
    if feature_type == "building_part" and parent_ids is not None:
        missing_parents = len(part_parent_ids - parent_ids)
        if missing_parents:
            raise SnapshotValidationError(
                f"{missing_parents} building-part parent IDs are missing from the parent extract"
            )

    return {
        "feature_count": count,
        "geometry_types": dict(geometry_types),
        "boundary_relation_counts": dict(relation_counts),
        "vertex_count": vertex_count,
        "height_attribute_count": heights,
        "floor_attribute_count": floors,
        "source_dataset_record_counts": dict(source_datasets),
        "source_property_record_counts": dict(source_property_paths),
        "missing_parent_ids": missing_parents,
        "unique_source_id_count": len(source_ids),
    }


def validate_snapshot(input_dir: Path) -> dict[str, Any]:
    manifest_path = input_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("coordinate_reference_system") != "OGC:CRS84 (longitude, latitude)":
        raise SnapshotValidationError("manifest coordinate reference system is not OGC:CRS84")
    if manifest.get("license") != "ODbL-1.0":
        raise SnapshotValidationError("unexpected source data license")
    boundary = manifest.get("boundary", {})
    if manifest.get("analysis_crs") != "EPSG:6344" or boundary.get("analysis_crs") != "EPSG:6344" or boundary.get("clip_crs") != "EPSG:6344":
        raise SnapshotValidationError("Overture boundary analysis is not in EPSG:6344")
    if boundary.get("boundary_transform_accuracy_m") is None or boundary["boundary_transform_accuracy_m"] > 0.2:
        raise SnapshotValidationError("Census boundary transformation exceeds 0.2 m")
    if boundary.get("source_transform_accuracy_m") is None or boundary["source_transform_accuracy_m"] > 2.0:
        raise SnapshotValidationError("WGS84 source transformation exceeds 2 m")
    if boundary.get("query_bbox_transform_accuracy_m") is None or boundary["query_bbox_transform_accuracy_m"] > 2.0:
        raise SnapshotValidationError("query bbox inverse transformation exceeds 2 m")

    collections = manifest.get("collections") or {}
    building_schema = str(collections.get("building", {}).get("schema_version") or "unknown")
    part_schema = str(collections.get("building_part", {}).get("schema_version") or "unknown")

    buildings_asset = manifest["assets"]["buildings"]
    parts_asset = manifest["assets"]["building_parts"]
    quarantine_asset = manifest["assets"]["quarantine"]
    buildings_path = input_dir / buildings_asset["path"]
    parts_path = input_dir / parts_asset["path"]
    quarantine_path = input_dir / quarantine_asset["path"]

    buildings = _validate_jsonl_asset(
        buildings_path, buildings_asset, "building", manifest["release"], building_schema
    )
    parent_ids = set()
    with gzip.open(buildings_path, "rt", encoding="utf-8") as stream:
        for line in stream:
            feature = json.loads(line)
            parent_ids.add(feature["properties"]["source_feature_id"])
    parts = _validate_jsonl_asset(
        parts_path, parts_asset, "building_part", manifest["release"], part_schema, parent_ids
    )
    quarantine = _validate_jsonl_asset(
        quarantine_path, quarantine_asset, None, manifest["release"], None
    )

    for kind, report in (("building", buildings), ("building_part", parts)):
        expected_count = manifest["selected_feature_counts"][kind]
        if report["feature_count"] != expected_count:
            raise SnapshotValidationError(f"{kind} count differs from manifest")
        if report["boundary_relation_counts"] != manifest["boundary_relation_counts"][kind]:
            raise SnapshotValidationError(f"{kind} boundary relation counts differ from manifest")

    expected_quarantine = manifest["quarantine"]["feature_count"]
    if quarantine["feature_count"] != expected_quarantine:
        raise SnapshotValidationError("quarantine count differs from manifest")

    report = {
        "validation_schema_version": "1.0.0",
        "status": "passed",
        "release": manifest["release"],
        "boundary_geoid": manifest["boundary"]["geoid"],
        "coordinate_reference_system": manifest["coordinate_reference_system"],
        "buildings": buildings,
        "building_parts": parts,
        "quarantine": quarantine,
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
    args = parser.parse_args()
    validate_snapshot(args.input_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
