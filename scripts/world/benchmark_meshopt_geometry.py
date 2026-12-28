#!/usr/bin/env python3
"""Benchmark EXT_meshopt_compression on the committed downtown GLB candidates.

This is an offline research tool. It never changes canonical JSON assets or the
browser runtime. It verifies compressed GLB structure, the required extension,
and preservation of stable feature/identity metadata, then compares complete
packages including the semantic sidecar.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any


class MeshoptBenchmarkError(ValueError):
    """Raised when the compressor or a candidate fails validation."""


def _run(command: list[str]) -> str:
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise MeshoptBenchmarkError(
            f"Required executable was not found: {command[0]}"
        ) from exc
    except subprocess.CalledProcessError as exc:
        raise MeshoptBenchmarkError(
            f"Command failed ({exc.returncode}): {' '.join(command)}\n"
            f"stdout:\n{exc.stdout}\nstderr:\n{exc.stderr}"
        ) from exc
    return (result.stdout + result.stderr).strip()


def _glb_document(path: Path) -> dict[str, Any]:
    payload = path.read_bytes()
    if len(payload) < 20 or payload[:4] != b"glTF":
        raise MeshoptBenchmarkError(f"{path} is not a GLB file")
    version, total = struct.unpack_from("<II", payload, 4)
    if version != 2 or total != len(payload):
        raise MeshoptBenchmarkError(f"{path} has an invalid GLB header")
    offset = 12
    document = None
    while offset + 8 <= len(payload):
        length, chunk_type = struct.unpack_from("<I4s", payload, offset)
        offset += 8
        end = offset + length
        if end > len(payload):
            raise MeshoptBenchmarkError(f"{path} has a truncated GLB chunk")
        if chunk_type == b"JSON":
            try:
                document = json.loads(payload[offset:end].decode("utf-8").rstrip(" "))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise MeshoptBenchmarkError(f"{path} has invalid GLB JSON: {exc}") from exc
        offset = end
    if offset != len(payload) or not isinstance(document, dict):
        raise MeshoptBenchmarkError(f"{path} has an invalid GLB chunk layout")
    return document


def _identity_map(document: dict[str, Any]) -> dict[str, tuple[str, str]]:
    result: dict[str, tuple[str, str]] = {}
    for node in document.get("nodes", []):
        extras = node.get("extras", {})
        feature_id = extras.get("feature_id")
        identity_id = extras.get("persistent_identity_id")
        entity_type = extras.get("entity_type")
        if not all(isinstance(value, str) and value for value in (feature_id, identity_id, entity_type)):
            raise MeshoptBenchmarkError("A GLB node is missing stable feature/identity metadata")
        if feature_id in result:
            raise MeshoptBenchmarkError(f"Duplicate feature ID in GLB: {feature_id}")
        result[feature_id] = (identity_id, entity_type)
    return result


def _validate_meshopt(path: Path, original_identities: dict[str, tuple[str, str]],
                       gltf_transform: str) -> dict[str, int]:
    document = _glb_document(path)
    used = document.get("extensionsUsed", [])
    required = document.get("extensionsRequired", [])
    if "EXT_meshopt_compression" not in used:
        raise MeshoptBenchmarkError(f"{path} does not declare EXT_meshopt_compression")
    if "EXT_meshopt_compression" not in required:
        raise MeshoptBenchmarkError(f"{path} must declare EXT_meshopt_compression as required")
    views = document.get("bufferViews", [])
    compressed_views = sum(
        isinstance(view.get("extensions", {}).get("EXT_meshopt_compression"), dict)
        for view in views
    )
    if compressed_views == 0:
        raise MeshoptBenchmarkError(f"{path} contains no meshopt-compressed buffer views")
    actual_identities = _identity_map(document)
    if actual_identities != original_identities:
        raise MeshoptBenchmarkError(f"{path} changed or dropped stable feature/identity metadata")
    _run([gltf_transform, "validate", str(path)])
    return {
        "node_count": len(document.get("nodes", [])),
        "buffer_view_count": len(views),
        "meshopt_buffer_view_count": compressed_views,
    }


def _position_quantization_bounds(document: dict[str, Any], bit_depths: tuple[int, ...]) -> dict[str, Any]:
    """Return conservative mesh-local rounding bounds for the POSITION quantizer.

    glTF Transform's default mesh quantization maps each mesh's largest local
    axis extent into [-1, 1]. For signed N-bit normalized positions, half a
    quantization step is extent / (4 * (2^(N-1)-1)) per axis. The Euclidean
    three-axis bound is sqrt(3) times that value. This is a mathematical upper
    bound, not a measurement of the actual decoded vertex error.
    """
    extents: list[float] = []
    for mesh in document.get("meshes", []):
        mesh_minimum = [math.inf, math.inf, math.inf]
        mesh_maximum = [-math.inf, -math.inf, -math.inf]
        for primitive in mesh.get("primitives", []):
            accessor_index = primitive.get("attributes", {}).get("POSITION")
            if not isinstance(accessor_index, int):
                raise MeshoptBenchmarkError("A mesh primitive is missing its POSITION accessor")
            accessors = document.get("accessors", [])
            if accessor_index < 0 or accessor_index >= len(accessors):
                raise MeshoptBenchmarkError("A POSITION accessor index is out of range")
            accessor = accessors[accessor_index]
            minimum, maximum = accessor.get("min"), accessor.get("max")
            if not (isinstance(minimum, list) and isinstance(maximum, list)
                    and len(minimum) == 3 and len(maximum) == 3):
                raise MeshoptBenchmarkError("A POSITION accessor is missing valid min/max bounds")
            for axis in range(3):
                mesh_minimum[axis] = min(mesh_minimum[axis], minimum[axis])
                mesh_maximum[axis] = max(mesh_maximum[axis], maximum[axis])
        mesh_extent = max(mesh_maximum[axis] - mesh_minimum[axis] for axis in range(3))
        if math.isfinite(mesh_extent) and mesh_extent > 0:
            extents.append(mesh_extent)
    if not extents:
        raise MeshoptBenchmarkError("No usable POSITION bounds were found")
    extents.sort()
    result: dict[str, Any] = {"mesh_count": len(extents), "unit": "metres"}
    for bits in bit_depths:
        divisor = 4 * ((2 ** (bits - 1)) - 1)
        errors = [math.sqrt(3) * extent / divisor for extent in extents]
        errors.sort()
        result[str(bits)] = {
            "median_upper_bound_m": round(errors[len(errors) // 2], 9),
            "p95_upper_bound_m": round(errors[math.ceil(0.95 * len(errors)) - 1], 9),
            "maximum_upper_bound_m": round(errors[-1], 9),
        }
    return result


def _gzip_size(path: Path) -> int:
    return len(gzip.compress(path.read_bytes(), compresslevel=9, mtime=0))


def benchmark(input_dir: Path, output_dir: Path, gltf_transform: str) -> dict[str, Any]:
    report_path = input_dir / "benchmark-report.json"
    semantic_path = input_dir / "world-semantics.json"
    tileset_path = input_dir / "tileset.json"
    single_path = input_dir / "downtown-single.glb"
    tiles_dir = input_dir / "tiles"
    for required in (report_path, semantic_path, tileset_path, single_path):
        if not required.is_file():
            raise MeshoptBenchmarkError(f"Missing prerequisite benchmark output: {required}")
    base_report = json.loads(report_path.read_text(encoding="utf-8"))
    baseline = base_report["sizes_bytes"]
    original_single = _glb_document(single_path)
    original_identities = _identity_map(original_single)
    position_error_bounds = _position_quantization_bounds(original_single, (10, 12, 14, 16))
    tile_paths = sorted(tiles_dir.glob("*.glb"))
    if not tile_paths:
        raise MeshoptBenchmarkError(f"No tiled GLB candidates found in {tiles_dir}")

    version = _run([gltf_transform, "--version"])
    levels: dict[str, Any] = {}
    for level in ("medium", "high"):
        level_dir = output_dir / level
        level_tiles = level_dir / "tiles"
        level_tiles.mkdir(parents=True, exist_ok=True)
        single_output = level_dir / "downtown-single-meshopt.glb"
        _run([gltf_transform, "meshopt", str(single_path), str(single_output), "--level", level])
        single_validation = _validate_meshopt(single_output, original_identities, gltf_transform)

        tiled_bytes = 0
        tile_validation: dict[str, int] = {
            "tile_count": 0, "node_count": 0, "meshopt_buffer_view_count": 0
        }
        for source in tile_paths:
            destination = level_tiles / source.name
            _run([gltf_transform, "meshopt", str(source), str(destination), "--level", level])
            tile_identities = _identity_map(_glb_document(source))
            validation = _validate_meshopt(destination, tile_identities, gltf_transform)
            tile_validation["tile_count"] += 1
            tile_validation["node_count"] += validation["node_count"]
            tile_validation["meshopt_buffer_view_count"] += validation["meshopt_buffer_view_count"]
            tiled_bytes += destination.stat().st_size

        semantic_out = level_dir / semantic_path.name
        tileset_out = level_dir / tileset_path.name
        shutil.copyfile(semantic_path, semantic_out)
        shutil.copyfile(tileset_path, tileset_out)

        single_raw = single_output.stat().st_size + semantic_out.stat().st_size
        single_gzip = _gzip_size(single_output) + _gzip_size(semantic_out)
        tiled_raw = tiled_bytes + tileset_out.stat().st_size + semantic_out.stat().st_size
        tiled_gzip = (
            sum(_gzip_size(path) for path in sorted(level_tiles.glob("*.glb")))
            + _gzip_size(tileset_out)
            + _gzip_size(semantic_out)
        )
        levels[level] = {
            "single_glb": {
                "raw_package_bytes_including_semantics": single_raw,
                "gzip_package_bytes_including_semantics": single_gzip,
                "validation": single_validation,
            },
            "tiled_3d_tiles": {
                "raw_package_bytes_including_semantics": tiled_raw,
                "gzip_package_bytes_including_semantics": tiled_gzip,
                "validation": tile_validation,
            },
            "relative_to_source_json_percent": {
                "single_raw": round((single_raw / baseline["source_json_raw"] - 1) * 100, 2),
                "single_gzip": round((single_gzip / baseline["source_json_gzip"] - 1) * 100, 2),
                "tiled_raw": round((tiled_raw / baseline["source_json_raw"] - 1) * 100, 2),
                "tiled_gzip": round((tiled_gzip / baseline["source_json_gzip"] - 1) * 100, 2),
            },
        }

    # Sweep POSITION precision independently of the medium/high encoder mode.
    # Use high mode for the sweep and count the unchanged full semantic sidecar.
    precision_dir = output_dir / "position-quantization"
    precision_dir.mkdir(parents=True, exist_ok=True)
    quantization_sweep: dict[str, Any] = {}
    for bits in (10, 12, 14, 16):
        candidate = precision_dir / f"position-{bits}-bit.glb"
        _run([
            gltf_transform, "meshopt", str(single_path), str(candidate),
            "--level", "high", "--quantize-position", str(bits),
        ])
        validation = _validate_meshopt(candidate, original_identities, gltf_transform)
        raw_package = candidate.stat().st_size + semantic_path.stat().st_size
        gzip_package = _gzip_size(candidate) + _gzip_size(semantic_path)
        quantization_sweep[str(bits)] = {
            "position_quantization_bits": bits,
            "raw_package_bytes_including_semantics": raw_package,
            "gzip_package_bytes_including_semantics": gzip_package,
            "relative_to_source_json_gzip_percent": round(
                (gzip_package / baseline["source_json_gzip"] - 1) * 100, 2
            ),
            "validation": validation,
            "theoretical_mesh_local_rounding_error_bound": position_error_bounds[str(bits)],
        }

    level_outputs_identical = (
        hashlib.sha256((output_dir / "medium" / "downtown-single-meshopt.glb").read_bytes()).digest()
        == hashlib.sha256((output_dir / "high" / "downtown-single-meshopt.glb").read_bytes()).digest()
    )
    identical_tile_count = 0
    for source in tile_paths:
        medium_tile = output_dir / "medium" / "tiles" / source.name
        high_tile = output_dir / "high" / "tiles" / source.name
        if hashlib.sha256(medium_tile.read_bytes()).digest() == hashlib.sha256(high_tile.read_bytes()).digest():
            identical_tile_count += 1

    result = {
        "type": "STLMeshoptRuntimeGeometryBenchmark",
        "schema_version": "1.0.0",
        "compressor": "@gltf-transform/cli",
        "compressor_version": version,
        "levels": levels,
        "medium_high_comparison": {
            "single_glb_byte_identical": level_outputs_identical,
            "tile_files_byte_identical_count": identical_tile_count,
            "tile_file_count": len(tile_paths),
            "interpretation": (
                "The source preview contains POSITION attributes only. Both modes use the same "
                "default POSITION quantization precision; this dataset has no normals, tangents, "
                "or texture coordinates to expose a mode difference."
            ),
        },
        "position_quantization_sweep": {
            "encoder_level": "high",
            "quantization_volume": "mesh",
            "theoretical_error_model": (
                "Conservative mesh-local rounding bound derived from each source mesh POSITION "
                "AABB and signed normalized quantization grid; not a decoded-geometry measurement."
            ),
            "mesh_local_bounds_by_bit_depth": position_error_bounds,
            "candidates": quantization_sweep,
        },
        "baseline": {
            "source_json_raw_bytes": baseline["source_json_raw"],
            "source_json_gzip_bytes": baseline["source_json_gzip"],
            "uncompressed_single_glb_plus_semantics_gzip_bytes": baseline["single_package_gzip_including_semantics"],
            "uncompressed_tiled_package_gzip_bytes": baseline["tiled_package_gzip_total"],
        },
        "limitations": [
            "The input meshes are benchmark-only cartographic preview geometry, not production geometry.",
            "The full semantic JSON sidecar is retained unchanged and counted in every package.",
            "The tiled benchmark inherits centroid ownership and does not clip geometry at tile boundaries.",
            "The POSITION quantization sweep reports conservative mesh-local mathematical rounding bounds, not measured decoded-geometry error.",
            "Compression reduces transfer size but does not itself reduce draw calls, GPU memory after decode, or frame time.",
            "No browser decode, network, GPU upload, memory, or frame-time measurements are claimed.",
            "Meshopt output requires a runtime decoder; the current browser runtime remains on JSON and is not modified by this experiment.",
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "meshopt-benchmark-report.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("artifacts/runtime-geometry-benchmark"))
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/meshopt-runtime-geometry-benchmark"))
    parser.add_argument("--gltf-transform", default="gltf-transform")
    args = parser.parse_args()
    result = benchmark(args.input_dir, args.output_dir, args.gltf_transform)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
