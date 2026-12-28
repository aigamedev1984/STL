"""Validate owner-tile feature metadata and non-owning geometry fragments."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from shapely.geometry import shape

from scripts.world.geometry_clipping import GeometryClipError, validate_fragment_partition
from scripts.world.geometry_lod import DEFAULT_LOD_LEVELS, generate_geometry_lods
from scripts.world.validate_tile_manifest import validate_manifest


class TileFragmentError(ValueError):
    """Raised when tile fragment references or geometry partition are invalid."""


def _fail(message: str) -> None:
    raise TileFragmentError(message)


def validate_tile_fragments(manifest: dict[str, Any], *, payload_root: Path,
                            source_dataset: dict[str, Any]) -> dict[str, int]:
    """Validate one canonical metadata owner and a complete fragment partition per feature.

    Tile payload contract v1.1:
      features: metadata records without geometry, present only in owner tile
      fragments: {fragment_id, feature_id, owner_tile_id, geometry}, one per
                 intersected tile with positive-dimensional geometry
    Fragment identity is feature_id + '@' + tile_id. Point features have exactly
    one fragment, in their half-open canonical owner tile.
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

    for tile in manifest["tiles"]:
        path = payload_root / tile["payload"]
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            _fail(f"cannot read tile payload {tile['payload']}: {exc}")
        if payload.get("type") != "STLTilePayload" or payload.get("schema_version") != "1.1.0":
            _fail(f"{tile['tile_id']} must use STLTilePayload schema 1.1.0")
        if payload.get("tile_id") != tile["tile_id"]:
            _fail(f"{tile['tile_id']} payload tile_id mismatch")
        features, fragments = payload.get("features"), payload.get("fragments")
        if not isinstance(features, list) or not isinstance(fragments, list):
            _fail(f"{tile['tile_id']} requires features and fragments arrays")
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
        for fragment in fragments:
            if not isinstance(fragment, dict):
                _fail(f"{tile['tile_id']} contains an invalid fragment record")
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
            lod_geometries = fragment.get("lod_geometries")
            if lod_geometries is not None:
                if not isinstance(lod_geometries, dict) or set(lod_geometries) != {level["lod_id"] for level in DEFAULT_LOD_LEVELS}:
                    _fail(f"{expected_id} must contain every declared LOD geometry")
                for lod_id, lod_geometry in lod_geometries.items():
                    try:
                        lod_shape = shape(lod_geometry)
                    except Exception as exc:
                        _fail(f"{expected_id} {lod_id} geometry is invalid: {exc}")
                    if lod_shape.is_empty or not lod_shape.is_valid or not lod_shape.has_z:
                        _fail(f"{expected_id} {lod_id} geometry must be valid, non-empty, and 3D")
                    lod_fragments_by_feature[fid][lod_id].append(lod_geometry)
            fragment_ids.add(expected_id)
            fragment_feature_ids.append(fid)
        if fragment_feature_ids != sorted(fragment_feature_ids):
            _fail(f"{tile['tile_id']} fragment records must be sorted by feature_id")
        if len(fragment_feature_ids) != len(set(fragment_feature_ids)):
            _fail(f"{tile['tile_id']} contains duplicate fragments for a feature")
        if fragment_feature_ids != tile.get("fragment_feature_ids"):
            _fail(f"{tile['tile_id']} fragment feature IDs do not match tile manifest")

    if set(owner_records) != set(catalog):
        _fail("every feature must have exactly one canonical metadata owner")
    for fid, fragments in fragments_by_feature.items():
        if not fragments:
            _fail(f"feature {fid} has no geometry fragments")
        try:
            validate_fragment_partition(source_features[fid]["geometry"], fragments)
        except GeometryClipError as exc:
            _fail(f"feature {fid} fragment partition failed: {exc}")
        feature_has_lods = bool(lod_fragments_by_feature[fid]["lod0"])
        if feature_has_lods:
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
            "owner_metadata_count": len(owner_records), "tile_count": len(tile_by_id)}
