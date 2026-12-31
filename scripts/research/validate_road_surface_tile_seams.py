"""Audit shared boundaries between adjacent terrain-conformed road mesh tiles.

The audit compares the one-dimensional road-surface cross-section on each shared
500 m tile edge. It tolerates harmless floating-point subdivision differences,
but rejects missing coverage or vertical discontinuities.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Iterable

TILE_SIZE_M = 500.0
BOUNDARY_SNAP_M = 1e-4
HORIZONTAL_TOLERANCE_M = 0.01
VERTICAL_TOLERANCE_M = 0.01
MIN_EDGE_LENGTH_M = 0.001
HORIZONTAL_QUANTIZATION_M = 0.01
ELEVATION_QUANTIZATION_M = 0.001


class RoadSurfaceSeamError(ValueError):
    """Raised when adjacent road-surface tiles do not meet consistently."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RoadSurfaceSeamError(f"cannot read {path}: {error}") from error
    if not isinstance(value, dict):
        raise RoadSurfaceSeamError(f"{path} must contain a JSON object")
    return value


def _canonical_segment(
    u0: float,
    u1: float,
    z0: float,
    z1: float,
) -> tuple[float, float, float, float] | None:
    if not all(math.isfinite(value) for value in (u0, u1, z0, z1)):
        raise RoadSurfaceSeamError("tile boundary contains a non-finite edge")
    if abs(u1 - u0) < MIN_EDGE_LENGTH_M:
        return None
    if u0 > u1:
        u0, u1, z0, z1 = u1, u0, z1, z0
    return (
        round(u0 / HORIZONTAL_QUANTIZATION_M) * HORIZONTAL_QUANTIZATION_M,
        round(u1 / HORIZONTAL_QUANTIZATION_M) * HORIZONTAL_QUANTIZATION_M,
        round(z0 / ELEVATION_QUANTIZATION_M) * ELEVATION_QUANTIZATION_M,
        round(z1 / ELEVATION_QUANTIZATION_M) * ELEVATION_QUANTIZATION_M,
    )


def _height_at(segment: tuple[float, float, float, float], u: float) -> float:
    u0, u1, z0, z1 = segment
    if u1 <= u0:
        return z0
    fraction = min(1.0, max(0.0, (u - u0) / (u1 - u0)))
    return z0 + (z1 - z0) * fraction


def _unique_breakpoints(values: Iterable[float], tolerance: float) -> list[float]:
    ordered = sorted(values)
    unique: list[float] = []
    for value in ordered:
        if not unique or value - unique[-1] > tolerance:
            unique.append(value)
        else:
            unique[-1] = (unique[-1] + value) / 2.0
    return unique


def compare_boundary_segments(
    left_segments: Iterable[tuple[float, float, float, float]],
    right_segments: Iterable[tuple[float, float, float, float]],
    *,
    horizontal_tolerance_m: float = HORIZONTAL_TOLERANCE_M,
    vertical_tolerance_m: float = VERTICAL_TOLERANCE_M,
) -> dict:
    """Compare two boundary cross-sections independent of edge subdivision."""
    if (
        not math.isfinite(horizontal_tolerance_m)
        or horizontal_tolerance_m <= 0
        or not math.isfinite(vertical_tolerance_m)
        or vertical_tolerance_m <= 0
    ):
        raise RoadSurfaceSeamError("seam tolerances must be finite and positive")

    left = sorted({
        canonical for segment in left_segments
        if (canonical := _canonical_segment(*segment)) is not None
    })
    right = sorted({
        canonical for segment in right_segments
        if (canonical := _canonical_segment(*segment)) is not None
    })
    breakpoints = _unique_breakpoints(
        (value for segment in left + right for value in segment[:2]),
        horizontal_tolerance_m,
    )

    mismatch_count = 0
    unmatched_length = 0.0
    max_unmatched_interval = 0.0
    max_vertical_residual = 0.0
    compared_length = 0.0

    def active(
        segments: list[tuple[float, float, float, float]],
        midpoint: float,
    ) -> list[tuple[float, float, float, float]]:
        return [
            segment for segment in segments
            if segment[0] - horizontal_tolerance_m <= midpoint
            <= segment[1] + horizontal_tolerance_m
        ]

    for lower, upper in zip(breakpoints, breakpoints[1:]):
        interval_length = upper - lower
        if interval_length <= horizontal_tolerance_m:
            continue
        midpoint = (lower + upper) / 2.0
        left_active = active(left, midpoint)
        right_active = active(right, midpoint)
        if len(left_active) != len(right_active):
            mismatch_count += 1
            unmatched_length += interval_length
            max_unmatched_interval = max(max_unmatched_interval, interval_length)
            continue
        if not left_active:
            continue

        compared_length += interval_length
        left_profiles = sorted(
            ((segment, _height_at(segment, midpoint)) for segment in left_active),
            key=lambda item: item[1],
        )
        right_profiles = sorted(
            ((segment, _height_at(segment, midpoint)) for segment in right_active),
            key=lambda item: item[1],
        )

        for (left_segment, _), (right_segment, _) in zip(left_profiles, right_profiles):
            residual = max(
                abs(_height_at(left_segment, position) - _height_at(right_segment, position))
                for position in (lower, midpoint, upper)
            )
            max_vertical_residual = max(max_vertical_residual, residual)
            if residual > vertical_tolerance_m:
                mismatch_count += 1

    return {
        "status": "passed" if mismatch_count == 0 else "failed",
        "mismatch_interval_count": mismatch_count,
        "compared_boundary_length_m": compared_length,
        "unmatched_boundary_length_m": unmatched_length,
        "max_unmatched_interval_m": max_unmatched_interval,
        "max_vertical_residual_m": max_vertical_residual,
        "left_unique_edge_count": len(left),
        "right_unique_edge_count": len(right),
    }


def _append_edge(
    edges: dict[tuple[int, int, str], set[tuple[float, float, float, float]]],
    key: tuple[int, int, str],
    u0: float,
    u1: float,
    elevation0: float,
    elevation1: float,
) -> None:
    segment = _canonical_segment(u0, u1, elevation0, elevation1)
    if segment is not None:
        edges[key].add(segment)


def _extract_tile_boundary_edges(
    tile: dict,
    payload: dict,
    edges: dict[tuple[int, int, str], set[tuple[float, float, float, float]]],
) -> None:
    tile_x, tile_y = tile["tile_x"], tile["tile_y"]
    west, south, east, north = tile["bounds_local_m"]
    positions = payload.get("positions_east_up_minus_north")
    surfaces = payload.get("surfaces")
    if not isinstance(positions, list) or not isinstance(surfaces, list):
        raise RoadSurfaceSeamError(f"{tile['tile_id']} has invalid geometry payload arrays")
    if len(positions) != tile["vertex_count"] * 3:
        raise RoadSurfaceSeamError(f"{tile['tile_id']} vertex array length is inconsistent")

    for surface in surfaces:
        start = surface.get("start_vertex")
        count = surface.get("vertex_count")
        if (
            isinstance(start, bool) or not isinstance(start, int)
            or isinstance(count, bool) or not isinstance(count, int)
            or start < 0 or count <= 0 or count % 3
            or start + count > tile["vertex_count"]
        ):
            raise RoadSurfaceSeamError(f"{tile['tile_id']} has an invalid surface vertex range")
        for vertex in range(start, start + count, 3):
            points = []
            for offset in (vertex, vertex + 1, vertex + 2):
                base = offset * 3
                east_value, elevation, z_value = positions[base:base + 3]
                if not all(math.isfinite(value) for value in (east_value, elevation, z_value)):
                    raise RoadSurfaceSeamError(f"{tile['tile_id']} contains a non-finite vertex")
                points.append((east_value, -z_value, elevation))

            for first, second in zip(points, (points[1], points[2], points[0])):
                x0, n0, h0 = first
                x1, n1, h1 = second
                if abs(x0 - west) <= BOUNDARY_SNAP_M and abs(x1 - west) <= BOUNDARY_SNAP_M:
                    _append_edge(edges, (tile_x, tile_y, "W"), n0, n1, h0, h1)
                if abs(x0 - east) <= BOUNDARY_SNAP_M and abs(x1 - east) <= BOUNDARY_SNAP_M:
                    _append_edge(edges, (tile_x, tile_y, "E"), n0, n1, h0, h1)
                if abs(n0 - south) <= BOUNDARY_SNAP_M and abs(n1 - south) <= BOUNDARY_SNAP_M:
                    _append_edge(edges, (tile_x, tile_y, "S"), x0, x1, h0, h1)
                if abs(n0 - north) <= BOUNDARY_SNAP_M and abs(n1 - north) <= BOUNDARY_SNAP_M:
                    _append_edge(edges, (tile_x, tile_y, "N"), x0, x1, h0, h1)


def validate_road_surface_tile_seams(
    package_dir: Path,
    *,
    horizontal_tolerance_m: float = HORIZONTAL_TOLERANCE_M,
    vertical_tolerance_m: float = VERTICAL_TOLERANCE_M,
) -> dict:
    package_dir = package_dir.resolve()
    manifest = _read_json(package_dir / "manifest.json")
    index_path = package_dir / "road-surface-tile-index.json"
    try:
        index_bytes = index_path.read_bytes()
    except OSError as error:
        raise RoadSurfaceSeamError(f"cannot read road surface tile index: {error}") from error
    if _sha256(index_bytes) != manifest.get("index_sha256"):
        raise RoadSurfaceSeamError("road surface tile index checksum mismatch")
    index = json.loads(index_bytes)
    if (
        index.get("type") != "STLCitywideRoadSurfaceTileIndex"
        or index.get("schema_version") != "1.0.0"
        or index.get("tile_size_m") != TILE_SIZE_M
        or index.get("tiles") != manifest.get("tiles")
    ):
        raise RoadSurfaceSeamError("unsupported or inconsistent road surface tile index")

    tiles_by_coordinate: dict[tuple[int, int], dict] = {}
    edges: dict[tuple[int, int, str], set[tuple[float, float, float, float]]] = defaultdict(set)
    for tile in index["tiles"]:
        tile_x, tile_y = tile.get("tile_x"), tile.get("tile_y")
        if (
            isinstance(tile_x, bool) or not isinstance(tile_x, int)
            or isinstance(tile_y, bool) or not isinstance(tile_y, int)
            or tile.get("tile_id") != f"road-surfaces/{tile_x}/{tile_y}"
            or (tile_x, tile_y) in tiles_by_coordinate
        ):
            raise RoadSurfaceSeamError("tile index contains an invalid or duplicate coordinate")
        tiles_by_coordinate[(tile_x, tile_y)] = tile

        asset = tile.get("geometry_asset", {})
        filename = asset.get("file")
        if (
            not isinstance(filename, str) or not filename
            or Path(filename).is_absolute()
            or any(part in ("", ".", "..") for part in Path(filename).parts)
        ):
            raise RoadSurfaceSeamError(f"{tile['tile_id']} has an unsafe geometry asset path")
        try:
            compressed = (package_dir / filename).read_bytes()
        except OSError as error:
            raise RoadSurfaceSeamError(f"cannot read {tile['tile_id']} geometry: {error}") from error
        if len(compressed) != asset.get("bytes") or _sha256(compressed) != asset.get("sha256"):
            raise RoadSurfaceSeamError(f"{tile['tile_id']} compressed geometry checksum mismatch")
        try:
            raw = gzip.decompress(compressed)
        except (OSError, EOFError) as error:
            raise RoadSurfaceSeamError(f"{tile['tile_id']} geometry is not valid gzip") from error
        if (
            len(raw) != asset.get("uncompressed_bytes")
            or _sha256(raw) != asset.get("uncompressed_sha256")
        ):
            raise RoadSurfaceSeamError(f"{tile['tile_id']} decompressed geometry checksum mismatch")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            raise RoadSurfaceSeamError(f"{tile['tile_id']} geometry contains invalid JSON") from error
        if (
            payload.get("type") != "STLCitywideRoadSurfaceTile"
            or payload.get("schema_version") != "1.0.0"
            or payload.get("tile_id") != tile["tile_id"]
            or payload.get("tile_x") != tile_x
            or payload.get("tile_y") != tile_y
            or payload.get("triangle_count") != tile.get("triangle_count")
            or payload.get("vertex_count") != tile.get("vertex_count")
        ):
            raise RoadSurfaceSeamError(f"{tile['tile_id']} payload identity or counts are invalid")
        _extract_tile_boundary_edges(tile, payload, edges)

    comparisons = 0
    mismatches = []
    max_vertical_residual = 0.0
    max_unmatched_interval = 0.0
    unmatched_length = 0.0
    for (tile_x, tile_y), tile in sorted(tiles_by_coordinate.items()):
        for side, neighbor_coordinate, neighbor_side in (
            ("E", (tile_x + 1, tile_y), "W"),
            ("N", (tile_x, tile_y + 1), "S"),
        ):
            if neighbor_coordinate not in tiles_by_coordinate:
                continue
            comparisons += 1
            result = compare_boundary_segments(
                edges.get((tile_x, tile_y, side), set()),
                edges.get((*neighbor_coordinate, neighbor_side), set()),
                horizontal_tolerance_m=horizontal_tolerance_m,
                vertical_tolerance_m=vertical_tolerance_m,
            )
            max_vertical_residual = max(max_vertical_residual, result["max_vertical_residual_m"])
            max_unmatched_interval = max(max_unmatched_interval, result["max_unmatched_interval_m"])
            unmatched_length += result["unmatched_boundary_length_m"]
            if result["status"] != "passed":
                mismatches.append({
                    "tile_a": tile["tile_id"],
                    "side_a": side,
                    "tile_b": tiles_by_coordinate[neighbor_coordinate]["tile_id"],
                    "side_b": neighbor_side,
                    **result,
                })

    report = {
        "status": "passed" if not mismatches else "failed",
        "summary": {
            "tile_count": len(tiles_by_coordinate),
            "adjacent_tile_pair_count": comparisons,
            "boundary_side_count": len(edges),
            "unique_boundary_edge_count": sum(len(value) for value in edges.values()),
            "mismatched_tile_pair_count": len(mismatches),
            "max_vertical_residual_m": max_vertical_residual,
            "max_unmatched_interval_m": max_unmatched_interval,
            "unmatched_boundary_length_m": unmatched_length,
            "horizontal_tolerance_m": horizontal_tolerance_m,
            "vertical_tolerance_m": vertical_tolerance_m,
        },
        "mismatches": mismatches[:100],
    }
    if mismatches:
        raise RoadSurfaceSeamError(json.dumps(report, sort_keys=True))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-dir", type=Path, required=True)
    parser.add_argument("--horizontal-tolerance-m", type=float, default=HORIZONTAL_TOLERANCE_M)
    parser.add_argument("--vertical-tolerance-m", type=float, default=VERTICAL_TOLERANCE_M)
    args = parser.parse_args()
    report = validate_road_surface_tile_seams(
        args.package_dir,
        horizontal_tolerance_m=args.horizontal_tolerance_m,
        vertical_tolerance_m=args.vertical_tolerance_m,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
