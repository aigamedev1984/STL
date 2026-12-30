"""Compile full-city road surfaces against the exact rendered citywide terrain facets.

Ground surfaces are split along the same terrain cell/facet boundaries used by the
runtime grid. Bridges, tunnels, and other non-ground grades remain in a separate
sidecar because they require independent deck/lining elevation sources.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
import struct
from pathlib import Path
from typing import Any, Iterable

from scripts.research.terrain_facet_conformance import (
    TerrainGrid,
    conform_triangle_with_coverage,
)
from scripts.research.validate_terrain_conformance import (
    normalize_float32_nodata,
    validate_conformed_triangles,
)
from scripts.research.build_road_surface_components import (
    RoadSurfaceComponentError,
    validate_road_surface_components,
)

SCHEMA_VERSION = "1.0.0"
CLEARANCE_M = 0.30
AREA_BALANCE_TOLERANCE_M2 = 1e-6
VERTICAL_TOLERANCE_M = 0.01


class CitywideRoadTerrainConformanceError(ValueError):
    """Raised when source frames, terrain coverage, or conformed assets are invalid."""


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideRoadTerrainConformanceError(f"cannot read {path}: {error}") from error
    if not isinstance(value, dict):
        raise CitywideRoadTerrainConformanceError(f"{path} must contain a JSON object")
    return value


def _iter_jsonl_gzip(path: Path) -> Iterable[dict[str, Any]]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                if line.strip():
                    value = json.loads(line)
                    if not isinstance(value, dict):
                        raise CitywideRoadTerrainConformanceError(
                            f"{path}:{line_number} is not a JSON object"
                        )
                    yield value
    except (OSError, EOFError, gzip.BadGzipFile, json.JSONDecodeError) as error:
        raise CitywideRoadTerrainConformanceError(f"cannot read {path}: {error}") from error


def _write_jsonl_gzip(path: Path, records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="\n") as stream:
                for record in records:
                    stream.write(_canonical(record).decode("utf-8") + "\n")
                    count += 1
    compressed_bytes = path.read_bytes()
    uncompressed = gzip.decompress(compressed_bytes)
    return {
        "path": path.name,
        "compression": "gzip",
        "record_count": count,
        "bytes": len(compressed_bytes),
        "sha256": _sha256(compressed_bytes),
        "uncompressed_bytes": len(uncompressed),
        "uncompressed_sha256": _sha256(uncompressed),
    }


def _load_terrain(terrain_dir: Path) -> tuple[TerrainGrid, dict[str, Any], str, str]:
    header_path = terrain_dir / "terrain-citywide.json"
    binary_path = terrain_dir / "terrain-citywide.bin.gz"
    header = _read_json(header_path)
    compressed = binary_path.read_bytes()
    compressed_hash = _sha256(compressed)
    if compressed_hash != header.get("data_gzip_sha256"):
        raise CitywideRoadTerrainConformanceError("citywide terrain compressed checksum mismatch")
    raw = gzip.decompress(compressed)
    if len(raw) != header.get("data_bytes") or _sha256(raw) != header.get("data_sha256"):
        raise CitywideRoadTerrainConformanceError("citywide terrain uncompressed checksum mismatch")
    width, height = int(header["width"]), int(header["height"])
    if len(raw) != width * height * 4:
        raise CitywideRoadTerrainConformanceError("citywide terrain Float32 byte count mismatch")
    values = struct.unpack(f"<{width * height}f", raw)
    elevations = normalize_float32_nodata(values)
    if sum(value is None for value in elevations) != int(header.get("no_data_count", -1)):
        raise CitywideRoadTerrainConformanceError("citywide terrain NoData count mismatch")
    crs = header.get("coordinate_reference", {})
    if crs.get("horizontal") != "EPSG:6344" or crs.get("horizontal_axis_order") != ["east", "north"]:
        raise CitywideRoadTerrainConformanceError("citywide terrain horizontal frame is not EPSG:6344 east/north")
    if crs.get("vertical") != "EPSG:5703" or crs.get("vertical_units") != "metres":
        raise CitywideRoadTerrainConformanceError("citywide terrain vertical frame is not NAVD88 metres")
    grid = TerrainGrid(
        width=width,
        height=height,
        origin_east=float(header["origin_east"]),
        origin_north=float(header["origin_north"]),
        spacing_east=float(header["spacing_east"]),
        spacing_north=float(header["spacing_north"]),
        elevations=elevations,
    )
    return grid, header, _sha256(header_path.read_bytes()), compressed_hash


def _validate_frame(road_ir_manifest: dict[str, Any], terrain_header: dict[str, Any]) -> dict[str, Any]:
    road_ref = road_ir_manifest.get("coordinate_reference", {})
    terrain_ref = terrain_header.get("coordinate_reference", {})
    frame = terrain_header.get("preview_frame", {})
    if road_ref.get("projected") != "EPSG:6344" or road_ref.get("axis_order") != ["east", "north"]:
        raise CitywideRoadTerrainConformanceError("road IR is not in EPSG:6344 east/north")
    if terrain_ref.get("horizontal") != "EPSG:6344" or terrain_ref.get("horizontal_axis_order") != ["east", "north"]:
        raise CitywideRoadTerrainConformanceError("terrain is not in EPSG:6344 east/north")
    road_anchor = road_ref.get("anchor_projected_m")
    terrain_anchor = [frame.get("anchor_easting"), frame.get("anchor_northing")]
    if not isinstance(road_anchor, list) or len(road_anchor) != 2 or any(value is None for value in terrain_anchor):
        raise CitywideRoadTerrainConformanceError("road or terrain numeric anchor is missing")
    delta = math.hypot(
        float(road_anchor[0]) - float(terrain_anchor[0]),
        float(road_anchor[1]) - float(terrain_anchor[1]),
    )
    if delta > 0.01:
        raise CitywideRoadTerrainConformanceError(f"road/terrain anchor delta {delta:.6f} m exceeds 0.01 m")
    road_transform = road_ref.get("transform", {})
    road_grid_hash = road_transform.get("grid_manifest_sha256")
    terrain_grid_hash = frame.get("anchor_transform_grid_manifest_sha256")
    if not road_grid_hash or road_grid_hash != terrain_grid_hash:
        raise CitywideRoadTerrainConformanceError("road and terrain NADCON5 grid manifests differ")
    return {
        "status": "passed",
        "anchor_delta_m": delta,
        "anchor_tolerance_m": 0.01,
        "anchor_projected_m": [float(road_anchor[0]), float(road_anchor[1])],
        "grid_manifest_sha256": road_grid_hash,
        "coordinate_operation": road_transform.get("operation"),
        "pyproj_version": road_transform.get("pyproj_version"),
        "proj_version": road_transform.get("proj_version"),
    }


def _triangle_xy(source_triangle: list[list[float]]) -> tuple[tuple[float, float], ...]:
    if len(source_triangle) < 3:
        raise CitywideRoadTerrainConformanceError("source surface triangle has fewer than three vertices")
    points = tuple((float(point[0]), float(point[1])) for point in source_triangle[:3])
    if any(not math.isfinite(value) for point in points for value in point):
        raise CitywideRoadTerrainConformanceError("source surface triangle contains non-finite coordinates")
    return points


def _conform_ground_surface(
    surface: dict[str, Any],
    terrain: TerrainGrid,
    clearance_m: float,
) -> tuple[dict[str, Any], dict[str, float | int]]:
    output_triangles: list[list[list[float]]] = []
    source_area = emitted_area = no_data_area = outside_area = balance_error = 0.0
    source_triangle_count = 0
    for source_triangle in surface.get("triangles", []):
        triangle_xy = _triangle_xy(source_triangle)
        triangles, coverage = conform_triangle_with_coverage(triangle_xy, terrain, clearance_m)
        source_triangle_count += 1
        source_area += coverage.source_area_m2
        emitted_area += coverage.emitted_area_m2
        no_data_area += coverage.no_data_area_m2
        outside_area += coverage.outside_grid_area_m2
        balance_error += coverage.area_balance_error_m2
        output_triangles.extend(
            [[list(point) for point in triangle] for triangle in triangles]
        )
    validation = validate_conformed_triangles(
        tuple(
            tuple(tuple(point) for point in triangle)
            for triangle in output_triangles
        ),
        terrain,
        clearance=clearance_m,
        vertical_tolerance_m=VERTICAL_TOLERANCE_M,
    )
    record = {
        "surface_id": surface["surface_id"],
        "tile_id": surface["tile_id"],
        "grade_group_key": surface["grade_group_key"],
        "grade_classification": "ground",
        "source_corridor_ids": surface["source_corridor_ids"],
        "status": "valid" if output_triangles else "omitted_by_terrain_coverage",
        "source_triangle_count": source_triangle_count,
        "emitted_triangle_count": len(output_triangles),
        "source_area_m2": source_area,
        "emitted_area_m2": emitted_area,
        "no_data_omitted_area_m2": no_data_area,
        "outside_grid_omitted_area_m2": outside_area,
        "area_balance_error_m2": balance_error,
        "triangles": output_triangles,
    }
    metrics = {
        "source_triangle_count": source_triangle_count,
        "emitted_triangle_count": len(output_triangles),
        "source_area_m2": source_area,
        "emitted_area_m2": emitted_area,
        "no_data_omitted_area_m2": no_data_area,
        "outside_grid_omitted_area_m2": outside_area,
        "area_balance_error_m2": balance_error,
        "max_vertical_residual_m": validation.max_vertical_residual_m,
    }
    return record, metrics


def _separate_grade_surface(surface: dict[str, Any]) -> dict[str, Any]:
    triangles = [
        [list(point) for point in _triangle_xy(source_triangle)]
        for source_triangle in surface.get("triangles", [])
    ]
    return {
        "surface_id": surface["surface_id"],
        "tile_id": surface["tile_id"],
        "grade_group_key": surface["grade_group_key"],
        "grade_classification": surface["grade_classification"],
        "source_corridor_ids": surface["source_corridor_ids"],
        "status": "separate_grade_elevation_pending",
        "source_triangle_count": len(triangles),
        "triangles_xy": triangles,
        "elevation_policy": "do_not_drape_to_ground; require a separate deck, tunnel, or grade-specific elevation source",
    }


def build_citywide_terrain_conformed_road_surfaces(
    road_surface_dir: Path,
    road_ir_dir: Path,
    terrain_dir: Path,
    output_dir: Path,
    *,
    source_run_id: int,
    clearance_m: float = CLEARANCE_M,
) -> dict[str, Any]:
    if source_run_id <= 0 or not math.isfinite(clearance_m) or clearance_m < 0:
        raise CitywideRoadTerrainConformanceError("source run ID and clearance are invalid")
    road_surface_dir = road_surface_dir.resolve()
    road_ir_dir = road_ir_dir.resolve()
    terrain_dir = terrain_dir.resolve()
    output_dir = output_dir.resolve()
    try:
        surface_validation = validate_road_surface_components(road_surface_dir)
    except RoadSurfaceComponentError as error:
        raise CitywideRoadTerrainConformanceError(f"source road surfaces failed validation: {error}") from error
    surface_manifest = _read_json(road_surface_dir / "manifest.json")
    road_ir_manifest = _read_json(road_ir_dir / "manifest.json")
    if surface_manifest.get("source", {}).get("ir_manifest_sha256") != road_ir_manifest.get("manifest_sha256"):
        raise CitywideRoadTerrainConformanceError("road surface package references a different road IR")
    terrain, terrain_header, terrain_header_hash, terrain_binary_hash = _load_terrain(terrain_dir)
    frame_validation = _validate_frame(road_ir_manifest, terrain_header)

    ground_records: list[dict[str, Any]] = []
    separate_records: list[dict[str, Any]] = []
    totals = {
        "source_triangle_count": 0,
        "emitted_triangle_count": 0,
        "source_area_m2": 0.0,
        "emitted_area_m2": 0.0,
        "no_data_omitted_area_m2": 0.0,
        "outside_grid_omitted_area_m2": 0.0,
        "area_balance_error_m2": 0.0,
        "max_vertical_residual_m": 0.0,
    }
    source_surface_count = 0
    for surface in _iter_jsonl_gzip(road_surface_dir / surface_manifest["assets"]["surfaces"]["path"]):
        source_surface_count += 1
        if surface.get("status") != "valid":
            raise CitywideRoadTerrainConformanceError("source road surface is not valid")
        grade = surface.get("grade_classification")
        if grade == "ground":
            record, metrics = _conform_ground_surface(surface, terrain, clearance_m)
            ground_records.append(record)
            for key in totals:
                totals[key] += float(metrics[key])
        else:
            separate_records.append(_separate_grade_surface(surface))

    output_dir.mkdir(parents=True, exist_ok=True)
    ground_asset = _write_jsonl_gzip(output_dir / "ground-surfaces.jsonl.gz", ground_records)
    separate_asset = _write_jsonl_gzip(output_dir / "separate-grade-surfaces.jsonl.gz", separate_records)
    coverage_omission = totals["no_data_omitted_area_m2"] + totals["outside_grid_omitted_area_m2"]
    coverage_tolerance = max(1e-6, totals["source_area_m2"] * 1e-9)
    manifest = {
        "type": "STLCitywideTerrainConformedRoadSurfaceResearchPackage",
        "schema_version": SCHEMA_VERSION,
        "compiler": "scripts/research/build_citywide_terrain_conformed_road_surfaces.py",
        "status": "passed",
        "source": {
            "provider": "OpenStreetMap contributors",
            "license": "ODbL-1.0",
            "source_run_id": int(source_run_id),
            "road_surface_manifest_sha256": surface_manifest["manifest_sha256"],
            "road_ir_manifest_sha256": road_ir_manifest["manifest_sha256"],
            "terrain_header_sha256": terrain_header_hash,
            "terrain_binary_gzip_sha256": terrain_binary_hash,
            "terrain_binary_sha256": terrain_header["data_sha256"],
        },
        "coordinate_frame_validation": frame_validation,
        "terrain": {
            "horizontal_crs": "EPSG:6344",
            "vertical_crs": "EPSG:5703",
            "width": terrain.width,
            "height": terrain.height,
            "spacing_east_m": terrain.spacing_east,
            "spacing_north_m": terrain.spacing_north,
            "no_data_vertex_count": sum(value is None for value in terrain.elevations),
            "cell_policy": "omit both facets of any cell containing one or more NoData corner vertices",
        },
        "parameters": {
            "clearance_m": float(clearance_m),
            "vertical_tolerance_m": VERTICAL_TOLERANCE_M,
            "area_balance_tolerance_m2": AREA_BALANCE_TOLERANCE_M2,
            "facet_policy": "split every ground source triangle against exact runtime terrain cell facets before assigning height",
        },
        "summary": {
            "source_surface_count": source_surface_count,
            "ground_surface_count": len(ground_records),
            "separate_grade_surface_count": len(separate_records),
            "source_ground_triangle_count": int(totals["source_triangle_count"]),
            "emitted_ground_triangle_count": int(totals["emitted_triangle_count"]),
            "source_ground_area_m2": totals["source_area_m2"],
            "emitted_ground_area_m2": totals["emitted_area_m2"],
            "no_data_omitted_area_m2": totals["no_data_omitted_area_m2"],
            "outside_grid_omitted_area_m2": totals["outside_grid_omitted_area_m2"],
            "area_balance_error_m2": totals["area_balance_error_m2"],
            "ground_coverage_complete": coverage_omission <= coverage_tolerance,
            "max_vertical_residual_m": totals["max_vertical_residual_m"],
            "source_surface_validation": surface_validation["status"],
        },
        "assets": {
            "ground_surfaces": ground_asset,
            "separate_grade_surfaces": separate_asset,
        },
    }
    manifest["manifest_sha256"] = _sha256(_canonical(manifest) + b"\n")
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return {"status": "passed", "manifest": manifest}


def validate_citywide_terrain_conformed_road_surfaces(
    output_dir: Path,
    terrain_dir: Path,
) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    terrain, _, terrain_header_hash, terrain_binary_hash = _load_terrain(terrain_dir)
    manifest = _read_json(output_dir / "manifest.json")
    if manifest.get("type") != "STLCitywideTerrainConformedRoadSurfaceResearchPackage" or manifest.get("schema_version") != SCHEMA_VERSION:
        raise CitywideRoadTerrainConformanceError("unsupported terrain-conformed road package")
    expected_hash = manifest.pop("manifest_sha256", None)
    if not isinstance(expected_hash, str) or _sha256(_canonical(manifest) + b"\n") != expected_hash:
        raise CitywideRoadTerrainConformanceError("terrain-conformed road manifest checksum mismatch")
    if manifest.get("source", {}).get("terrain_header_sha256") != terrain_header_hash or manifest.get("source", {}).get("terrain_binary_gzip_sha256") != terrain_binary_hash:
        raise CitywideRoadTerrainConformanceError("terrain-conformed road package references a different terrain grid")
    ground_asset = manifest["assets"]["ground_surfaces"]
    separate_asset = manifest["assets"]["separate_grade_surfaces"]
    for descriptor in (ground_asset, separate_asset):
        path = output_dir / descriptor["path"]
        compressed = path.read_bytes()
        if len(compressed) != descriptor["bytes"] or _sha256(compressed) != descriptor["sha256"]:
            raise CitywideRoadTerrainConformanceError("terrain-conformed road compressed asset checksum mismatch")
        raw = gzip.decompress(compressed)
        if len(raw) != descriptor["uncompressed_bytes"] or _sha256(raw) != descriptor["uncompressed_sha256"]:
            raise CitywideRoadTerrainConformanceError("terrain-conformed road uncompressed asset checksum mismatch")
    ground_records = list(_iter_jsonl_gzip(output_dir / ground_asset["path"]))
    separate_records = list(_iter_jsonl_gzip(output_dir / separate_asset["path"]))
    max_residual = 0.0
    source_triangle_count = emitted_triangle_count = 0
    source_area = emitted_area = no_data_area = outside_area = balance_error = 0.0
    for record in ground_records:
        if record.get("grade_classification") != "ground":
            raise CitywideRoadTerrainConformanceError("non-ground grade found in ground asset")
        triangles = tuple(
            tuple(tuple(point) for point in triangle)
            for triangle in record.get("triangles", [])
        )
        if record.get("emitted_triangle_count") != len(triangles):
            raise CitywideRoadTerrainConformanceError("ground surface emitted triangle count mismatch")
        if (record.get("status") == "valid") != bool(triangles):
            raise CitywideRoadTerrainConformanceError("ground surface status does not match emitted geometry")
        report = validate_conformed_triangles(
            triangles, terrain,
            clearance=float(manifest["parameters"]["clearance_m"]),
            vertical_tolerance_m=float(manifest["parameters"]["vertical_tolerance_m"]),
        )
        max_residual = max(max_residual, report.max_vertical_residual_m)
        source_triangle_count += int(record["source_triangle_count"])
        emitted_triangle_count += report.triangle_count
        source_area += float(record["source_area_m2"])
        emitted_area += float(record["emitted_area_m2"])
        no_data_area += float(record["no_data_omitted_area_m2"])
        outside_area += float(record["outside_grid_omitted_area_m2"])
        balance_error += float(record["area_balance_error_m2"])
    for record in separate_records:
        if record.get("grade_classification") == "ground" or "triangles" in record:
            raise CitywideRoadTerrainConformanceError("separate-grade asset contains ground elevations")
        if record.get("status") != "separate_grade_elevation_pending":
            raise CitywideRoadTerrainConformanceError("separate-grade elevation policy is missing")
    summary = manifest["summary"]
    if summary["ground_surface_count"] != len(ground_records) or summary["separate_grade_surface_count"] != len(separate_records):
        raise CitywideRoadTerrainConformanceError("terrain-conformed road surface counts mismatch")
    if summary["source_surface_count"] != len(ground_records) + len(separate_records):
        raise CitywideRoadTerrainConformanceError("terrain-conformed source surface count mismatch")
    expected_values = {
        "source_ground_triangle_count": source_triangle_count,
        "emitted_ground_triangle_count": emitted_triangle_count,
        "source_ground_area_m2": source_area,
        "emitted_ground_area_m2": emitted_area,
        "no_data_omitted_area_m2": no_data_area,
        "outside_grid_omitted_area_m2": outside_area,
        "area_balance_error_m2": balance_error,
    }
    for key, actual in expected_values.items():
        expected = summary[key]
        if isinstance(actual, int):
            if expected != actual:
                raise CitywideRoadTerrainConformanceError(f"terrain-conformed {key} mismatch")
        elif abs(float(expected) - actual) > max(1e-6, abs(actual) * 1e-9):
            raise CitywideRoadTerrainConformanceError(f"terrain-conformed {key} mismatch")
    if abs(max_residual - summary["max_vertical_residual_m"]) > 1e-9:
        raise CitywideRoadTerrainConformanceError("terrain-conformed vertical residual summary mismatch")
    if balance_error > AREA_BALANCE_TOLERANCE_M2:
        raise CitywideRoadTerrainConformanceError("terrain-conformed road area accounting failed")
    coverage_tolerance = max(1e-6, source_area * 1e-9)
    expected_coverage_complete = no_data_area + outside_area <= coverage_tolerance
    if summary["ground_coverage_complete"] is not expected_coverage_complete:
        raise CitywideRoadTerrainConformanceError("terrain-conformed ground coverage flag mismatch")
    return {"status": "passed", "summary": summary}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--road-surface-dir", type=Path, required=True)
    parser.add_argument("--road-ir-dir", type=Path, required=True)
    parser.add_argument("--terrain-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--source-run-id", type=int, required=True)
    parser.add_argument("--clearance-m", type=float, default=CLEARANCE_M)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.validate_only:
        result = validate_citywide_terrain_conformed_road_surfaces(args.output_dir, args.terrain_dir)
    else:
        result = build_citywide_terrain_conformed_road_surfaces(
            args.road_surface_dir, args.road_ir_dir, args.terrain_dir, args.output_dir,
            source_run_id=args.source_run_id, clearance_m=args.clearance_m,
        )
        validation = validate_citywide_terrain_conformed_road_surfaces(args.output_dir, args.terrain_dir)
        print(json.dumps(validation, sort_keys=True, indent=2))
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
