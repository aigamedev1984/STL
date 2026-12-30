"""Package terrain-conformed ground road meshes into runtime-streamable 500 m tiles.

This stage preserves the research conformance output and creates a separate,
deterministic runtime package. Separate-grade road surfaces remain in a sidecar
and are never rendered at ground elevation.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = "1.0.0"
TILE_SIZE_M = 500.0
FRAME_STATUS = "temporary-simulation-frame-not-production-world-origin"


class RoadSurfaceTilePackageError(ValueError):
    """Raised when terrain-conformed road geometry cannot be safely tiled."""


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
        raise RoadSurfaceTilePackageError(f"cannot read {path}: {error}") from error
    if not isinstance(value, dict):
        raise RoadSurfaceTilePackageError(f"{path} must contain a JSON object")
    return value


def _verified_jsonl(path: Path, descriptor: dict[str, Any]) -> Iterable[dict[str, Any]]:
    compressed = path.read_bytes()
    if len(compressed) != descriptor.get("bytes") or _sha256(compressed) != descriptor.get("sha256"):
        raise RoadSurfaceTilePackageError(f"compressed source asset integrity mismatch: {path.name}")
    try:
        raw = gzip.decompress(compressed)
    except (OSError, EOFError) as error:
        raise RoadSurfaceTilePackageError(f"cannot decompress {path.name}: {error}") from error
    if len(raw) != descriptor.get("uncompressed_bytes") or _sha256(raw) != descriptor.get("uncompressed_sha256"):
        raise RoadSurfaceTilePackageError(f"uncompressed source asset integrity mismatch: {path.name}")
    count = 0
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise RoadSurfaceTilePackageError(f"{path.name}:{line_number} contains invalid JSON") from error
        if not isinstance(record, dict):
            raise RoadSurfaceTilePackageError(f"{path.name}:{line_number} is not an object")
        count += 1
        yield record
    if count != descriptor.get("record_count"):
        raise RoadSurfaceTilePackageError(f"record count mismatch in {path.name}")


def _write_gzip(path: Path, payload: bytes) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw_file:
        with gzip.GzipFile(fileobj=raw_file, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            stream.write(payload)
    compressed = path.read_bytes()
    return {
        "file": path.name,
        "compression": "gzip",
        "media_type": "application/gzip",
        "bytes": len(compressed),
        "sha256": _sha256(compressed),
        "uncompressed_bytes": len(payload),
        "uncompressed_sha256": _sha256(payload),
    }


def _tile_coordinates(tile_id: Any) -> tuple[int, int]:
    if not isinstance(tile_id, str) or tile_id.count(":") != 1:
        raise RoadSurfaceTilePackageError("surface tile ID must be '<integer>:<integer>'")
    west, south = tile_id.split(":")
    try:
        x, y = int(west), int(south)
    except ValueError as error:
        raise RoadSurfaceTilePackageError("surface tile ID contains non-integer coordinates") from error
    if str(x) != west or str(y) != south:
        raise RoadSurfaceTilePackageError("surface tile ID is not canonical")
    return x, y


def _surface_positions(record: dict[str, Any], bounds: list[float]) -> tuple[list[float], int]:
    triangles = record.get("triangles")
    if not isinstance(triangles, list) or not triangles:
        raise RoadSurfaceTilePackageError("ground surface has no conformed triangles")
    positions: list[float] = []
    for triangle in triangles:
        if not isinstance(triangle, list) or len(triangle) != 3:
            raise RoadSurfaceTilePackageError("conformed triangle must contain exactly three vertices")
        for point in triangle:
            if not isinstance(point, list) or len(point) != 3:
                raise RoadSurfaceTilePackageError("conformed vertex must be [east, north, elevation]")
            east, north, elevation = point
            if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                   for value in (east, north, elevation)):
                raise RoadSurfaceTilePackageError("conformed vertex contains non-finite coordinates")
            if east < bounds[0] - 1e-4 or east > bounds[2] + 1e-4 or north < bounds[1] - 1e-4 or north > bounds[3] + 1e-4:
                raise RoadSurfaceTilePackageError("conformed road vertex escapes its owning 500 m tile")
            # Three.js uses east=X, elevation=Y, and -north=Z.
            positions.extend((float(east), float(elevation), -float(north)))
    return positions, len(triangles)


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def build_citywide_road_surface_tile_package(
    conformance_dir: Path,
    output_dir: Path,
) -> dict[str, Any]:
    conformance_dir = conformance_dir.resolve()
    output_dir = output_dir.resolve()
    source = _read_json(conformance_dir / "manifest.json")
    if source.get("type") != "STLCitywideTerrainConformedRoadSurfaceResearchPackage" or source.get("status") != "passed":
        raise RoadSurfaceTilePackageError("source is not a validated terrain-conformed road package")
    expected_hash = source.get("manifest_sha256")
    source_without_hash = dict(source)
    source_without_hash.pop("manifest_sha256", None)
    if not isinstance(expected_hash, str) or _sha256(_canonical(source_without_hash) + b"\n") != expected_hash:
        raise RoadSurfaceTilePackageError("source conformance manifest checksum mismatch")
    if source.get("coordinate_frame_validation", {}).get("status") != "passed":
        raise RoadSurfaceTilePackageError("source road/terrain frame validation did not pass")
    anchor = source["coordinate_frame_validation"].get("anchor_projected_m")
    if not isinstance(anchor, list) or len(anchor) != 2 or any(not math.isfinite(float(v)) for v in anchor):
        raise RoadSurfaceTilePackageError("source projected anchor is invalid")
    assets = source.get("assets", {})
    ground_descriptor = assets.get("ground_surfaces")
    separate_descriptor = assets.get("separate_grade_surfaces")
    if not isinstance(ground_descriptor, dict) or not isinstance(separate_descriptor, dict):
        raise RoadSurfaceTilePackageError("source conformance asset descriptors are missing")

    separate_records = list(_verified_jsonl(conformance_dir / separate_descriptor["path"], separate_descriptor))
    if len(separate_records) != source["summary"]["separate_grade_surface_count"]:
        raise RoadSurfaceTilePackageError("separate-grade surface count differs from conformance summary")

    tiles: dict[tuple[int, int], dict[str, Any]] = {}
    source_surface_count = 0
    source_corridor_ids: set[str] = set()
    omitted_records: list[dict[str, Any]] = []
    omitted_corridor_ids: set[str] = set()
    omitted_ground_area_m2 = 0.0
    total_triangle_count = 0
    for record in _verified_jsonl(conformance_dir / ground_descriptor["path"], ground_descriptor):
        source_surface_count += 1
        if record.get("grade_classification") != "ground":
            raise RoadSurfaceTilePackageError("ground asset contains a non-ground surface")
        corridor_refs = record.get("source_corridor_ids")
        if not isinstance(corridor_refs, list) or not corridor_refs or any(
            not isinstance(value, str) or not value for value in corridor_refs
        ):
            raise RoadSurfaceTilePackageError("ground surface source corridor mapping is missing or invalid")
        status = record.get("status")
        if status == "omitted_by_terrain_coverage":
            triangles = record.get("triangles")
            if triangles not in ([], None) or record.get("emitted_triangle_count") != 0:
                raise RoadSurfaceTilePackageError("terrain-omitted surface unexpectedly contains emitted geometry")
            source_area = record.get("source_area_m2")
            no_data_area = record.get("no_data_omitted_area_m2", 0.0)
            outside_area = record.get("outside_grid_omitted_area_m2", 0.0)
            if (
                isinstance(source_area, bool) or not isinstance(source_area, (int, float))
                or not math.isfinite(source_area) or source_area < 0
                or any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not math.isfinite(value) or value < 0 for value in (no_data_area, outside_area))
            ):
                raise RoadSurfaceTilePackageError("terrain-omitted surface has invalid area accounting")
            omitted_records.append({
                "surface_id": record.get("surface_id"),
                "tile_id": record.get("tile_id"),
                "grade_group_key": record.get("grade_group_key"),
                "grade_classification": "ground",
                "source_corridor_ids": corridor_refs,
                "status": status,
                "source_triangle_count": record.get("source_triangle_count"),
                "emitted_triangle_count": 0,
                "source_area_m2": float(source_area),
                "no_data_omitted_area_m2": float(no_data_area),
                "outside_grid_omitted_area_m2": float(outside_area),
                "omitted_area_m2": float(no_data_area + outside_area),
                "area_balance_error_m2": float(record.get("area_balance_error_m2", 0.0)),
            })
            omitted_corridor_ids.update(corridor_refs)
            omitted_ground_area_m2 += float(no_data_area + outside_area)
            continue
        if status != "valid":
            raise RoadSurfaceTilePackageError("ground asset contains an unsupported surface status")
        x, y = _tile_coordinates(record.get("tile_id"))
        key = (x, y)
        bounds = [x * TILE_SIZE_M, y * TILE_SIZE_M, (x + 1) * TILE_SIZE_M, (y + 1) * TILE_SIZE_M]
        tile = tiles.setdefault(key, {
            "tile_id": f"road-surfaces/{x}/{y}",
            "tile_x": x,
            "tile_y": y,
            "bounds_local_m": bounds,
            "positions": [],
            "surfaces": [],
            "triangle_count": 0,
        })
        positions, triangle_count = _surface_positions(record, bounds)
        if record.get("emitted_triangle_count") != triangle_count:
            raise RoadSurfaceTilePackageError("ground surface emitted triangle count differs from geometry")
        start_vertex = len(tile["positions"]) // 3
        tile["positions"].extend(positions)
        tile["surfaces"].append({
            "surface_id": record["surface_id"],
            "grade_group_key": record["grade_group_key"],
            "source_corridor_ids": corridor_refs,
            "start_vertex": start_vertex,
            "vertex_count": triangle_count * 3,
        })
        tile["triangle_count"] += triangle_count
        total_triangle_count += triangle_count
        source_corridor_ids.update(corridor_refs)

    if source_surface_count != source["summary"]["ground_surface_count"]:
        raise RoadSurfaceTilePackageError("ground surface count differs from conformance summary")
    if total_triangle_count != source["summary"]["emitted_ground_triangle_count"]:
        raise RoadSurfaceTilePackageError("ground triangle count differs from conformance summary")
    if not tiles:
        raise RoadSurfaceTilePackageError("no terrain-conformed ground road tiles were produced")

    output_dir.mkdir(parents=True, exist_ok=True)
    omitted_path = output_dir / "omitted-ground-surfaces.jsonl.gz"
    omitted_payload = b"".join(_canonical(record) + b"\n" for record in omitted_records)
    omitted_asset = _write_gzip(omitted_path, omitted_payload)
    omitted_asset["record_count"] = len(omitted_records)
    separate_path = output_dir / "separate-grade-surfaces.jsonl.gz"
    separate_bytes = (conformance_dir / separate_descriptor["path"]).read_bytes()
    separate_path.write_bytes(separate_bytes)
    separate_asset = {
        "file": separate_path.name,
        "compression": "gzip",
        "media_type": "application/gzip",
        "bytes": len(separate_bytes),
        "sha256": _sha256(separate_bytes),
        "uncompressed_bytes": separate_descriptor["uncompressed_bytes"],
        "uncompressed_sha256": separate_descriptor["uncompressed_sha256"],
        "record_count": len(separate_records),
    }
    entries = []
    total_vertices = 0
    max_tile_triangles = 0
    for key in sorted(tiles):
        tile = tiles[key]
        positions = tile.pop("positions")
        total_vertices += len(positions) // 3
        max_tile_triangles = max(max_tile_triangles, tile["triangle_count"])
        payload = {
            "type": "STLCitywideRoadSurfaceTile",
            "schema_version": SCHEMA_VERSION,
            "tile_id": tile["tile_id"],
            "tile_x": tile["tile_x"],
            "tile_y": tile["tile_y"],
            "tile_size_m": TILE_SIZE_M,
            "bounds_local_m": tile["bounds_local_m"],
            "preview_frame": {
                "status": FRAME_STATUS,
                "projected_crs": "EPSG:6344",
                "anchor_projected_m": [float(anchor[0]), float(anchor[1])],
            },
            "surface_count": len(tile["surfaces"]),
            "triangle_count": tile["triangle_count"],
            "vertex_count": len(positions) // 3,
            "positions_east_up_minus_north": positions,
            "surfaces": tile["surfaces"],
        }
        raw = _canonical(payload) + b"\n"
        asset = _write_gzip(output_dir / f"tile-{tile['tile_x']}-{tile['tile_y']}.json.gz", raw)
        entries.append({
            "tile_id": tile["tile_id"],
            "tile_x": tile["tile_x"],
            "tile_y": tile["tile_y"],
            "bounds_local_m": tile["bounds_local_m"],
            "surface_count": len(tile["surfaces"]),
            "triangle_count": tile["triangle_count"],
            "vertex_count": len(positions) // 3,
            "geometry_asset": asset,
        })

    index = {
        "type": "STLCitywideRoadSurfaceTileIndex",
        "schema_version": SCHEMA_VERSION,
        "tile_size_m": TILE_SIZE_M,
        "coordinate_reference": {
            "projected": "EPSG:6344",
            "units": "metres",
            "axis_order": ["east", "north"],
            "vertical": "NAVD88 metres relative to the project anchor elevation",
        },
        "preview_frame": {"status": FRAME_STATUS, "anchor_projected_m": [float(anchor[0]), float(anchor[1])]},
        "source": {
            "provider": "OpenStreetMap contributors",
            "license": "ODbL-1.0",
            "conformance_manifest_sha256": expected_hash,
            "terrain_header_sha256": source["source"]["terrain_header_sha256"],
            "terrain_binary_gzip_sha256": source["source"]["terrain_binary_gzip_sha256"],
        },
        "summary": {
            "tile_count": len(entries),
            "surface_count": sum(len(tile["surfaces"]) for tile in tiles.values()),
            "source_ground_surface_count": source_surface_count,
            "omitted_ground_surface_count": len(omitted_records),
            "omitted_ground_source_corridor_count": len(omitted_corridor_ids),
            "omitted_ground_area_m2": omitted_ground_area_m2,
            "source_ground_area_m2": float(source["summary"]["source_ground_area_m2"]),
            "emitted_ground_area_m2": float(source["summary"]["emitted_ground_area_m2"]),
            "triangle_count": total_triangle_count,
            "vertex_count": total_vertices,
            "source_corridor_count": len(source_corridor_ids | omitted_corridor_ids),
            "rendered_source_corridor_count": len(source_corridor_ids),
            "max_tile_triangle_count": max_tile_triangles,
            "ground_coverage_complete": bool(source["summary"]["ground_coverage_complete"]),
            "outside_terrain_grid_omitted_area_m2": float(source["summary"]["outside_grid_omitted_area_m2"]),
        },
        "tiles": entries,
    }
    index_bytes = _canonical(index) + b"\n"
    index_path = output_dir / "road-surface-tile-index.json"
    index_path.write_bytes(index_bytes)
    manifest = dict(index)
    manifest["index_sha256"] = _sha256(index_bytes)
    manifest["source_conformance_manifest_sha256"] = expected_hash
    manifest["separate_grade_asset"] = separate_asset
    manifest["omitted_ground_asset"] = omitted_asset
    _write_json(output_dir / "manifest.json", manifest)
    return {"status": "passed", "summary": index["summary"], "index_sha256": manifest["index_sha256"]}


def validate_citywide_road_surface_tile_package(output_dir: Path) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    manifest = _read_json(output_dir / "manifest.json")
    if manifest.get("type") != "STLCitywideRoadSurfaceTileIndex" or manifest.get("schema_version") != SCHEMA_VERSION:
        raise RoadSurfaceTilePackageError("unsupported road surface tile package")
    index_path = output_dir / "road-surface-tile-index.json"
    index_bytes = index_path.read_bytes()
    if _sha256(index_bytes) != manifest.get("index_sha256"):
        raise RoadSurfaceTilePackageError("road surface tile index checksum mismatch")
    index = json.loads(index_bytes)
    for key in ("type", "schema_version", "tile_size_m", "coordinate_reference", "preview_frame", "source", "summary", "tiles"):
        if index.get(key) != manifest.get(key):
            raise RoadSurfaceTilePackageError(f"road surface manifest and index disagree on {key}")
    tile_ids: set[str] = set()
    corridor_ids: set[str] = set()
    total_triangles = total_vertices = total_surfaces = 0
    for entry in index["tiles"]:
        tile_id = entry["tile_id"]
        if tile_id in tile_ids:
            raise RoadSurfaceTilePackageError("duplicate road surface tile ID")
        tile_ids.add(tile_id)
        x, y = int(entry["tile_x"]), int(entry["tile_y"])
        bounds = [x * TILE_SIZE_M, y * TILE_SIZE_M, (x + 1) * TILE_SIZE_M, (y + 1) * TILE_SIZE_M]
        if tile_id != f"road-surfaces/{x}/{y}" or entry.get("bounds_local_m") != bounds:
            raise RoadSurfaceTilePackageError(f"tile index identity or bounds mismatch: {tile_id}")
        asset = entry["geometry_asset"]
        path = output_dir / asset["file"]
        compressed = path.read_bytes()
        if len(compressed) != asset["bytes"] or _sha256(compressed) != asset["sha256"]:
            raise RoadSurfaceTilePackageError(f"tile compressed checksum mismatch: {tile_id}")
        raw = gzip.decompress(compressed)
        if len(raw) != asset["uncompressed_bytes"] or _sha256(raw) != asset["uncompressed_sha256"]:
            raise RoadSurfaceTilePackageError(f"tile uncompressed checksum mismatch: {tile_id}")
        payload = json.loads(raw)
        if payload.get("type") != "STLCitywideRoadSurfaceTile" or payload.get("tile_id") != tile_id:
            raise RoadSurfaceTilePackageError(f"tile identity mismatch: {tile_id}")
        if payload.get("tile_size_m") != TILE_SIZE_M or payload.get("tile_x") != x or payload.get("tile_y") != y:
            raise RoadSurfaceTilePackageError(f"tile coordinate metadata mismatch: {tile_id}")
        if payload.get("bounds_local_m") != bounds:
            raise RoadSurfaceTilePackageError(f"tile bounds mismatch: {tile_id}")
        if (
            payload.get("preview_frame", {}).get("status") != index.get("preview_frame", {}).get("status")
            or payload.get("preview_frame", {}).get("anchor_projected_m") != index.get("preview_frame", {}).get("anchor_projected_m")
        ):
            raise RoadSurfaceTilePackageError(f"tile coordinate frame mismatch: {tile_id}")
        positions = payload.get("positions_east_up_minus_north")
        if not isinstance(positions, list) or len(positions) != entry["vertex_count"] * 3 or len(positions) % 9:
            raise RoadSurfaceTilePackageError(f"tile position count mismatch: {tile_id}")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in positions):
            raise RoadSurfaceTilePackageError(f"tile has non-finite positions: {tile_id}")
        for vertex in range(0, len(positions), 3):
            east, _, negative_north = positions[vertex:vertex + 3]
            north = -negative_north
            if east < bounds[0] - 1e-3 or east > bounds[2] + 1e-3 or north < bounds[1] - 1e-3 or north > bounds[3] + 1e-3:
                raise RoadSurfaceTilePackageError(f"tile vertex escapes tile bounds: {tile_id}")
        triangle_count = len(positions) // 9
        if triangle_count != entry["triangle_count"] or triangle_count != payload.get("triangle_count"):
            raise RoadSurfaceTilePackageError(f"tile triangle count mismatch: {tile_id}")
        if payload.get("vertex_count") != entry["vertex_count"] or payload.get("surface_count") != entry["surface_count"]:
            raise RoadSurfaceTilePackageError(f"tile aggregate count mismatch: {tile_id}")
        surfaces = payload.get("surfaces")
        if not isinstance(surfaces, list) or len(surfaces) != entry["surface_count"]:
            raise RoadSurfaceTilePackageError(f"tile surface metadata mismatch: {tile_id}")
        next_vertex = 0
        for surface in surfaces:
            start, count = surface.get("start_vertex"), surface.get("vertex_count")
            if not isinstance(start, int) or not isinstance(count, int) or start != next_vertex or count <= 0 or count % 3 or start + count > entry["vertex_count"]:
                raise RoadSurfaceTilePackageError(f"tile surface vertex range invalid: {tile_id}")
            if not isinstance(surface.get("source_corridor_ids"), list) or not surface["source_corridor_ids"]:
                raise RoadSurfaceTilePackageError(f"tile surface source mapping missing: {tile_id}")
            corridor_ids.update(surface["source_corridor_ids"])
            next_vertex += count
        if next_vertex != entry["vertex_count"]:
            raise RoadSurfaceTilePackageError(f"tile surface ranges do not cover vertices: {tile_id}")
        total_triangles += triangle_count
        total_vertices += len(positions) // 3
        total_surfaces += len(surfaces)
    summary = index["summary"]
    if total_triangles != summary["triangle_count"] or total_vertices != summary["vertex_count"] or total_surfaces != summary["surface_count"]:
        raise RoadSurfaceTilePackageError("road surface tile package aggregate accounting mismatch")
    if len(corridor_ids) != summary["rendered_source_corridor_count"]:
        raise RoadSurfaceTilePackageError("rendered road surface source corridor accounting mismatch")
    omitted = manifest.get("omitted_ground_asset")
    if not isinstance(omitted, dict) or not isinstance(omitted.get("file"), str):
        raise RoadSurfaceTilePackageError("omitted-ground sidecar descriptor is missing")
    omitted_path = output_dir / omitted["file"]
    omitted_bytes = omitted_path.read_bytes()
    if len(omitted_bytes) != omitted.get("bytes") or _sha256(omitted_bytes) != omitted.get("sha256"):
        raise RoadSurfaceTilePackageError("omitted-ground sidecar compressed checksum mismatch")
    omitted_raw = gzip.decompress(omitted_bytes)
    if len(omitted_raw) != omitted.get("uncompressed_bytes") or _sha256(omitted_raw) != omitted.get("uncompressed_sha256"):
        raise RoadSurfaceTilePackageError("omitted-ground sidecar uncompressed checksum mismatch")
    omitted_records = [json.loads(line) for line in omitted_raw.splitlines() if line.strip()]
    if len(omitted_records) != omitted.get("record_count"):
        raise RoadSurfaceTilePackageError("omitted-ground sidecar record count mismatch")
    omitted_corridor_ids: set[str] = set()
    omitted_area = 0.0
    for record in omitted_records:
        ids = record.get("source_corridor_ids")
        no_data_area = record.get("no_data_omitted_area_m2")
        outside_area = record.get("outside_grid_omitted_area_m2")
        if (
            record.get("grade_classification") != "ground"
            or record.get("status") != "omitted_by_terrain_coverage"
            or record.get("emitted_triangle_count") != 0
            or not isinstance(record.get("triangles", []), list)
            or record.get("triangles", []) not in ([], None)
            or not isinstance(ids, list) or not ids
            or any(not isinstance(value, str) or not value for value in ids)
            or any(isinstance(value, bool) or not isinstance(value, (int, float))
                   or not math.isfinite(value) or value < 0 for value in (no_data_area, outside_area))
        ):
            raise RoadSurfaceTilePackageError("omitted-ground sidecar contains invalid source accounting")
        omitted_corridor_ids.update(ids)
        omitted_area += float(no_data_area + outside_area)
    source_ground_area = summary.get("source_ground_area_m2")
    emitted_ground_area = summary.get("emitted_ground_area_m2")
    if (
        isinstance(source_ground_area, bool) or not isinstance(source_ground_area, (int, float))
        or not math.isfinite(source_ground_area) or source_ground_area <= 0
        or isinstance(emitted_ground_area, bool) or not isinstance(emitted_ground_area, (int, float))
        or not math.isfinite(emitted_ground_area) or emitted_ground_area < 0
        or abs(float(emitted_ground_area) + omitted_area - float(source_ground_area))
            > max(1e-6, float(source_ground_area) * 1e-8)
    ):
        raise RoadSurfaceTilePackageError("ground source/emitted/omitted area accounting mismatch")
    if (
        len(omitted_records) != summary.get("omitted_ground_surface_count")
        or len(omitted_corridor_ids) != summary.get("omitted_ground_source_corridor_count")
        or len(corridor_ids | omitted_corridor_ids) != summary.get("source_corridor_count")
        or abs(omitted_area - summary.get("omitted_ground_area_m2", math.inf)) > max(1e-6, omitted_area * 1e-9)
        or total_surfaces + len(omitted_records) != summary.get("source_ground_surface_count")
    ):
        raise RoadSurfaceTilePackageError("omitted-ground surface accounting mismatch")
    separate = manifest.get("separate_grade_asset")
    if not isinstance(separate, dict) or not isinstance(separate.get("file"), str):
        raise RoadSurfaceTilePackageError("separate-grade sidecar descriptor is missing")
    separate_path = output_dir / separate["file"]
    separate_bytes = separate_path.read_bytes()
    if len(separate_bytes) != separate.get("bytes") or _sha256(separate_bytes) != separate.get("sha256"):
        raise RoadSurfaceTilePackageError("separate-grade sidecar compressed checksum mismatch")
    separate_raw = gzip.decompress(separate_bytes)
    if len(separate_raw) != separate.get("uncompressed_bytes") or _sha256(separate_raw) != separate.get("uncompressed_sha256"):
        raise RoadSurfaceTilePackageError("separate-grade sidecar uncompressed checksum mismatch")
    if sum(1 for line in separate_raw.splitlines() if line.strip()) != separate.get("record_count"):
        raise RoadSurfaceTilePackageError("separate-grade sidecar record count mismatch")
    return {"status": "passed", "summary": summary}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conformance-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.validate_only:
        result = validate_citywide_road_surface_tile_package(args.output_dir)
    else:
        result = build_citywide_road_surface_tile_package(args.conformance_dir, args.output_dir)
        validation = validate_citywide_road_surface_tile_package(args.output_dir)
        print(json.dumps(validation, sort_keys=True, indent=2))
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
