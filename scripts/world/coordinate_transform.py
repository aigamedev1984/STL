#!/usr/bin/env python3
"""Evidence-gated source CRS to STL local-coordinate transformation."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from dataclasses import asdict, dataclass
from typing import Any

import pyproj
from pyproj import CRS, Transformer
from pyproj.aoi import AreaOfInterest
from pyproj.transformer import TransformerGroup

PROJECT_CRS = "EPSG:6344"
PROJECT_AOI = AreaOfInterest(
    west_lon_degree=-90.33771567496971,
    south_lat_degree=38.51850425421473,
    east_lon_degree=-90.14946765520892,
    north_lat_degree=38.78779295866304,
)
GEOMETRY_DEPTHS = {"Point": 0, "MultiPoint": 1, "LineString": 1, "MultiLineString": 2, "Polygon": 2, "MultiPolygon": 3}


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
    grid_directory: str | None
    grid_manifest_sha256: str | None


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


_VERIFIED_GRID_DIRS: dict[str, str] = {}
_PINNED_GRID_MANIFEST = Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def configure_grid_directory(grid_dir: str | None) -> str | None:
    """Register a local PROJ grid directory only after pinned-manifest verification.

    Network access is disabled so a missing grid fails closed instead of being
    fetched or replaced implicitly.
    """
    pyproj.network.set_network_enabled(False)
    if grid_dir is None:
        return None
    if not isinstance(grid_dir, str) or not grid_dir.strip():
        raise CoordinateTransformError("grid_dir must be a non-empty directory path")
    directory = Path(grid_dir).expanduser().resolve()
    if not directory.is_dir():
        raise CoordinateTransformError(f"PROJ grid directory does not exist: {directory}")
    value = str(directory)
    if value in _VERIFIED_GRID_DIRS:
        return value
    try:
        manifest_bytes = _PINNED_GRID_MANIFEST.read_bytes()
        manifest = json.loads(manifest_bytes)
    except (OSError, json.JSONDecodeError) as exc:
        raise CoordinateTransformError(f"unable to read pinned NADCON5 manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise CoordinateTransformError("pinned NADCON5 manifest root must be an object")
    files = manifest.get("files")
    if manifest.get("schema_version") != "1.0.0" or manifest.get("target_crs") != PROJECT_CRS:
        raise CoordinateTransformError("pinned NADCON5 manifest schema or target CRS is invalid")
    if not isinstance(files, list) or len(files) != 4:
        raise CoordinateTransformError("pinned NADCON5 manifest must declare exactly four grids")
    if not all(isinstance(item, dict) for item in files):
        raise CoordinateTransformError("pinned NADCON5 manifest grid entries must be objects")
    if sum(item.get("bytes", 0) for item in files) != manifest.get("total_bytes"):
        raise CoordinateTransformError("pinned NADCON5 manifest byte total is inconsistent")
    for item in files:
        filename = item.get("filename")
        if not isinstance(filename, str) or Path(filename).name != filename:
            raise CoordinateTransformError(f"invalid pinned grid filename: {filename!r}")
        expected_size = item.get("bytes")
        expected_hash = item.get("sha256")
        if not isinstance(expected_size, int) or expected_size <= 0:
            raise CoordinateTransformError(f"invalid pinned grid size for {filename}")
        if not isinstance(expected_hash, str) or len(expected_hash) != 64 or any(
            character not in "0123456789abcdef" for character in expected_hash.lower()
        ):
            raise CoordinateTransformError(f"invalid pinned SHA-256 for {filename}")
        grid_path = directory / filename
        if not grid_path.is_file():
            raise CoordinateTransformError(f"required pinned PROJ grid is missing: {filename}")
        if grid_path.stat().st_size != expected_size:
            raise CoordinateTransformError(f"pinned PROJ grid size mismatch: {filename}")
        if _sha256_file(grid_path) != expected_hash:
            raise CoordinateTransformError(f"pinned PROJ grid SHA-256 mismatch: {filename}")
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    pyproj.datadir.append_data_dir(value)
    _VERIFIED_GRID_DIRS[value] = manifest_sha
    return value


def build_transform(source_crs: str, *, grid_dir: str | None = None) -> tuple[Transformer, CRS]:
    if not isinstance(source_crs, str) or not source_crs.strip():
        raise CoordinateTransformError("source_crs is required; implicit CRS assumptions are prohibited")
    configure_grid_directory(grid_dir)
    try:
        source = CRS.from_user_input(source_crs)
        target = CRS.from_user_input(PROJECT_CRS)
        if not target.is_projected or not target.axis_info or any(axis.unit_name.lower() != "metre" for axis in target.axis_info[:2]):
            raise CoordinateTransformError("project CRS must be projected with metre axes")
        group = TransformerGroup(
            source,
            target,
            always_xy=True,
            area_of_interest=PROJECT_AOI,
            allow_ballpark=False,
        )
        if not group.best_available:
            missing = sorted({
                grid.short_name
                for operation in group.unavailable_operations
                for grid in operation.grids
                if not grid.available
            })
            detail = f"; missing required grids: {', '.join(missing)}" if missing else ""
            raise CoordinateTransformError(
                f"best available non-ballpark operation is unavailable for {source.to_string()}{detail}"
            )
        if not group.transformers:
            raise CoordinateTransformError(f"no non-ballpark coordinate operation exists for {source.to_string()}")
        transformer = group.transformers[0]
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


def _report(transformer: Transformer, source: CRS, grid_dir: str | None = None) -> TransformReport:
    accuracy = transformer.accuracy
    return TransformReport(
        source_crs=source.to_string(), target_crs=PROJECT_CRS,
        axis_policy="always_xy: geographic inputs are longitude, latitude; projected inputs follow easting, northing",
        operation=transformer.description,
        operation_accuracy_m=None if accuracy is None or accuracy < 0 else float(accuracy),
        pyproj_version=pyproj.__version__, proj_version=pyproj.proj_version_str,
        vertical_operation="none; exact source/origin vertical CRS match required",
        grid_directory=configure_grid_directory(grid_dir),
        grid_manifest_sha256=_VERIFIED_GRID_DIRS.get(str(Path(grid_dir).expanduser().resolve())) if grid_dir else None,
    )


def transform_to_local(
    x: float, y: float, z: float, *, source_crs: str, source_vertical_crs: str, origin: LocalOrigin,
    grid_dir: str | None = None,
) -> tuple[tuple[float, float, float], TransformReport]:
    """Transform one x/y/z position; z is only offset, never vertically transformed."""
    _validate_origin(origin)
    _check_vertical(source_vertical_crs, origin)
    x_value, y_value, z_value = _finite(x, "x"), _finite(y, "y"), _finite(z, "z")
    transformer, source = build_transform(source_crs, grid_dir=grid_dir)
    try:
        east, north = transformer.transform(x_value, y_value, errcheck=True)
    except Exception as exc:
        raise CoordinateTransformError(f"horizontal coordinate transformation failed: {exc}") from exc
    east, north = _finite(east, "transformed easting"), _finite(north, "transformed northing")
    local = (east-origin.easting_m, north-origin.northing_m, z_value-origin.elevation_m)
    if not all(math.isfinite(value) for value in local):
        raise CoordinateTransformError("local coordinate result is non-finite")
    return local, _report(transformer, source, grid_dir)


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
    geometry: dict[str, Any], *, source_crs: str, source_vertical_crs: str, origin: LocalOrigin,
    grid_dir: str | None = None,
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
    transformer, source = build_transform(source_crs, grid_dir=grid_dir)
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
    return result, _report(transformer, source, grid_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, help="STL dataset JSON containing a resolved local_origin")
    parser.add_argument("--source-crs", required=True)
    parser.add_argument("--source-vertical-crs", required=True)
    parser.add_argument("--grid-dir", default=None, help="Local directory of checksum-verified PROJ datum grids")
    parser.add_argument("--coordinate", nargs=3, type=float, required=True, metavar=("X", "Y", "Z"))
    args = parser.parse_args()
    with open(args.dataset, encoding="utf-8") as handle:
        dataset = json.load(handle)
    origin = origin_from_dataset(dataset)
    local, report = transform_to_local(*args.coordinate, source_crs=args.source_crs,
                                       source_vertical_crs=args.source_vertical_crs, origin=origin,
                                       grid_dir=args.grid_dir)
    print(json.dumps({"local_enu_m": local, "transform": asdict(report)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
