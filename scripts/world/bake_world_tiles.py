#!/usr/bin/env python3
"""Bake deterministic owner-tile JSON packages from a validated STL world dataset."""
from __future__ import annotations

import argparse
import hashlib
import gzip
import json
import math
import shutil
from pathlib import Path
from typing import Any

from shapely.geometry import MultiPoint, Point, box, mapping, shape
from shapely.affinity import translate

from scripts.world.validate_tile_manifest import (
    GRID_ID, feature_id_set_sha256, tile_bounds, tile_identifier, tile_index, validate_manifest,
)
from scripts.world.validate_world_dataset import validate_dataset
from scripts.world.coordinate_transform import origin_from_dataset
from scripts.world.validate_bake_manifest import build_id_for_inputs, validate_bake_manifest
from scripts.world.geometry_clipping import clip_geometry_to_tile
from scripts.world.geometry_lod import DEFAULT_LOD_LEVELS, generate_geometry_lods
from scripts.world.validate_tile_fragments import validate_tile_fragments
from scripts.world.tile_spatial_index import build_tile_spatial_index

PIPELINE_VERSION = "stl-json-owner-baker-0.3.0"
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
    owner_metadata: dict[str, list[dict[str, Any]]] = {}
    catalog: list[dict[str, Any]] = []
    tile_size = float(tile_size_m)
    for feature in dataset["features"]:
        local_east, local_north, method = geometry_anchor(feature["geometry"])
        project_east = origin.easting_m + local_east
        project_north = origin.northing_m + local_north
        owner_x, owner_y = tile_index(project_east, project_north, tile_size)
        owner = tile_identifier(GRID_ID, owner_x, owner_y)
        feature_id = feature["id"]
        catalog.append({
            "id": feature_id,
            "kind": feature["kind"],
            "ownership_anchor_project_m": [project_east, project_north],
            "anchor_method": method,
            "anchor_method_version": ANCHOR_VERSION,
            "owner_tile_id": owner,
        })
        metadata = {key: value for key, value in feature.items() if key != "geometry"}
        owner_metadata.setdefault(owner, []).append(metadata)

        source_geom = shape(feature["geometry"])
        # Simplify the complete source feature first; tile fragments are cut from
        # each shared whole-feature LOD so adjacent tiles cannot drift at seams.
        lod_sources = {item["lod_id"]: item["geometry"] for item in generate_geometry_lods(feature["geometry"])}
        lod_fragments_by_tile: dict[str, dict[str, dict[str, Any]]] = {}
        min_x, min_y, max_x, max_y = source_geom.bounds
        # Use half-open tile coverage for candidate ranges. A geometry whose
        # maximum lies exactly on a seam does not create a zero-area neighbor.
        def axis_range(minimum: float, maximum: float, origin_value: float) -> range:
            first = math.floor((origin_value + minimum) / tile_size)
            if maximum == minimum:
                last = first
            else:
                last = math.floor(math.nextafter(origin_value + maximum, -math.inf) / tile_size)
            return range(first, last + 1)
        x_indices = axis_range(min_x, max_x, origin.easting_m)
        y_indices = axis_range(min_y, max_y, origin.northing_m)
        candidate_count = len(x_indices) * len(y_indices)
        if candidate_count > 10000:
            raise WorldBakeError(f"feature {feature_id} spans {candidate_count} candidate tiles; split or review it before baking")
        emitted = 0
        if source_geom.geom_type == "MultiPoint":
            # Point components use the same half-open owner rule as ordinary
            # point features; never duplicate a seam point into both neighbors.
            points_by_tile: dict[str, list[Any]] = {}
            for point in source_geom.geoms:
                px, py = float(point.x), float(point.y)
                ptx, pty = tile_index(origin.easting_m + px, origin.northing_m + py, tile_size)
                points_by_tile.setdefault(tile_identifier(GRID_ID, ptx, pty), []).append(point)
            for tile_id, points in sorted(points_by_tile.items()):
                fragment = points[0] if len(points) == 1 else MultiPoint(points)
                tx, ty = tile_index(*[origin.easting_m + float(points[0].x), origin.northing_m + float(points[0].y)], tile_size)
                bounds_project = tile_bounds(tx, ty, tile_size)
                local_bounds = [bounds_project[0] - origin.easting_m, bounds_project[1] - origin.northing_m,
                                bounds_project[2] - origin.easting_m, bounds_project[3] - origin.northing_m]
                lod_geometries = {}
                for lod_id, lod_geojson in lod_sources.items():
                    lod_fragment = clip_geometry_to_tile(lod_geojson, local_bounds)
                    if lod_fragment is not None:
                        lod_geometries[lod_id] = lod_fragment
                grouped.setdefault(tile_id, []).append({
                    "fragment_id": f"{feature_id}@{tile_id}", "feature_id": feature_id,
                    "owner_tile_id": owner, "geometry": mapping(fragment),
                    "lod_geometries": lod_geometries,
                })
                emitted += 1
        else:
            for tx in x_indices:
                for ty in y_indices:
                    tile_id = tile_identifier(GRID_ID, tx, ty)
                    if source_geom.geom_type == "Point" and tile_id != owner:
                        continue
                    bounds_project = tile_bounds(tx, ty, tile_size)
                    local_bounds = [bounds_project[0] - origin.easting_m, bounds_project[1] - origin.northing_m,
                                    bounds_project[2] - origin.easting_m, bounds_project[3] - origin.northing_m]
                    try:
                        fragment_geometry = clip_geometry_to_tile(feature["geometry"], local_bounds)
                    except Exception as exc:
                        raise WorldBakeError(f"feature {feature_id} failed clipping for {tile_id}: {exc}") from exc
                    if fragment_geometry is None:
                        continue
                    grouped.setdefault(tile_id, []).append({
                        "fragment_id": f"{feature_id}@{tile_id}", "feature_id": feature_id,
                        "owner_tile_id": owner, "geometry": fragment_geometry,
                        "lod_geometries": {},
                    })
                    for lod_id, lod_geojson in lod_sources.items():
                        try:
                            lod_fragment = clip_geometry_to_tile(lod_geojson, local_bounds)
                        except Exception as exc:
                            raise WorldBakeError(f"feature {feature_id} LOD {lod_id} failed clipping for {tile_id}: {exc}") from exc
                        if lod_fragment is not None:
                            grouped[tile_id][-1]["lod_geometries"][lod_id] = lod_fragment
                    emitted += 1
        if emitted == 0:
            raise WorldBakeError(f"feature {feature_id} produced no geometry fragments")
        if not any(item["feature_id"] == feature_id for item in grouped.get(owner, [])):
            raise WorldBakeError(f"feature {feature_id} has no fragment in its canonical owner tile")

    if not grouped:
        raise WorldBakeError("cannot bake an empty world dataset")
    catalog.sort(key=lambda item: item["id"])
    tile_records = []
    payload_records = []
    payload_metrics = []
    lod_resource_records = []
    lod_resource_metrics = []
    legacy_package_metrics = []
    selected_lod_download_metrics = []
    output_dir.mkdir(parents=True, exist_ok=True)
    for tile_id in sorted(grouped):
        _, x_text, y_text = tile_id.split("/")
        tx, ty = int(x_text), int(y_text)
        fragments = sorted(grouped[tile_id], key=lambda item: item["feature_id"])
        members = sorted(owner_metadata.get(tile_id, []), key=lambda item: item["id"])
        lod_resource_descriptors = {}
        tile_lod_sizes = {}
        for level in DEFAULT_LOD_LEVELS:
            lod_id = level["lod_id"]
            resource_fragments = [
                {"fragment_id": fragment["fragment_id"], "feature_id": fragment["feature_id"],
                 "geometry": fragment["lod_geometries"][lod_id]}
                for fragment in fragments if lod_id in fragment.get("lod_geometries", {})
            ]
            resource_payload = {
                "type": "STLTileLODResource",
                "schema_version": "1.0.0",
                "tile_id": tile_id,
                "lod_id": lod_id,
                "source_snapshot": {"snapshot_id": snapshot_id, "release": release},
                "fragments": resource_fragments,
            }
            resource_bytes = canonical_bytes(resource_payload)
            resource_path = f"lod/{tx}_{ty}_{lod_id}.json"
            resource_file = output_dir / resource_path
            resource_file.parent.mkdir(parents=True, exist_ok=True)
            resource_file.write_bytes(resource_bytes)
            resource_digest = hashlib.sha256(resource_bytes).hexdigest()
            descriptor = {"path": resource_path, "sha256": resource_digest, "byte_count": len(resource_bytes)}
            lod_resource_descriptors[lod_id] = descriptor
            lod_resource_records.append(descriptor)
            resource_gzip_bytes = len(gzip.compress(resource_bytes, compresslevel=9, mtime=0))
            tile_lod_sizes[lod_id] = {"raw_bytes": len(resource_bytes), "gzip_bytes": resource_gzip_bytes}
            lod_resource_metrics.append({
                "tile_id": tile_id, "lod_id": lod_id, "path": resource_path,
                "raw_bytes": len(resource_bytes),
                "gzip_bytes": resource_gzip_bytes,
                "fragment_count": len(resource_fragments),
            })
        payload_fragments = [
            {key: value for key, value in fragment.items() if key != "lod_geometries"}
            for fragment in fragments
        ]
        payload = {
            "type": "STLTilePayload",
            "schema_version": "1.2.0",
            "tile_id": tile_id,
            "coordinate_reference": {"horizontal": "EPSG:6344", "vertical": dataset["coordinate_reference"].get("vertical", "source-defined"), "axis_order": ["east", "north", "up"], "linear_unit": "metre"},
            "geometry_policy": "clipped_per_tile_with_single_canonical_metadata_owner",
            "lod_levels": [{"lod_id": item["lod_id"], "tolerance_m": item["tolerance_m"]} for item in DEFAULT_LOD_LEVELS],
            "features": members,
            "fragments": payload_fragments,
            "lod_resources": lod_resource_descriptors,
        }
        payload_bytes = canonical_bytes(payload)
        payload_gzip_bytes = len(gzip.compress(payload_bytes, compresslevel=9, mtime=0))
        legacy_payload = {
            "type": "STLTilePayload",
            "schema_version": "1.1.0",
            "tile_id": tile_id,
            "coordinate_reference": payload["coordinate_reference"],
            "geometry_policy": payload["geometry_policy"],
            "lod_levels": payload["lod_levels"],
            "features": members,
            "fragments": fragments,
        }
        legacy_bytes = canonical_bytes(legacy_payload)
        legacy_package_metrics.append({
            "tile_id": tile_id,
            "raw_bytes": len(legacy_bytes),
            "gzip_bytes": len(gzip.compress(legacy_bytes, compresslevel=9, mtime=0)),
        })
        for level in DEFAULT_LOD_LEVELS:
            lod_id = level["lod_id"]
            selected_lod_download_metrics.append({
                "tile_id": tile_id, "lod_id": lod_id,
                "raw_bytes": len(payload_bytes) + tile_lod_sizes[lod_id]["raw_bytes"],
                "gzip_bytes": payload_gzip_bytes + tile_lod_sizes[lod_id]["gzip_bytes"],
            })
        relative_path = f"tiles/{tx}_{ty}.json"
        file_path = output_dir / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(payload_bytes)
        digest = hashlib.sha256(payload_bytes).hexdigest()
        payload_records.append({"path": relative_path, "sha256": digest, "byte_count": len(payload_bytes)})
        payload_metrics.append({"tile_id": tile_id, "raw_bytes": len(payload_bytes), "gzip_bytes": payload_gzip_bytes})
        tile_records.append({
            "tile_id": tile_id, "tile_x": tx, "tile_y": ty, "bounds_project_m": tile_bounds(tx, ty, tile_size),
            "payload": relative_path, "payload_sha256": digest,
            "owned_feature_ids": [feature["id"] for feature in members],
            "fragment_feature_ids": [fragment["feature_id"] for fragment in fragments],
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
    validate_tile_fragments(manifest, payload_root=output_dir, source_dataset=dataset)
    spatial_index = build_tile_spatial_index(manifest)
    spatial_index_bytes = canonical_bytes(spatial_index) + b"\n"
    spatial_index_path = output_dir / "tile-spatial-index.json"
    spatial_index_path.write_bytes(spatial_index_bytes)
    spatial_index_digest = hashlib.sha256(spatial_index_bytes).hexdigest()
    manifest_path = output_dir / "tile-manifest.json"
    manifest_path.write_bytes(canonical_bytes(manifest) + b"\n")
    manifest_digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    outputs = sorted(payload_records + lod_resource_records + [
        {"path": "tile-manifest.json", "sha256": manifest_digest, "byte_count": manifest_path.stat().st_size},
        {"path": "tile-spatial-index.json", "sha256": spatial_index_digest, "byte_count": len(spatial_index_bytes)},
    ], key=lambda item: item["path"])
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
        "spatial_index": {"path": "tile-spatial-index.json", "sha256": spatial_index_digest, "schema_version": "1.0.0"},
        "bake_settings": {
            "tile_size_m": float(tile_size_m),
            "geometry_policy": "clipped_per_tile_with_single_canonical_metadata_owner",
            "lod_levels": [{"lod_id": item["lod_id"], "tolerance_m": item["tolerance_m"]} for item in DEFAULT_LOD_LEVELS],
            "anchor_method_version": ANCHOR_VERSION,
            "payload_encoding": "canonical-json-utf8",
            "lod_resource_schema_version": "1.0.0",
            "lod_resource_encoding": "one-resource-per-tile-per-lod",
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
    legacy_raw_total = sum(item["raw_bytes"] for item in legacy_package_metrics)
    legacy_gzip_total = sum(item["gzip_bytes"] for item in legacy_package_metrics)
    selected_downloads_by_lod = []
    for level in DEFAULT_LOD_LEVELS:
        lod_id = level["lod_id"]
        selected = [item for item in selected_lod_download_metrics if item["lod_id"] == lod_id]
        selected_raw = sum(item["raw_bytes"] for item in selected)
        selected_gzip = sum(item["gzip_bytes"] for item in selected)
        selected_downloads_by_lod.append({
            "lod_id": lod_id,
            "base_plus_selected_lod_raw_bytes": selected_raw,
            "base_plus_selected_lod_gzip_bytes": selected_gzip,
            "legacy_all_lods_raw_bytes": legacy_raw_total,
            "legacy_all_lods_gzip_bytes": legacy_gzip_total,
            "raw_byte_delta_vs_legacy": selected_raw - legacy_raw_total,
            "gzip_byte_delta_vs_legacy": selected_gzip - legacy_gzip_total,
        })
    split_all_raw = sum(item["raw_bytes"] for item in payload_metrics) + sum(item["raw_bytes"] for item in lod_resource_metrics)
    split_all_gzip = sum(item["gzip_bytes"] for item in payload_metrics) + sum(item["gzip_bytes"] for item in lod_resource_metrics)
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
        "payload_metrics": {
            "compression": "gzip level 9, deterministic mtime=0",
            "tiles": sorted(payload_metrics, key=lambda item: item["tile_id"]),
            "total_raw_bytes": sum(item["raw_bytes"] for item in payload_metrics),
            "total_gzip_bytes": sum(item["gzip_bytes"] for item in payload_metrics),
            "lod_resources": sorted(lod_resource_metrics, key=lambda item: (item["tile_id"], item["lod_id"])),
            "lod_resource_total_raw_bytes": sum(item["raw_bytes"] for item in lod_resource_metrics),
            "lod_resource_total_gzip_bytes": sum(item["gzip_bytes"] for item in lod_resource_metrics),
            "combined_resource_total_raw_bytes": sum(item["raw_bytes"] for item in payload_metrics) + sum(item["raw_bytes"] for item in lod_resource_metrics),
            "combined_resource_total_gzip_bytes": split_all_gzip,
            "lod_packaging_comparison": {
                "legacy_monolithic_all_lods": {"raw_bytes": legacy_raw_total, "gzip_bytes": legacy_gzip_total},
                "split_all_lods": {"raw_bytes": split_all_raw, "gzip_bytes": split_all_gzip},
                "base_plus_selected_lod": selected_downloads_by_lod,
                "legacy_tile_count": len(legacy_package_metrics),
                "comparison_basis": "same tile IDs, owner metadata, base geometry, whole-feature LOD geometry, and source snapshot",
                "note": "Each selected split download sums one base tile payload and exactly one LOD resource per tile. Legacy downloads include all LODs in one tile payload. Gzip totals sum independently compressed files; transport headers, HTTP caching, range requests, and browser decode costs are excluded.",
            },
            "note": "Tile payloads and independently addressable LOD resources are measured separately. Gzip sizes are deterministic local estimates, not HTTP transfer measurements.",
        },
        "geometry_policy": "clipped_per_tile_with_single_canonical_metadata_owner",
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
