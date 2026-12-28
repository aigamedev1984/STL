"""Validate owner-tile metadata, base fragments, and independent LOD resources."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from shapely.geometry import shape

from scripts.world.geometry_clipping import GeometryClipError, validate_fragment_partition
from scripts.world.geometry_lod import DEFAULT_LOD_LEVELS, generate_geometry_lods
from scripts.world.validate_tile_manifest import validate_manifest

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class TileFragmentError(ValueError):
    """Raised when tile fragment references or geometry partition are invalid."""


def _fail(message: str) -> None:
    raise TileFragmentError(message)


def _resource_file(root: Path, descriptor: dict[str, Any], label: str) -> tuple[Path, bytes]:
    if not isinstance(descriptor, dict) or set(descriptor) != {"path", "sha256", "byte_count"}:
        _fail(f"{label} descriptor must contain path, sha256, and byte_count")
    path_value = descriptor.get("path")
    if not isinstance(path_value, str) or not path_value.strip():
        _fail(f"{label}.path must be a non-empty relative path")
    relative = PurePosixPath(path_value)
    if relative.is_absolute() or "\\" in path_value or any(part in {"", ".", ".."} for part in relative.parts):
        _fail(f"{label}.path must not be absolute or contain traversal segments")
    digest = descriptor.get("sha256")
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        _fail(f"{label}.sha256 must be a lowercase SHA-256 digest")
    size = descriptor.get("byte_count")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        _fail(f"{label}.byte_count must be a non-negative integer")
    root_resolved = root.resolve()
    file_path = (root_resolved / path_value).resolve()
    try:
        file_path.relative_to(root_resolved)
    except ValueError:
        _fail(f"{label}.path escapes payload_root")
    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        _fail(f"cannot read {label}: {exc}")
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
        _fail(f"{label} byte_count or SHA-256 does not match resource bytes")
    return file_path, raw


def validate_tile_fragments(manifest: dict[str, Any], *, payload_root: Path,
                            source_dataset: dict[str, Any]) -> dict[str, int]:
    """Validate metadata ownership and complete source-derived partitions at every LOD.

    Tile payload v1.2 stores base geometry only. Each tile references one
    independently checksummed JSON resource per declared LOD. LOD resources
    contain fragment geometry and are validated against whole-feature LODs
    generated before tile clipping, preserving seam consistency.
    """
    validate_manifest(manifest, payload_root=payload_root)
    source_features = {item["id"]: item for item in source_dataset.get("features", [])}
    catalog = {item["id"]: item for item in manifest["feature_catalog"]}
    if set(source_features) != set(catalog):
        _fail("source dataset feature IDs do not match tile manifest feature catalog")

    owner_records: dict[str, dict[str, Any]] = {}
    fragments_by_feature: dict[str, list[dict[str, Any]]] = {fid: [] for fid in catalog}
    lod_fragments_by_feature: dict[str, dict[str, list[dict[str, Any]]]] = {
        fid: {level["lod_id"]: [] for level in DEFAULT_LOD_LEVELS} for fid in catalog
    }
    fragment_ids: set[str] = set()
    tile_by_id = {tile["tile_id"]: tile for tile in manifest["tiles"]}
    resource_paths: set[str] = set()
    resource_count = 0

    expected_levels = [{"lod_id": item["lod_id"], "tolerance_m": item["tolerance_m"]} for item in DEFAULT_LOD_LEVELS]
    expected_lod_ids = {item["lod_id"] for item in DEFAULT_LOD_LEVELS}
    expected_snapshot = {
        "snapshot_id": manifest["source_snapshot"]["snapshot_id"],
        "release": manifest["source_snapshot"]["release"],
    }

    for tile in manifest["tiles"]:
        path = payload_root / tile["payload"]
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            _fail(f"cannot read tile payload {tile['payload']}: {exc}")
        if payload.get("type") != "STLTilePayload" or payload.get("schema_version") != "1.2.0":
            _fail(f"{tile['tile_id']} must use STLTilePayload schema 1.2.0")
        if payload.get("tile_id") != tile["tile_id"]:
            _fail(f"{tile['tile_id']} payload tile_id mismatch")
        if payload.get("lod_levels") != expected_levels:
            _fail(f"{tile['tile_id']} LOD level declarations do not match the bake policy")
        features, fragments = payload.get("features"), payload.get("fragments")
        if not isinstance(features, list) or not isinstance(fragments, list):
            _fail(f"{tile['tile_id']} requires features and fragments arrays")
        lod_descriptors = payload.get("lod_resources")
        if not isinstance(lod_descriptors, dict) or set(lod_descriptors) != expected_lod_ids:
            _fail(f"{tile['tile_id']} must reference exactly one resource for every declared LOD")

        metadata_ids = []
        for record in features:
            if not isinstance(record, dict) or not isinstance(record.get("id"), str):
                _fail(f"{tile['tile_id']} contains invalid owner feature metadata")
            fid = record["id"]
            if fid in owner_records:
                _fail(f"feature {fid} has more than one canonical metadata owner")
            if fid not in catalog or catalog[fid]["owner_tile_id"] != tile["tile_id"]:
                _fail(f"feature {fid} metadata is outside its canonical owner tile")
            if "geometry" in record:
                _fail(f"owner metadata for {fid} must not duplicate source geometry")
            expected = {key: value for key, value in source_features[fid].items() if key != "geometry"}
            if record != expected:
                _fail(f"owner metadata for {fid} differs from source feature properties")
            owner_records[fid] = record
            metadata_ids.append(fid)
        if metadata_ids != sorted(metadata_ids) or metadata_ids != tile["owned_feature_ids"]:
            _fail(f"{tile['tile_id']} owner metadata IDs do not match tile manifest")

        fragment_feature_ids = []
        tile_fragment_map: dict[str, str] = {}
        for fragment in fragments:
            if not isinstance(fragment, dict):
                _fail(f"{tile['tile_id']} contains an invalid fragment record")
            if "lod_geometries" in fragment:
                _fail("base tile payload must not embed LOD geometry")
            fid, owner = fragment.get("feature_id"), fragment.get("owner_tile_id")
            if fid not in catalog or owner != catalog[fid]["owner_tile_id"]:
                _fail(f"{tile['tile_id']} fragment has unknown feature or incorrect owner")
            expected_id = f"{fid}@{tile['tile_id']}"
            if fragment.get("fragment_id") != expected_id or expected_id in fragment_ids:
                _fail(f"{tile['tile_id']} fragment identity is invalid or duplicated")
            geometry = fragment.get("geometry")
            if not isinstance(geometry, dict):
                _fail(f"{expected_id} geometry is required")
            try:
                geom = shape(geometry)
            except Exception as exc:
                _fail(f"{expected_id} geometry is invalid: {exc}")
            if geom.is_empty or not geom.is_valid or not geom.has_z:
                _fail(f"{expected_id} geometry must be valid, non-empty, and 3D")
            source_kind = source_features[fid]["geometry"]["type"]
            if source_kind == "Point" and tile["tile_id"] != owner:
                _fail(f"point feature {fid} may only be fragmented in its owner tile")
            fragments_by_feature[fid].append(geometry)
            fragment_ids.add(expected_id)
            tile_fragment_map[expected_id] = fid
            fragment_feature_ids.append(fid)
        if fragment_feature_ids != sorted(fragment_feature_ids):
            _fail(f"{tile['tile_id']} fragment records must be sorted by feature_id")
        if len(fragment_feature_ids) != len(set(fragment_feature_ids)):
            _fail(f"{tile['tile_id']} contains duplicate fragments for a feature")
        if fragment_feature_ids != tile.get("fragment_feature_ids"):
            _fail(f"{tile['tile_id']} fragment feature IDs do not match tile manifest")

        for lod_id in sorted(expected_lod_ids):
            label = f"{tile['tile_id']} {lod_id} resource"
            _, raw = _resource_file(payload_root, lod_descriptors[lod_id], label)
            resource_path = lod_descriptors[lod_id]["path"]
            if resource_path in resource_paths:
                _fail(f"LOD resource path is reused: {resource_path}")
            resource_paths.add(resource_path)
            try:
                resource = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                _fail(f"cannot parse {label}: {exc}")
            if resource.get("type") != "STLTileLODResource" or resource.get("schema_version") != "1.0.0":
                _fail(f"{label} has an unsupported resource schema")
            if resource.get("tile_id") != tile["tile_id"] or resource.get("lod_id") != lod_id:
                _fail(f"{label} tile or LOD identity mismatch")
            if resource.get("source_snapshot") != expected_snapshot:
                _fail(f"{label} source snapshot does not match tile manifest")
            resource_fragments = resource.get("fragments")
            if not isinstance(resource_fragments, list):
                _fail(f"{label} fragments must be an array")
            seen_resource_fragments: set[str] = set()
            previous_id = ""
            for item in resource_fragments:
                if not isinstance(item, dict):
                    _fail(f"{label} contains an invalid fragment entry")
                fragment_id, fid = item.get("fragment_id"), item.get("feature_id")
                if not isinstance(fragment_id, str) or fragment_id not in tile_fragment_map:
                    _fail(f"{label} references a fragment absent from its base tile")
                if tile_fragment_map[fragment_id] != fid or fragment_id in seen_resource_fragments:
                    _fail(f"{label} contains an incorrect or duplicate fragment reference")
                if fragment_id < previous_id:
                    _fail(f"{label} fragments must be sorted by fragment_id")
                previous_id = fragment_id
                geometry = item.get("geometry")
                if not isinstance(geometry, dict):
                    _fail(f"{label} fragment {fragment_id} geometry is required")
                try:
                    lod_shape = shape(geometry)
                except Exception as exc:
                    _fail(f"{label} fragment {fragment_id} geometry is invalid: {exc}")
                if lod_shape.is_empty or not lod_shape.is_valid or not lod_shape.has_z:
                    _fail(f"{label} fragment {fragment_id} geometry must be valid, non-empty, and 3D")
                lod_fragments_by_feature[fid][lod_id].append(geometry)
                seen_resource_fragments.add(fragment_id)
            resource_count += 1

    if set(owner_records) != set(catalog):
        _fail("every feature must have exactly one canonical metadata owner")
    for fid, fragments in fragments_by_feature.items():
        if not fragments:
            _fail(f"feature {fid} has no geometry fragments")
        try:
            validate_fragment_partition(source_features[fid]["geometry"], fragments)
        except GeometryClipError as exc:
            _fail(f"feature {fid} fragment partition failed: {exc}")
        expected_lods = {item["lod_id"]: item["geometry"] for item in generate_geometry_lods(source_features[fid]["geometry"])}
        for lod_id, lod_geometry in expected_lods.items():
            try:
                validate_fragment_partition(lod_geometry, lod_fragments_by_feature[fid][lod_id])
            except GeometryClipError as exc:
                _fail(f"feature {fid} {lod_id} fragment partition failed: {exc}")
        owner = catalog[fid]["owner_tile_id"]
        owner_fragments = [
            fragment for tile in manifest["tiles"] if tile["tile_id"] == owner
            for fragment in json.loads((payload_root / tile["payload"]).read_text(encoding="utf-8"))["fragments"]
            if fragment["feature_id"] == fid
        ]
        if len(owner_fragments) != 1:
            _fail(f"feature {fid} must have exactly one geometry fragment in its owner tile")
    return {"feature_count": len(catalog), "fragment_count": len(fragment_ids),
            "owner_metadata_count": len(owner_records), "tile_count": len(tile_by_id),
            "lod_resource_count": resource_count}
