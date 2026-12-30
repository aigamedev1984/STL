#!/usr/bin/env python3
"""Verify the road IR anchor against the exact pinned transform used by terrain builds.

This numeric frame audit is intentionally independent of the USGS raster service:
terrain anchor projection happens before DEM acquisition, so a temporary DEM
service outage must not block deterministic coordinate-frame verification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import pyproj

from scripts.world.build_preview_terrain import ANCHOR
from scripts.world.coordinate_transform import build_transform

DEFAULT_TOLERANCE_M = 0.01


class RoadTerrainAnchorError(ValueError):
    """Raised when road and terrain anchor transformation evidence disagrees."""


def validate_road_terrain_anchor_transform(
    road_document: dict[str, Any],
    grid_dir: Path,
    *,
    tolerance_m: float = DEFAULT_TOLERANCE_M,
) -> dict[str, Any]:
    if not math.isfinite(tolerance_m) or tolerance_m < 0:
        raise RoadTerrainAnchorError("anchor tolerance must be finite and non-negative")
    coordinate_reference = road_document.get("coordinate_reference") or {}
    road_anchor = coordinate_reference.get("anchor_projected_m")
    if not isinstance(road_anchor, list) or len(road_anchor) != 2 or not all(
        isinstance(value, (int, float)) and math.isfinite(value) for value in road_anchor
    ):
        raise RoadTerrainAnchorError("road IR must contain two finite projected anchor coordinates")
    road_transform = coordinate_reference.get("transform") or {}
    if road_transform.get("mode") != "pinned_nadcon5_shared_coordinate_operation":
        raise RoadTerrainAnchorError("road IR was not built with the pinned shared NADCON5 operation")

    try:
        transformer, _ = build_transform("OGC:CRS84", grid_dir=str(grid_dir))
        terrain_anchor = transformer.transform(ANCHOR["longitude"], ANCHOR["latitude"], errcheck=True)
    except Exception as error:
        raise RoadTerrainAnchorError(f"unable to reconstruct the pinned terrain anchor operation: {error}") from error
    if len(terrain_anchor) != 2 or not all(math.isfinite(value) for value in terrain_anchor):
        raise RoadTerrainAnchorError("reconstructed terrain anchor is non-finite")

    delta_east = float(road_anchor[0]) - float(terrain_anchor[0])
    delta_north = float(road_anchor[1]) - float(terrain_anchor[1])
    delta = math.hypot(delta_east, delta_north)
    if delta > tolerance_m:
        raise RoadTerrainAnchorError(
            f"road IR and terrain anchor differ by {delta:.6f} m (tolerance {tolerance_m:.6f} m)"
        )

    grid_manifest = Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json"
    expected_grid_sha = hashlib.sha256(grid_manifest.read_bytes()).hexdigest()
    comparisons = {
        "operation": (road_transform.get("operation"), transformer.description),
        "grid_manifest_sha256": (road_transform.get("grid_manifest_sha256"), expected_grid_sha),
        "pyproj_version": (road_transform.get("pyproj_version"), pyproj.__version__),
        "proj_version": (road_transform.get("proj_version"), pyproj.proj_version_str),
    }
    mismatches = [name for name, (road_value, expected_value) in comparisons.items() if road_value != expected_value]
    if mismatches:
        raise RoadTerrainAnchorError("road IR transform provenance differs from terrain build environment: " + ", ".join(mismatches))

    accuracy = transformer.accuracy
    return {
        "status": "passed",
        "anchor_evidence": "numeric_reconstruction_using_terrain_build_transform",
        "anchor_projected_m": [float(terrain_anchor[0]), float(terrain_anchor[1])],
        "road_anchor_projected_m": [float(road_anchor[0]), float(road_anchor[1])],
        "anchor_delta_m": delta,
        "anchor_tolerance_m": tolerance_m,
        "coordinate_operation": transformer.description,
        "operation_accuracy_m": None if accuracy is None or accuracy < 0 else float(accuracy),
        "grid_manifest_sha256": expected_grid_sha,
        "pyproj_version": pyproj.__version__,
        "proj_version": pyproj.proj_version_str,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--road-manifest", type=Path, required=True)
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    road_document = json.loads(args.road_manifest.read_text(encoding="utf-8"))
    report = validate_road_terrain_anchor_transform(road_document, args.grid_dir)
    payload = json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
