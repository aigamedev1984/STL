#!/usr/bin/env python3
"""Validate the filtered OSM geometry and topology snapshot."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from shapely import get_coordinates
from shapely.geometry import shape

from scripts.research.export_citywide_osm import (
    LICENSE,
    NETWORK_LAYERS,
    OSM_TAG_WHITELIST,
    RELATION_TYPES_TO_PRESERVE,
)


class OSMValidationError(ValueError):
    """Raised when the OSM source snapshot violates its data contract."""


def validate_feature(feature: dict[str, Any], uncertainty_m: float) -> tuple[Any, int]:
    if feature.get("type") != "Feature":
        raise OSMValidationError("record is not a GeoJSON Feature")
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        raise OSMValidationError("feature properties are missing")

    object_type = properties.get("source_object_type")
    object_id = properties.get("source_object_id")
    if object_type not in ("node", "way", "relation") or not isinstance(object_id, str) or not object_id.isdigit():
        raise OSMValidationError("source OSM object identity is invalid")
    source_id = f"osm:{object_type}:{object_id}"
    if properties.get("source_feature_id") != source_id:
        raise OSMValidationError("source feature ID does not match OSM object identity")

    role = properties.get("geometry_role")
    if feature.get("id") != f"{source_id}:{role}":
        raise OSMValidationError("stable feature ID does not match source identity and geometry role")
    if properties.get("source_provider") != "OpenStreetMap contributors":
        raise OSMValidationError("unexpected OSM source provider")
    if properties.get("source_license") != LICENSE or properties.get("source_collection") != "osm_geometry":
        raise OSMValidationError("OSM license or collection metadata is inconsistent")
    if not isinstance(properties.get("source_export_id"), str) or not properties["source_export_id"]:
        raise OSMValidationError("Osmium export ID is missing")

    if role not in ("point", "line", "area"):
        raise OSMValidationError("unknown geometry role")
    relation = properties.get("boundary_relation")
    if relation not in ("inside", "crosses", "context"):
        raise OSMValidationError("unknown boundary relation")
    value = properties.get("boundary_relation_uncertainty_m")
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
        raise OSMValidationError("boundary uncertainty is not finite")
    if abs(float(value) - uncertainty_m) > 1e-6:
        raise OSMValidationError("feature boundary uncertainty differs from manifest")

    layers = properties.get("layers")
    if not isinstance(layers, list) or not layers or any(not isinstance(layer, str) or not layer for layer in layers):
        raise OSMValidationError("feature has no semantic layer classification")
    tags = properties.get("tags")
    if not isinstance(tags, dict):
        raise OSMValidationError("feature tags are missing")
    if any(key not in OSM_TAG_WHITELIST for key in tags):
        raise OSMValidationError("feature contains a tag outside the approved allowlist")
    if any(key.startswith(("addr:", "contact:")) or key in {"phone", "email", "user", "uid", "changeset", "website", "url"} for key in tags):
        raise OSMValidationError("feature contains an excluded address/contact/contributor field")

    geometry_data = feature.get("geometry")
    if not isinstance(geometry_data, dict):
        raise OSMValidationError("feature geometry is missing")
    geometry = shape(geometry_data)
    if geometry.is_empty or not geometry.is_valid:
        raise OSMValidationError("feature geometry is empty or invalid")
    expected_role = (
        "area" if geometry.geom_type in ("Polygon", "MultiPolygon")
        else "line" if geometry.geom_type in ("LineString", "MultiLineString")
        else "point" if geometry.geom_type in ("Point", "MultiPoint")
        else None
    )
    if expected_role != role or expected_role is None:
        raise OSMValidationError("geometry type does not match its role")
    bounds = geometry.bounds
    if len(bounds) != 4 or not all(math.isfinite(float(item)) for item in bounds):
        raise OSMValidationError("geometry bounds contain non-finite coordinates")
    west, south, east, north = bounds
    if west < -180 or east > 180 or south < -90 or north > 90:
        raise OSMValidationError("geometry lies outside OGC:CRS84 bounds")
    coordinates = get_coordinates(geometry)
    if coordinates.size == 0 or not all(math.isfinite(float(item)) for item in coordinates.flat):
        raise OSMValidationError("geometry contains non-finite coordinates")

    node_ids = properties.get("way_node_ids")
    alignment = properties.get("way_node_alignment")
    network_way = object_type == "way" and role == "line" and bool(set(layers) & NETWORK_LAYERS)
    if network_way:
        if not isinstance(node_ids, list) or not node_ids:
            raise OSMValidationError("network way is missing source node IDs")
        if any(not isinstance(node_id, int) or isinstance(node_id, bool) for node_id in node_ids):
            raise OSMValidationError("network way node IDs are not integers")
        coordinate_count = (
            len(geometry.coords) if geometry.geom_type == "LineString"
            else sum(len(part.coords) for part in geometry.geoms)
        )
        if alignment is not True or len(node_ids) != coordinate_count:
            raise OSMValidationError("network way node IDs do not align with its geometry")
    elif node_ids is not None or alignment is not None:
        raise OSMValidationError("non-network feature unexpectedly contains way node IDs")

    clipped = properties.get("geometry_clipped_to_context")
    if not isinstance(clipped, bool):
        raise OSMValidationError("context clipping flag is missing")
    return geometry, int(len(coordinates))


def validate_relation(relation: dict[str, Any]) -> None:
    relation_id = relation.get("source_object_id")
    if not isinstance(relation_id, str) or not relation_id.isdigit():
        raise OSMValidationError("relation source ID is invalid")
    if relation.get("id") != f"osm:relation:{relation_id}":
        raise OSMValidationError("relation stable ID is inconsistent")
    relation_type = relation.get("relation_type")
    if relation_type not in RELATION_TYPES_TO_PRESERVE:
        raise OSMValidationError("unexpected relation type")
    tags = relation.get("tags")
    if not isinstance(tags, dict) or any(key not in OSM_TAG_WHITELIST for key in tags):
        raise OSMValidationError("relation tags violate the allowlist")
    members = relation.get("members")
    missing = relation.get("missing_members")
    if not isinstance(members, list) or not isinstance(missing, list):
        raise OSMValidationError("relation members or missing member list is invalid")
    if any(
        not isinstance(member, dict)
        or member.get("type") not in ("n", "w", "r")
        or not isinstance(member.get("ref"), int)
        or isinstance(member.get("ref"), bool)
        or not isinstance(member.get("role"), str)
        for member in members
    ):
        raise OSMValidationError("relation member structure is invalid")
    if any(member not in members for member in missing):
        raise OSMValidationError("missing relation member is not part of the relation")
    if relation.get("missing_member_count") != len(missing):
        raise OSMValidationError("relation missing-member count is inconsistent")
    if relation.get("member_reference_complete") is not (len(missing) == 0):
        raise OSMValidationError("relation completeness flag is inconsistent")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_jsonl_asset(path: Path, asset: dict[str, Any]):
    if _sha256_file(path) != asset.get("compressed_sha256"):
        raise OSMValidationError(f"{path.name} compressed checksum mismatch")
    digest = hashlib.sha256()
    count = 0
    with gzip.open(path, "rb") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.endswith(b"\n"):
                raise OSMValidationError(f"{path.name}:{line_number} is not newline terminated")
            digest.update(line)
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise OSMValidationError(f"{path.name}:{line_number} is invalid JSON") from error
            count += 1
            yield record
    if count != asset.get("feature_count"):
        raise OSMValidationError(f"{path.name} record count mismatch")
    if digest.hexdigest() != asset.get("uncompressed_sha256"):
        raise OSMValidationError(f"{path.name} uncompressed checksum mismatch")


def validate_snapshot(input_dir: Path) -> dict[str, Any]:
    manifest = json.loads((input_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("license") != LICENSE:
        raise OSMValidationError("manifest license is not ODbL-1.0")
    if manifest.get("coordinate_reference_system") != "OGC:CRS84 (longitude, latitude)":
        raise OSMValidationError("manifest CRS is not OGC:CRS84")
    boundary = manifest.get("boundary", {})
    if boundary.get("clip_crs") != "EPSG:6344" or boundary.get("analysis_crs") != "EPSG:6344":
        raise OSMValidationError("OSM boundary analysis is not in EPSG:6344")
    if boundary.get("boundary_transform_accuracy_m") is None or boundary["boundary_transform_accuracy_m"] > 0.2:
        raise OSMValidationError("Census boundary transformation exceeds 0.2 m")
    if boundary.get("source_transform_accuracy_m") is None or boundary["source_transform_accuracy_m"] > 2.0:
        raise OSMValidationError("WGS84 source transformation exceeds 2 m")
    if boundary.get("query_bbox_transform_accuracy_m") is None or boundary["query_bbox_transform_accuracy_m"] > 2.0:
        raise OSMValidationError("query bbox inverse transformation exceeds 2 m")
    uncertainty_m = boundary["boundary_relation_uncertainty_m"]
    if not isinstance(uncertainty_m, (int, float)) or not 0 <= uncertainty_m <= 2.0:
        raise OSMValidationError("boundary relation uncertainty exceeds the 2 m EPSG:6344 operation limit")

    features_asset = manifest["assets"]["features"]
    relations_asset = manifest["assets"]["relations"]
    quarantine_asset = manifest["assets"]["quarantine"]
    feature_counts = Counter()
    layer_counts = Counter()
    geometry_types = Counter()
    object_types = Counter()
    boundary_counts = Counter()
    unique_ids: set[str] = set()
    source_role_counts = Counter()
    vertex_count = 0
    network_way_count = 0

    for feature in _read_jsonl_asset(input_dir / features_asset["path"], features_asset):
        geometry, vertices = validate_feature(feature, float(uncertainty_m))
        vertex_count += vertices
        properties = feature["properties"]
        feature_id = feature["id"]
        if feature_id in unique_ids:
            raise OSMValidationError(f"duplicate stable feature ID: {feature_id}")
        unique_ids.add(feature_id)
        feature_counts["features"] += 1
        geometry_types[geometry.geom_type] += 1
        object_types[properties["source_object_type"]] += 1
        boundary_counts[properties["boundary_relation"]] += 1
        source_role_counts[properties["geometry_role"]] += 1
        for layer in properties["layers"]:
            layer_counts[layer] += 1
        if properties["way_node_ids"] is not None:
            network_way_count += 1

    relation_counts = Counter()
    incomplete_relation_counts = Counter()
    relation_member_counts = Counter()
    for relation in _read_jsonl_asset(input_dir / relations_asset["path"], relations_asset):
        validate_relation(relation)
        relation_counts[relation["relation_type"]] += 1
        if not relation["member_reference_complete"]:
            incomplete_relation_counts[relation["relation_type"]] += 1
        relation_member_counts[relation["relation_type"]] += len(relation["members"])

    quarantine_count = 0
    for record in _read_jsonl_asset(input_dir / quarantine_asset["path"], quarantine_asset):
        if not isinstance(record, dict) or not isinstance(record.get("reason"), str):
            raise OSMValidationError("quarantine record is malformed")
        quarantine_count += 1

    osmium_report = manifest["osmium_export"]
    if feature_counts["features"] != features_asset["feature_count"]:
        raise OSMValidationError("feature count mismatch")
    if dict(sorted(layer_counts.items())) != osmium_report["layer_counts"]:
        raise OSMValidationError("layer counts differ from manifest")
    if dict(sorted(geometry_types.items())) != osmium_report["geometry_types"]:
        raise OSMValidationError("geometry type counts differ from manifest")
    if dict(sorted(object_types.items())) != osmium_report["source_object_types"]:
        raise OSMValidationError("source object type counts differ from manifest")
    if dict(sorted(boundary_counts.items())) != osmium_report["boundary_relation_counts"]:
        raise OSMValidationError("boundary relation counts differ from manifest")
    if network_way_count != osmium_report["network_way_count"]:
        raise OSMValidationError("network way count differs from manifest")
    if dict(sorted(relation_counts.items())) != osmium_report["relations"]["preserved_relation_counts"]:
        raise OSMValidationError("relation counts differ from manifest")
    if dict(sorted(incomplete_relation_counts.items())) != osmium_report["relations"]["relations_with_missing_members"]:
        raise OSMValidationError("incomplete relation counts differ from manifest")
    if quarantine_count != manifest["quarantine"]["feature_count"]:
        raise OSMValidationError("quarantine count differs from manifest")
    warnings = osmium_report.get("warning_messages", [])
    if len(warnings) != osmium_report.get("warning_line_count"):
        raise OSMValidationError("Osmium warning messages do not match warning count")

    report = {
        "validation_schema_version": "1.0.0",
        "status": "passed",
        "source_pbf_sha256": manifest["source"]["sha256"],
        "extract_sha256": manifest["extract"]["sha256"],
        "boundary_geoid": manifest["boundary"]["geoid"],
        "boundary_relation_uncertainty_m": uncertainty_m,
        "feature_count": feature_counts["features"],
        "geometry_types": dict(sorted(geometry_types.items())),
        "geometry_vertex_count": vertex_count,
        "source_object_types": dict(sorted(object_types.items())),
        "boundary_relation_counts": dict(sorted(boundary_counts.items())),
        "layer_counts": dict(sorted(layer_counts.items())),
        "network_way_count": network_way_count,
        "relation_counts": dict(sorted(relation_counts.items())),
        "incomplete_relation_counts": dict(sorted(incomplete_relation_counts.items())),
        "quarantine_count": quarantine_count,
        "osmium_warning_line_count": len(warnings),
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
