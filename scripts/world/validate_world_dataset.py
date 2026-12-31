#!/usr/bin/env python3
"""Validate engine-neutral STL world datasets without third-party dependencies."""
from __future__ import annotations

import argparse
import json
import re
import math
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.1.0"
SUPPORTED_SCHEMA_VERSIONS = {"1.0.0", "1.1.0"}
GEOMETRY_TYPES = {"Point": 0, "MultiPoint": 1, "LineString": 1, "MultiLineString": 2, "Polygon": 2, "MultiPolygon": 3}
FEATURE_KINDS = {"building", "road", "terrain", "water", "vegetation", "landmark"}
HEIGHT_METHODS = {"lidar_measured", "authoritative_source", "osm_overture_tag", "imagery_ml_estimate", "floor_count_estimate", "contextual_estimate", "unknown"}
HEIGHT_CONFIDENCE = {"surveyed", "high", "medium", "low", "unknown"}
REVIEW_STATES = {"unreviewed", "accepted", "quarantined", "rejected"}
GAME_ORIGIN_ANCHOR = "Gateway Arch site-level locator (game datum)"
MAX_ORIGIN_TRANSFORM_ACCURACY_M = 5.0


def _fail(message: str) -> None:
    raise ValueError(message)


def _finite_number(value: Any, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        _fail(f"{label} must be a finite number")


def _position(value: Any, label: str) -> None:
    if not isinstance(value, list) or len(value) != 3:
        _fail(f"{label} must be [east, north, up] in metres")
    for axis, number in zip(("east", "north", "up"), value):
        _finite_number(number, f"{label}.{axis}")


def _walk_positions(coords: Any, depth: int, label: str) -> None:
    if depth == 0:
        _position(coords, label)
        return
    if not isinstance(coords, list) or not coords:
        _fail(f"{label} must be a non-empty coordinate array")
    for index, child in enumerate(coords):
        _walk_positions(child, depth - 1, f"{label}[{index}]")


def _geometry(geometry: Any, label: str) -> None:
    if not isinstance(geometry, dict):
        _fail(f"{label} must be an object")
    kind = geometry.get("type")
    if kind not in GEOMETRY_TYPES:
        _fail(f"{label}.type is unsupported")
    _walk_positions(geometry.get("coordinates"), GEOMETRY_TYPES[kind], f"{label}.coordinates")
    if kind in {"Polygon", "MultiPolygon"}:
        polygons = [geometry["coordinates"]] if kind == "Polygon" else geometry["coordinates"]
        for p_index, polygon in enumerate(polygons):
            if not isinstance(polygon, list) or not polygon:
                _fail(f"{label} polygon {p_index} has no rings")
            for r_index, ring in enumerate(polygon):
                if len(ring) < 4 or ring[0] != ring[-1]:
                    _fail(f"{label} polygon {p_index} ring {r_index} must be closed and have at least four positions")


def validate_dataset(data: Any) -> dict[str, int]:
    if not isinstance(data, dict) or data.get("type") != "STLWorldDataset":
        _fail("root.type must be STLWorldDataset")
    schema_version = data.get("schema_version")
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        _fail(f"schema_version must be one of {sorted(SUPPORTED_SCHEMA_VERSIONS)}")
    crs = data.get("coordinate_reference")
    if not isinstance(crs, dict) or crs.get("horizontal") != "EPSG:6344":
        _fail("coordinate_reference.horizontal must be EPSG:6344")
    if crs.get("linear_unit") != "metre" or crs.get("axis_order") != ["east", "north", "up"]:
        _fail("coordinate reference must declare metre units and [east, north, up] axis order")
    origin = data.get("local_origin")
    if not isinstance(origin, dict):
        _fail("local_origin must be an object")
    if schema_version == "1.0.0":
        if origin.get("anchor") != "Gateway Arch ground-level midpoint":
            _fail("STLWorldDataset 1.0.0 local_origin must identify its legacy Gateway Arch midpoint anchor")
    else:
        if origin.get("anchor") != GAME_ORIGIN_ANCHOR:
            _fail("STLWorldDataset 1.1.0 local_origin must identify the Gateway Arch site-level game datum")
        if origin.get("anchor_precision_class") != "site_level_locator" or origin.get("survey_control") is not False:
            _fail("local_origin must declare a site-level locator, not survey control")
        if not isinstance(origin.get("anchor_source"), str) or not origin["anchor_source"].strip():
            _fail("local_origin.anchor_source must identify the locator source")
    state = origin.get("status")
    if state == "unresolved":
        if origin.get("projected_easting_northing_m") is not None or origin.get("elevation_m") is not None:
            _fail("unresolved local origin must not contain guessed coordinates")
    elif state == "resolved":
        xy = origin.get("projected_easting_northing_m")
        if not isinstance(xy, list) or len(xy) != 2:
            _fail("resolved local origin requires projected_easting_northing_m [easting, northing]")
        _finite_number(xy[0], "local_origin.easting")
        _finite_number(xy[1], "local_origin.northing")
        _finite_number(origin.get("elevation_m"), "local_origin.elevation_m")
        if origin.get("horizontal_crs") != "EPSG:6344":
            _fail("resolved local origin.horizontal_crs must be EPSG:6344")
        if schema_version == "1.1.0":
            if origin.get("vertical_crs") != "EPSG:5703":
                _fail("resolved local origin.vertical_crs must be EPSG:5703")
            operation = origin.get("anchor_transform_operation")
            grid_hash = origin.get("anchor_transform_grid_manifest_sha256")
            pyproj_version = origin.get("pyproj_version")
            if not isinstance(operation, str) or not operation.strip():
                _fail("resolved local origin requires coordinate operation provenance")
            if not isinstance(grid_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", grid_hash):
                _fail("resolved local origin requires a valid transform grid manifest SHA-256")
            if not isinstance(pyproj_version, str) or not pyproj_version.strip():
                _fail("resolved local origin requires pyproj version provenance")
            _finite_number(origin.get("anchor_transform_accuracy_m"), "local_origin.anchor_transform_accuracy_m")
            if not 0 <= origin["anchor_transform_accuracy_m"] <= MAX_ORIGIN_TRANSFORM_ACCURACY_M:
                _fail(f"local_origin transform accuracy must be between 0 and {MAX_ORIGIN_TRANSFORM_ACCURACY_M:.1f} m")
        elif not isinstance(origin.get("vertical_crs"), str) or not origin["vertical_crs"].strip():
            _fail("resolved legacy local origin.vertical_crs is required")
        if not isinstance(origin.get("evidence"), list) or not origin["evidence"] or not all(isinstance(item, str) and item.strip() for item in origin["evidence"]):
            _fail("resolved local origin requires evidence references")
    else:
        _fail("local_origin.status must be unresolved or resolved")
    features = data.get("features")
    if not isinstance(features, list):
        _fail("features must be an array")
    seen: set[str] = set()
    counts = {kind: 0 for kind in sorted(FEATURE_KINDS)}
    for index, feature in enumerate(features):
        label = f"features[{index}]"
        if not isinstance(feature, dict):
            _fail(f"{label} must be an object")
        feature_id, kind = feature.get("id"), feature.get("kind")
        if not isinstance(feature_id, str) or not feature_id.strip():
            _fail(f"{label}.id must be a non-empty stable string")
        if feature_id in seen:
            _fail(f"duplicate feature id: {feature_id}")
        seen.add(feature_id)
        if kind not in FEATURE_KINDS:
            _fail(f"{label}.kind is unsupported")
        counts[kind] += 1
        _geometry(feature.get("geometry"), f"{label}.geometry")
        provenance = feature.get("provenance")
        if not isinstance(provenance, list) or not provenance:
            _fail(f"{label}.provenance must contain at least one source record")
        for p_index, source in enumerate(provenance):
            if not isinstance(source, dict) or not all(isinstance(source.get(k), str) and source[k].strip() for k in ("provider", "dataset", "source_id", "license")):
                _fail(f"{label}.provenance[{p_index}] requires provider, dataset, source_id, and license")
            property_path = source.get("property")
            if property_path is not None and (
                not isinstance(property_path, str)
                or (property_path != "" and not property_path.startswith("/"))
            ):
                _fail(f"{label}.provenance[{p_index}].property must be an empty or absolute JSON Pointer")
            source_confidence = source.get("confidence")
            if source_confidence is not None:
                _finite_number(source_confidence, f"{label}.provenance[{p_index}].confidence")
                if not 0.0 <= source_confidence <= 1.0:
                    _fail(f"{label}.provenance[{p_index}].confidence must be between 0 and 1")
            update_time = source.get("update_time")
            if update_time is not None and (not isinstance(update_time, str) or not update_time.strip()):
                _fail(f"{label}.provenance[{p_index}].update_time must be a non-empty string when supplied")
        if kind == "building":
            height = feature.get("height")
            if not isinstance(height, dict):
                _fail(f"{label}.height is required; use method=unknown when unavailable")
            if height.get("method") not in HEIGHT_METHODS or height.get("confidence") not in HEIGHT_CONFIDENCE or height.get("review_state") not in REVIEW_STATES:
                _fail(f"{label}.height has an invalid method, confidence, or review_state")
            value = height.get("metres")
            if height["method"] == "unknown":
                if value is not None or height["confidence"] != "unknown":
                    _fail(f"{label}.unknown height must have null metres and unknown confidence")
            else:
                _finite_number(value, f"{label}.height.metres")
                if value <= 0:
                    _fail(f"{label}.height.metres must be positive")
                if not isinstance(height.get("method_version"), str) or not height["method_version"].strip():
                    _fail(f"{label}.height.method_version is required")
            if height["method"] in {"imagery_ml_estimate", "floor_count_estimate", "contextual_estimate"} and height["confidence"] in {"surveyed", "high"}:
                _fail(f"{label}.estimated height cannot claim surveyed/high confidence")
            if height["method"] == "imagery_ml_estimate":
                if height["confidence"] not in {"low", "unknown"}:
                    _fail(f"{label}.imagery_ml_estimate must use low or unknown confidence")
                if height["review_state"] != "unreviewed":
                    _fail(f"{label}.imagery_ml_estimate must remain unreviewed until independent validation")
    return {"feature_count": len(features), "unique_feature_count": len(seen), **{f"{k}_count": v for k, v in counts.items()}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    report = validate_dataset(json.loads(args.dataset.read_text(encoding="utf-8")))
    print(json.dumps({"valid": True, **report}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
