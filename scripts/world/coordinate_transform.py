#!/usr/bin/env python3
"""Evidence-gated source CRS to STL local-coordinate transformation.

This module is preprocessing-only. It deliberately does not implement vertical
datum conversion: source and origin vertical CRS identifiers must match.
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass
from typing import Any

import pyproj
from pyproj import CRS, Transformer
from pyproj.enums import TransformDirection

PROJECT_CRS = "EPSG:6344"
AXIS_ORDER = ("east", "north", "up")


class CoordinateTransformError(ValueError):
    """Raised when a coordinate transform cannot be performed safely."""


@dataclass(frozen=True)
class LocalOrigin:
    easting_m: float
    northing_m: float
    elevation_m: float
    horizontal_crs: str
    vertical_crs: str
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class TransformReport:
    source_crs: str
    target_crs: str
    axis_policy: str
    operation: str
    operation_accuracy_m: float | None
    pyproj_version: str
    proj_version: str
    vertical_operation: str


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise CoordinateTransformError(f"{label} must be a finite number")
    return float(value)


def origin_from_dataset(dataset: dict[str, Any]) -> LocalOrigin:
    origin = dataset.get("local_origin")
    if not isinstance(origin, dict) or origin.get("status") != "resolved":
        raise CoordinateTransformError("local origin must be resolved; guessed/unresolved origins are prohibited")
    if origin.get("anchor") != "Gateway Arch ground-level midpoint":
        raise CoordinateTransformError("local origin anchor does not match the approved anchor")
    if origin.get("horizontal_crs") != PROJECT_CRS:
        raise CoordinateTransformError("resolved local origin must declare horizontal_crs EPSG:6344")
    xy = origin.get("projected_easting_northing_m")
    if not isinstance(xy, list) or len(xy) != 2:
        raise CoordinateTransformError("resolved origin requires [easting, northing] metres")
    evidence = origin.get("evidence")
    if not isinstance(evidence, list) or not evidence or not all(isinstance(item, str) and item.strip() for item in evidence):
        raise CoordinateTransformError("resolved origin requires non-empty evidence references")
    vertical_crs = origin.get("vertical_crs")
    if not isinstance(vertical_crs, str) or not vertical_crs.strip():
        raise CoordinateTransformError("resolved origin requires an explicit vertical_crs identifier")
    return LocalOrigin(
        _finite(xy[0], "origin easting"),
        _finite(xy[1], "origin northing"),
        _finite(origin.get("elevation_m"), "origin elevation"),
        PROJECT_CRS,
        vertical_crs,
        tuple(evidence),
    )


def build_transform(source_crs: str) -> tuple[Transformer, CRS]:
    if not isinstance(source_crs, str) or not source_crs.strip():
        raise CoordinateTransformError("source_crs is required; implicit CRS assumptions are prohibited")
    try:
        source = CRS.from_user_input(source_crs)
        target = CRS.from_user_input(PROJECT_CRS)
        if not target.is_projected or not target.axis_info or any(axis.unit_name.lower() != "metre" for axis in target.axis_info[:2]):
            raise CoordinateTransformError("project CRS must be projected with metre axes")
        transformer = Transformer.from_crs(
            source, target, always_xy=True, allow_ballpark=False, only_best=True
        )
    except CoordinateTransformError:
        raise
    except Exception as exc:
        raise CoordinateTransformError(f"unable to construct CRS operation: {exc}") from exc
    if not transformer.description or "ballpark" in transformer.description.lower():
        raise CoordinateTransformError("selected coordinate operation is missing or ballpark-only")
    return transformer, source


def transform_to_local(
    x: float,
    y: float,
    z: float,
    *,
    source_crs: str,
    source_vertical_crs: str,
    origin: LocalOrigin,
) -> tuple[tuple[float, float, float], TransformReport]:
    """Transform x/y to EPSG:6344, then subtract an evidence-backed local origin.

    Geographic source coordinates are always supplied as longitude, latitude.
    z and origin elevation are not converted; their vertical CRS identifiers
    must match exactly.
    """
    if not isinstance(origin, LocalOrigin):
        raise CoordinateTransformError("an evidence-backed LocalOrigin is required")
    if origin.horizontal_crs != PROJECT_CRS:
        raise CoordinateTransformError("origin horizontal CRS must be EPSG:6344")
    if not isinstance(source_vertical_crs, str) or source_vertical_crs != origin.vertical_crs:
        raise CoordinateTransformError("source and origin vertical CRS must match; vertical conversion is not implemented")
    x_value, y_value, z_value = (_finite(x, "x"), _finite(y, "y"), _finite(z, "z"))
    transformer, source = build_transform(source_crs)
    try:
        east, north = transformer.transform(x_value, y_value, errcheck=True)
    except Exception as exc:
        raise CoordinateTransformError(f"horizontal coordinate transformation failed: {exc}") from exc
    east, north = _finite(east, "transformed easting"), _finite(north, "transformed northing")
    local = (east - origin.easting_m, north - origin.northing_m, z_value - origin.elevation_m)
    if not all(math.isfinite(value) for value in local):
        raise CoordinateTransformError("local coordinate result is non-finite")
    accuracy = transformer.accuracy
    report = TransformReport(
        source_crs=source.to_string(),
        target_crs=PROJECT_CRS,
        axis_policy="always_xy: geographic inputs are longitude, latitude; projected inputs follow easting, northing",
        operation=transformer.description,
        operation_accuracy_m=None if accuracy is None or accuracy < 0 else float(accuracy),
        pyproj_version=pyproj.__version__,
        proj_version=pyproj.proj_version_str,
        vertical_operation="none; exact source/origin vertical CRS match required",
    )
    return local, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, help="STL dataset JSON containing a resolved local_origin")
    parser.add_argument("--source-crs", required=True)
    parser.add_argument("--source-vertical-crs", required=True)
    parser.add_argument("--coordinate", nargs=3, type=float, required=True, metavar=("X", "Y", "Z"))
    args = parser.parse_args()
    with open(args.dataset, encoding="utf-8") as handle:
        dataset = json.load(handle)
    origin = origin_from_dataset(dataset)
    local, report = transform_to_local(*args.coordinate, source_crs=args.source_crs,
                                       source_vertical_crs=args.source_vertical_crs, origin=origin)
    print(json.dumps({"local_enu_m": local, "transform": asdict(report)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
