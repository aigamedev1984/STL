#!/usr/bin/env python3
"""Evidence-gated source CRS to STL local-coordinate transformation."""
from __future__ import annotations

import argparse
import json
import math
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pyproj
from pyproj import CRS, Transformer

PROJECT_CRS = "EPSG:6344"
GEOMETRY_DEPTHS = {"Point": 0, "MultiPoint": 1, "LineString": 1, "MultiLineString": 2, "Polygon": 2, "MultiPolygon": 3}


class CoordinateTransformError(ValueError):
    """Raised when a coordinate transform cannot be performed safely."""


_CONFIGURED_PROJ_DATA_DIRS: set[str] = set()


def configure_proj_data_directory(path: str | Path | None = None) -> str | None:
    """Add a local, pinned PROJ grid directory and disable network grid access.

    If path is omitted, STL_PROJ_DATA_DIR is used. This keeps datum grids
    explicit and build-time controlled; the browser runtime never downloads
    projection grids.
    """
    configured = path if path is not None else os.environ.get("STL_PROJ_DATA_DIR")
    if configured is not None:
        directory = Path(configured).expanduser().resolve()
        if not directory.is_dir():
            raise CoordinateTransformError(f"PROJ data directory does not exist: {directory}")
        configured_path = str(directory)
        if configured_path not in _CONFIGURED_PROJ_DATA_DIRS:
            pyproj.datadir.append_data_dir(configured_path)
            _CONFIGURED_PROJ_DATA_DIRS.add(configured_path)
    else:
        configured_path = None
    pyproj.network.set_network_enabled(False)
    return configured_path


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


def _validate_origin(origin: LocalOrigin) -> None:
    if not isinstance(origin, LocalOrigin):
        raise CoordinateTransformError("an evidence-backed LocalOrigin is required")
    if origin.horizontal_crs != PROJECT_CRS:
        raise CoordinateTransformError("origin horizontal CRS must be EPSG:6344")
    _finite(origin.easting_m, "origin easting")
    _finite(origin.northing_m, "origin northing")
    _finite(origin.elevation_m, "origin elevation")
    if not isinstance(origin.vertical_crs, str) or not origin.vertical_crs.strip():
        raise CoordinateTransformError("origin vertical_crs is required")
    if not isinstance(origin.evidence, tuple) or not origin.evidence or not all(isinstance(v, str) and v.strip() for v in origin.evidence):
        raise CoordinateTransformError("origin requires non-empty evidence references")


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
    result = LocalOrigin(_finite(xy[0], "origin easting"), _finite(xy[1], "origin northing"),
                         _finite(origin.get("elevation_m"), "origin elevation"), PROJECT_CRS,
                         vertical_crs, tuple(evidence))
    _validate_origin(result)
    return result


def build_transform(source_crs: str) -> tuple[Transformer, CRS]:
    if not isinstance(source_crs, str) or not source_crs.strip():
        raise CoordinateTransformError("source_crs is required; implicit CRS assumptions are prohibited")
    try:
        source = CRS.from_user_input(source_crs)
        target = CRS.from_user_input(PROJECT_CRS)
        if not target.is_projected or not target.axis_info or any(axis.unit_name.lower() != "metre" for axis in target.axis_info[:2]):
            raise CoordinateTransformError("project CRS must be projected with metre axes")
        transformer = Transformer.from_crs(source, target, always_xy=True, allow_ballpark=False, only_best=True)
    except CoordinateTransformError:
        raise
    except Exception as exc:
        raise CoordinateTransformError(f"unable to construct CRS operation: {exc}") from exc
    if not transformer.description or "ballpark" in transformer.description.lower():
        raise CoordinateTransformError("selected coordinate operation is missing or ballpark-only")
    return transformer, source


def _check_vertical(source_vertical_crs: str, origin: LocalOrigin) -> None:
    if not isinstance(source_vertical_crs, str) or source_vertical_crs != origin.vertical_crs:
        raise CoordinateTransformError("source and origin vertical CRS must match; vertical conversion is not implemented")


def _report(transformer: Transformer, source: CRS) -> TransformReport:
    accuracy = transformer.accuracy
    return TransformReport(
        source_crs=source.to_string(), target_crs=PROJECT_CRS,
        axis_policy="always_xy: geographic inputs are longitude, latitude; projected inputs follow easting, northing",
        operation=transformer.description,
        operation_accuracy_m=None if accuracy is None or accuracy < 0 else float(accuracy),
        pyproj_version=pyproj.__version__, proj_version=pyproj.proj_version_str,
        vertical_operation="none; exact source/origin vertical CRS match required",
    )


def transform_to_local(
    x: float, y: float, z: float, *, source_crs: str, source_vertical_crs: str, origin: LocalOrigin
) -> tuple[tuple[float, float, float], TransformReport]:
    """Transform one x/y/z position; z is only offset, never vertically transformed."""
    _validate_origin(origin)
    _check_vertical(source_vertical_crs, origin)
    x_value, y_value, z_value = _finite(x, "x"), _finite(y, "y"), _finite(z, "z")
    transformer, source = build_transform(source_crs)
    try:
        east, north = transformer.transform(x_value, y_value, errcheck=True)
    except Exception as exc:
        raise CoordinateTransformError(f"horizontal coordinate transformation failed: {exc}") from exc
    east, north = _finite(east, "transformed easting"), _finite(north, "transformed northing")
    local = (east-origin.easting_m, north-origin.northing_m, z_value-origin.elevation_m)
    if not all(math.isfinite(value) for value in local):
        raise CoordinateTransformError("local coordinate result is non-finite")
    return local, _report(transformer, source)


def _flatten_positions(coords: Any, depth: int, output: list[tuple[float, float, float]], label: str) -> None:
    if depth == 0:
        if not isinstance(coords, (list, tuple)) or len(coords) != 3:
            raise CoordinateTransformError(f"{label} must be a 3D [x, y, z] position")
        output.append((_finite(coords[0], f"{label}.x"), _finite(coords[1], f"{label}.y"), _finite(coords[2], f"{label}.z")))
        return
    if not isinstance(coords, list) or not coords:
        raise CoordinateTransformError(f"{label} must be a non-empty coordinate array")
    for index, child in enumerate(coords):
        _flatten_positions(child, depth-1, output, f"{label}[{index}]")


def _rebuild_positions(coords: Any, depth: int, values: Any, cursor: list[int]) -> Any:
    if depth == 0:
        value = values[cursor[0]]
        cursor[0] += 1
        return [float(value[0]), float(value[1]), float(value[2])]
    return [_rebuild_positions(child, depth-1, values, cursor) for child in coords]


def transform_geometry(
    geometry: dict[str, Any], *, source_crs: str, source_vertical_crs: str, origin: LocalOrigin
) -> tuple[dict[str, Any], TransformReport]:
    """Vector-transform a GeoJSON-shaped 3D geometry into local [east,north,up] metres.

    The original geometry nesting and non-coordinate metadata are preserved. Vertical
    values are offset only after exact vertical CRS equality; no geoid operation occurs.
    """
    _validate_origin(origin)
    _check_vertical(source_vertical_crs, origin)
    if not isinstance(geometry, dict) or geometry.get("type") not in GEOMETRY_DEPTHS:
        raise CoordinateTransformError("geometry type is unsupported")
    depth = GEOMETRY_DEPTHS[geometry["type"]]
    positions: list[tuple[float, float, float]] = []
    _flatten_positions(geometry.get("coordinates"), depth, positions, "geometry.coordinates")
    transformer, source = build_transform(source_crs)
    try:
        east_values, north_values = transformer.transform(
            [position[0] for position in positions],
            [position[1] for position in positions],
            errcheck=True,
        )
    except Exception as exc:
        raise CoordinateTransformError(f"geometry horizontal transformation failed: {exc}") from exc
    converted = []
    for index, position in enumerate(positions):
        east = _finite(east_values[index], f"transformed[{index}].easting")
        north = _finite(north_values[index], f"transformed[{index}].northing")
        converted.append((east-origin.easting_m, north-origin.northing_m, position[2]-origin.elevation_m))
    if not all(math.isfinite(axis) for position in converted for axis in position):
        raise CoordinateTransformError("transformed geometry contains non-finite local coordinates")
    result = dict(geometry)
    result["coordinates"] = _rebuild_positions(geometry["coordinates"], depth, converted, [0])
    return result, _report(transformer, source)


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
