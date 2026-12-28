#!/usr/bin/env python3
"""Bake deterministic owner-tile JSON packages from a validated STL world dataset."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Any

from shapely.geometry import shape

from scripts.world.validate_tile_manifest import (
    GRID_ID, feature_id_set_sha256, tile_bounds, tile_identifier, tile_index, validate_manifest,
)
from scripts.world.validate_world_dataset import validate_dataset
from scripts.world.coordinate_transform import origin_from_dataset
from scripts.world.validate_bake_manifest import build_id_for_inputs, validate_bake_manifest

PIPELINE_VERSION = "stl-json-owner-baker-0.1.0"
ANCHOR_VERSION = "1.0.0"


class WorldBakeError(ValueError):
    """Raised when source features cannot be baked deterministically."""


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def geometry_anchor(geometry: dict[str, Any]) -> tuple[float, float, str]:
    """Return a deterministic representative point in local horizontal coordinates."""
    try:
        geom = shape(geometry)
    except Exception as exc:
        raise WorldBakeError(f"unable to construct source geometry: {exc}") from exc
    if geom.is_empty or not geom.is_valid:
        raise WorldBakeError("source geometry must be non-empty and valid before ownership assignment")
    kind = geom.geom_type
    if kind in {"LineString", "LinearRing", "MultiLineString"}:
        point = geom.interpolate(geom.length / 2.0)
        method = "length_midpoint"
    elif kind in {"Point", "MultiPoint"}:
        point = geom.representative_point()
        method = "point_representative"
    elif kind in {"Polygon", "MultiPolygon"}:
        point = geom.representative_point()
        method = "point_on_surface"
    else:
        raise WorldBakeError(f"unsupported geometry type for tile ownership: {kind}")
    east, north = float(point.x), float(point.y)
    if not math.isfinite(east) or not math.isfinite(north):
        raise WorldBakeError("ownership anchor is non-finite")
    return east, north, method


def bake_world_dataset(
    dataset: dict[str, Any], *, snapshot_id: str, release: str, tile_size_m: float, output_dir: Path,
    source_snapshots: list[dict[str, Any]], coordinate_operations: list[dict[str, Any]]
) -> dict[str, Any]:
    validate_dataset(dataset)
    origin = origin_from_dataset(dataset)
    if not isinstance(snapshot_id, str) or not snapshot_id.strip() or not isinstance(release, str) or not release.strip():
        raise WorldBakeError("source snapshot ID and release are required")
    if isinstance(tile_size_m, bool) or not isinstance(tile_size_m, (int, float)) or not math.isfinite(tile_size_m) or tile_size_m <= 0:
        raise WorldBakeError("tile size must be a positive finite number")

    if not isinstance(source_snapshots, list) or not source_snapshots:
        raise WorldBakeError("complete source snapshot provenance is required")
    if not isinstance(coordinate_operations, list) or not coordinate_operations:
        raise WorldBakeError("coordinate operation provenance is required")

    grouped: dict[str, list[dict[str, Any]]] = {}
    catalog: list[dict[str, Any]] = []
    for feature in dataset["features"]:
        local_east, local_north, method = geometry_anchor(feature["geometry"])
        project_east = origin.easting_m + local_east
        project_north = origin.northing_m + local_north
        tx, ty = tile_index(project_east, project_north, float(tile_size_m))
        owner = tile_identifier(GRID_ID, tx, ty)
        feature_id = feature["id"]
        catalog.append({
            "id": feature_id,
            "kind": feature["kind"],
            "ownership_anchor_project_m": [project_east, project_north],
            "anchor_method": method,
            "anchor_method_version": ANCHOR_VERSION,
            "owner_tile_id": owner,
        })
        grouped.setdefault(owner, []).append(feature)

    if not grouped:
        raise WorldBakeError("cannot bake an empty world dataset")
    catalog.sort(key=lambda item: item["id"])
    tile_records = []
    payload_records = []
    output_dir.mkdir(parents=True, exist_ok=True)
    for tile_id in sorted(grouped):
        _, x_text, y_text = tile_id.split("/")
        tx, ty = int(x_text), int(y_text)
        members = sorted(grouped[tile_id], key=lambda feature: feature["id"])
        # Baseline stores each complete feature in its single owner tile. It does not
        # clip geometry at tile edges; neighboring-tile fragments are future work.
        payload = {
            "type": "STLTilePayload",
            "schema_version": "1.0.0",
            "tile_id": tile_id,
            "coordinate_reference": {"horizontal": "EPSG:6344", "vertical": dataset["coordinate_reference"].get("vertical", "source-defined"), "axis_order": ["east", "north", "up"], "linear_unit": "metre"},
            "geometry_policy": "complete_feature_in_canonical_owner_tile_no_clipping",
            "features": members,
        }
        payload_bytes = canonical_bytes(payload)
        relative_path = f"tiles/{tx}_{ty}.json"
        file_path = output_dir / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(payload_bytes)
        digest = hashlib.sha256(payload_bytes).hexdigest()
        payload_records.append({"path": relative_path, "sha256": digest, "byte_count": len(payload_bytes)})
        tile_records.append({
            "tile_id": tile_id, "tile_x": tx, "tile_y": ty, "bounds_project_m": tile_bounds(tx, ty, float(tile_size_m)),
            "payload": relative_path, "payload_sha256": digest,
            "owned_feature_ids": [feature["id"] for feature in members],
        })

    source_ids = [feature["id"] for feature in dataset["features"]]
    manifest = {
        "type": "STLTileManifest",
        "schema_version": "1.0.0",
        "world_schema_version": "1.0.0",
        "coordinate_reference": "EPSG:6344",
        "linear_unit": "metre",
        "source_snapshot": {
            "snapshot_id": snapshot_id,
            "release": release,
            "feature_count": len(source_ids),
            "feature_id_sha256": feature_id_set_sha256(source_ids),
        },
        "grid": {"grid_id": GRID_ID, "origin_project_m": [0, 0], "tile_size_m": float(tile_size_m), "boundary_rule": "min_inclusive_max_exclusive"},
        "feature_catalog": catalog,
        "tiles": tile_records,
    }
    validate_manifest(manifest, payload_root=output_dir)
    manifest_path = output_dir / "tile-manifest.json"
    manifest_path.write_bytes(canonical_bytes(manifest) + b"\n")
    manifest_digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    outputs = sorted(payload_records + [{
        "path": "tile-manifest.json", "sha256": manifest_digest,
        "byte_count": manifest_path.stat().st_size,
    }], key=lambda item: item["path"])
    snapshots = sorted(source_snapshots, key=lambda item: item.get("source_id", ""))
    operations = sorted(coordinate_operations, key=lambda item: item.get("source_crs", ""))
    world_digest = hashlib.sha256(canonical_bytes(dataset)).hexdigest()
    build_inputs = {
        "pipeline_version": PIPELINE_VERSION,
        "world_schema_version": "1.0.0",
        "world_dataset_sha256": world_digest,
        "local_origin": dataset["local_origin"],
        "source_snapshots": snapshots,
        "coordinate_operations": operations,
        "tile_manifest": {"path": "tile-manifest.json", "sha256": manifest_digest, "schema_version": "1.0.0"},
        "bake_settings": {
            "tile_size_m": float(tile_size_m),
            "geometry_policy": "complete_feature_in_canonical_owner_tile_no_clipping",
            "anchor_method_version": ANCHOR_VERSION,
            "payload_encoding": "canonical-json-utf8",
        },
    }
    bake_manifest = {
        "type": "STLBakeManifest",
        "schema_version": "1.0.0",
        "build_inputs": build_inputs,
        "build_id": build_id_for_inputs(build_inputs),
        "outputs": outputs,
    }
    validate_bake_manifest(bake_manifest, output_root=output_dir)
    bake_manifest_path = output_dir / "bake-manifest.json"
    bake_manifest_path.write_bytes(canonical_bytes(bake_manifest) + b"\n")
    report = {
        "pipeline_version": PIPELINE_VERSION,
        "build_id": bake_manifest["build_id"],
        "bake_manifest_sha256": hashlib.sha256(bake_manifest_path.read_bytes()).hexdigest(),
        "source_snapshot_id": snapshot_id,
        "source_release": release,
        "world_dataset_sha256": world_digest,
        "tile_manifest_sha256": manifest_digest,
        "feature_count": len(source_ids),
        "tile_count": len(tile_records),
        "outputs": outputs,
        "geometry_policy": "complete_feature_in_canonical_owner_tile_no_clipping",
        "anchor_method_version": ANCHOR_VERSION,
    }
    (output_dir / "bake-report.json").write_bytes(canonical_bytes(report) + b"\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--snapshot-id", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--tile-size-m", type=float, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--source-snapshots-json", type=Path, required=True)
    parser.add_argument("--coordinate-operations-json", type=Path, required=True)
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    source_snapshots = json.loads(args.source_snapshots_json.read_text(encoding="utf-8"))
    coordinate_operations = json.loads(args.coordinate_operations_json.read_text(encoding="utf-8"))
    report = bake_world_dataset(dataset, snapshot_id=args.snapshot_id, release=args.release,
                                tile_size_m=args.tile_size_m, output_dir=args.output_dir,
                                source_snapshots=source_snapshots, coordinate_operations=coordinate_operations)
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
