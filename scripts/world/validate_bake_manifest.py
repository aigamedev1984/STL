#!/usr/bin/env python3
"""Validate reproducible STL world-bake manifests and optional output artifacts."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path, PurePosixPath
from typing import Any

SCHEMA_VERSION = "1.0.0"
PROJECT_CRS = "EPSG:6344"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class BakeManifestError(ValueError):
    """Raised when a bake manifest cannot be trusted as reproducible."""


def _fail(message: str) -> None:
    raise BakeManifestError(message)


def _canonical_bytes(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise BakeManifestError(f"build inputs must be canonical JSON data: {exc}") from exc


def build_id_for_inputs(inputs: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_bytes(inputs)).hexdigest()


def _digest(value: Any, label: str) -> str:
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        _fail(f"{label} must be a lowercase SHA-256 digest")
    return value


def _safe_path(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{label} must be a non-empty relative POSIX path")
    path = PurePosixPath(value)
    if path.is_absolute() or "\\" in value or any(part in {"", ".", ".."} for part in path.parts):
        _fail(f"{label} must not be absolute or contain traversal segments")
    return value


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        _fail(f"{label} must be a finite number")
    return float(value)


def _origin(origin: Any) -> None:
    if not isinstance(origin, dict) or origin.get("status") != "resolved":
        _fail("production bake requires a resolved evidence-backed local origin")
    if origin.get("anchor") != "Gateway Arch ground-level midpoint":
        _fail("origin anchor must be the approved Gateway Arch ground-level midpoint")
    if origin.get("horizontal_crs") != PROJECT_CRS:
        _fail("origin horizontal_crs must be EPSG:6344")
    if not isinstance(origin.get("vertical_crs"), str) or not origin["vertical_crs"].strip():
        _fail("origin vertical_crs is required")
    xy = origin.get("projected_easting_northing_m")
    if not isinstance(xy, list) or len(xy) != 2:
        _fail("origin requires projected easting/northing")
    _finite(xy[0], "origin easting")
    _finite(xy[1], "origin northing")
    _finite(origin.get("elevation_m"), "origin elevation")
    evidence = origin.get("evidence")
    if not isinstance(evidence, list) or not evidence or not all(isinstance(v, str) and v.strip() for v in evidence):
        _fail("origin requires non-empty evidence references")


def validate_bake_manifest(data: Any, output_root: Path | None = None) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("type") != "STLBakeManifest":
        _fail("root.type must be STLBakeManifest")
    if data.get("schema_version") != SCHEMA_VERSION:
        _fail(f"schema_version must equal {SCHEMA_VERSION}")
    inputs = data.get("build_inputs")
    if not isinstance(inputs, dict):
        _fail("build_inputs is required")
    if not isinstance(inputs.get("pipeline_version"), str) or not inputs["pipeline_version"].strip():
        _fail("build_inputs.pipeline_version is required")
    if inputs.get("world_schema_version") != "1.0.0":
        _fail("build_inputs.world_schema_version must equal 1.0.0")
    _digest(inputs.get("world_dataset_sha256"), "build_inputs.world_dataset_sha256")
    _origin(inputs.get("local_origin"))

    snapshots = inputs.get("source_snapshots")
    if not isinstance(snapshots, list) or not snapshots:
        _fail("build_inputs.source_snapshots must be a non-empty array")
    source_ids = []
    for i, source in enumerate(snapshots):
        if not isinstance(source, dict):
            _fail(f"source_snapshots[{i}] must be an object")
        for field in ("source_id", "release", "license"):
            if not isinstance(source.get(field), str) or not source[field].strip():
                _fail(f"source_snapshots[{i}].{field} is required")
        _digest(source.get("sha256"), f"source_snapshots[{i}].sha256")
        source_ids.append(source["source_id"])
    if len(source_ids) != len(set(source_ids)) or source_ids != sorted(source_ids):
        _fail("source_snapshots must have unique source_id values sorted lexicographically")

    operations = inputs.get("coordinate_operations")
    if not isinstance(operations, list) or not operations:
        _fail("build_inputs.coordinate_operations must be a non-empty array")
    operation_keys = []
    for i, operation in enumerate(operations):
        if not isinstance(operation, dict):
            _fail(f"coordinate_operations[{i}] must be an object")
        for field in ("source_crs", "target_crs", "operation", "pyproj_version", "proj_version", "vertical_operation"):
            if not isinstance(operation.get(field), str) or not operation[field].strip():
                _fail(f"coordinate_operations[{i}].{field} is required")
        if operation["target_crs"] != PROJECT_CRS:
            _fail(f"coordinate_operations[{i}] target_crs must be EPSG:6344")
        if "ballpark" in operation["operation"].lower():
            _fail(f"coordinate_operations[{i}] cannot use a ballpark operation")
        accuracy = operation.get("operation_accuracy_m")
        if accuracy is not None and _finite(accuracy, f"coordinate_operations[{i}].operation_accuracy_m") < 0:
            _fail("operation accuracy cannot be negative")
        operation_keys.append(operation["source_crs"])
    if len(operation_keys) != len(set(operation_keys)) or operation_keys != sorted(operation_keys):
        _fail("coordinate_operations must have unique source_crs values sorted lexicographically")

    tile_manifest = inputs.get("tile_manifest")
    if not isinstance(tile_manifest, dict):
        _fail("build_inputs.tile_manifest is required")
    _safe_path(tile_manifest.get("path"), "tile_manifest.path")
    _digest(tile_manifest.get("sha256"), "tile_manifest.sha256")
    if tile_manifest.get("schema_version") != "1.0.0":
        _fail("tile_manifest.schema_version must equal 1.0.0")
    spatial_index = inputs.get("spatial_index")
    if not isinstance(spatial_index, dict):
        _fail("build_inputs.spatial_index is required")
    _safe_path(spatial_index.get("path"), "spatial_index.path")
    _digest(spatial_index.get("sha256"), "spatial_index.sha256")
    if spatial_index.get("schema_version") != "1.0.0":
        _fail("spatial_index.schema_version must equal 1.0.0")
    settings = inputs.get("bake_settings")
    if not isinstance(settings, dict) or not settings:
        _fail("build_inputs.bake_settings must be a non-empty object")
    # Canonical serialization recursively rejects NaN, infinity, and non-JSON values.
    _canonical_bytes(inputs)
    expected_build_id = build_id_for_inputs(inputs)
    if _digest(data.get("build_id"), "build_id") != expected_build_id:
        _fail("build_id does not match canonical build_inputs")

    outputs = data.get("outputs")
    if not isinstance(outputs, list) or not outputs:
        _fail("outputs must be a non-empty array")
    paths = []
    total_bytes = 0
    root = output_root.resolve() if output_root is not None else None
    for i, output in enumerate(outputs):
        if not isinstance(output, dict):
            _fail(f"outputs[{i}] must be an object")
        path = _safe_path(output.get("path"), f"outputs[{i}].path")
        _digest(output.get("sha256"), f"outputs[{i}].sha256")
        size = output.get("byte_count")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            _fail(f"outputs[{i}].byte_count must be a non-negative integer")
        paths.append(path)
        total_bytes += size
        if root is not None:
            file = (root / path).resolve()
            try:
                file.relative_to(root)
            except ValueError:
                _fail(f"outputs[{i}].path escapes output_root")
            if not file.is_file():
                _fail(f"outputs[{i}] file does not exist: {path}")
            payload = file.read_bytes()
            if len(payload) != size or hashlib.sha256(payload).hexdigest() != output["sha256"]:
                _fail(f"outputs[{i}] size or SHA-256 does not match file bytes")
    if paths != sorted(paths) or len(paths) != len(set(paths)):
        _fail("outputs must have unique paths sorted lexicographically")
    return {"build_id": expected_build_id, "output_count": len(outputs), "total_output_bytes": total_bytes}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output-root", type=Path, help="optionally verify output files and checksums")
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text(encoding="utf-8"))
    report = validate_bake_manifest(data, output_root=args.output_root)
    print(json.dumps({"valid": True, **report}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
