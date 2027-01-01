#!/usr/bin/env python3
"""Build and validate the engine-neutral STLWorldPackageManifest envelope.

The envelope references only runtime components. Legacy preview identities and
preview terrain remain audit artifacts; the unified citywide identity registry
and citywide terrain are authoritative. Address lookup is not a game capability.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path, PurePosixPath
from typing import Any

import rfc8785

from scripts.world.semantic_identity import IdentityError, validate_identity_registry


PACKAGE_TYPE = "STLWorldPackageManifest"
PACKAGE_SCHEMA = "1.0.0"
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_IDENTITY_BYTES = 512 * 1024 * 1024
MAX_ASSET_BYTES = 512 * 1024 * 1024
MAX_TOTAL_ASSET_BYTES = 2 * 1024 * 1024 * 1024
MAX_ASSET_COUNT = 10_000
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

LAYER_KINDS = {
    "terrain": "terrain_grid",
    "buildings": "building_footprints",
    "roads": "road_network",
    "green_space": "green_space",
    "water": "water",
    "bridges": "bridge_inventory",
    "business_semantics": "business_semantics",
    "residential_estimates": "residential_estimates",
}
LAYER_POLICIES = {
    "terrain": ("base_terrain", True, 0, [], "Base terrain; elevation normalization and datum status are taken from the terrain manifest without promoting provisional source data."),
    "buildings": ("base_geometry", True, 0, ["persistent_identities"], "Citywide building footprints; appearance/height quality is carried by source and estimate metadata."),
    "roads": ("base_geometry", True, 0, ["persistent_identities"], "Citywide road features; not a validated routable graph or surveyed pavement edge."),
    "green_space": ("base_geometry", True, 0, ["persistent_identities"], "Citywide green-space features; source fragments resolve to persistent feature identities."),
    "water": ("base_geometry", True, 0, ["persistent_identities"], "Citywide water features; source fragments resolve to persistent feature identities."),
    "bridges": ("road_linked_metadata", False, 0, ["roads", "persistent_identities"], "Bridge candidates are road-linked inventory metadata, not independent verified bridge geometry."),
    "business_semantics": ("optional_semantic_overlay", False, 0, ["buildings", "persistent_identities"], "Optional open-source place/business semantics; address and contact fields are excluded."),
    "residential_estimates": ("optional_approximate_overlay", False, 0, ["buildings", "persistent_identities"], "Approximate, non-authoritative residential building estimates; never treated as measured source geometry."),
}


class WorldPackageManifestError(ValueError):
    """Raised when a world package manifest or its referenced assets are invalid."""


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_path(value: Any, label: str) -> str:
    if (
        not isinstance(value, str) or not value
        or "\\" in value or "\x00" in value or ":" in value
        or any(ord(character) < 32 or character in '<>:"|?*' for character in value)
        or unicodedata.normalize("NFC", value) != value
        or len(value) > 4096
    ):
        raise WorldPackageManifestError(f"{label} must be a non-empty canonical relative POSIX path safe on Windows")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts) or path.as_posix() != value:
        raise WorldPackageManifestError(f"{label} contains an unsafe or non-canonical path")
    for part in path.parts:
        if len(part) > 255:
            raise WorldPackageManifestError(f"{label} contains an overlong path component")
        if part.endswith((".", " ")):
            raise WorldPackageManifestError(f"{label} contains a Windows-invalid trailing dot or space")
        device_name = part.split(".", 1)[0].upper()
        if device_name in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} or re.fullmatch(r"(?:COM|LPT)(?:[1-9]|[¹²³])", device_name):
            raise WorldPackageManifestError(f"{label} contains a reserved Windows device name")
    return path.as_posix()


MAX_JSON_NESTING_DEPTH = 64


def _strict_json_loads(source: str) -> Any:
    depth = 0
    in_string = False
    escaped = False
    for character in source:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character in "{[":
            depth += 1
            if depth > MAX_JSON_NESTING_DEPTH:
                raise ValueError(f"JSON nesting exceeds {MAX_JSON_NESTING_DEPTH} levels")
        elif character in "}]":
            depth -= 1

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON object key: {key}")
            result[key] = value
        return result

    def reject_non_finite(value: str) -> None:
        raise ValueError(f"Non-finite JSON number is not permitted: {value}")

    def parse_finite_float(value: str) -> float:
        result = float(value)
        if not math.isfinite(result):
            raise ValueError(f"Non-finite JSON number is not permitted: {value}")
        return result

    return json.loads(
        source,
        object_pairs_hook=reject_duplicate_keys,
        parse_constant=reject_non_finite,
        parse_float=parse_finite_float,
    )


def _reject_symlink_tree(root: Path) -> None:
    if root.is_symlink():
        raise WorldPackageManifestError("World package root cannot be a symlink")
    if not root.is_dir():
        raise WorldPackageManifestError("World package root must be a directory")
    for path in root.rglob("*"):
        if path.is_symlink():
            raise WorldPackageManifestError(f"World package contains a symlink: {path.relative_to(root)}")


def _read_json(root: Path, relative: str, label: str, maximum: int = MAX_MANIFEST_BYTES) -> dict[str, Any]:
    relative = _safe_path(relative, label + " path")
    path = root / relative
    try:
        if path.is_symlink() or not path.is_file():
            raise WorldPackageManifestError(f"{label} is missing or symlinked: {relative}")
        if path.stat().st_size > maximum:
            raise WorldPackageManifestError(f"{label} exceeds its {maximum}-byte read limit")
        value = _strict_json_loads(path.read_text(encoding="utf-8"))
    except WorldPackageManifestError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as error:
        raise WorldPackageManifestError(f"Unable to read {label}: {error}") from error
    if not isinstance(value, dict):
        raise WorldPackageManifestError(f"{label} root must be a JSON object")
    return value


def _file_record(root: Path, relative: str) -> dict[str, Any]:
    relative = _safe_path(relative, "asset path")
    path = root / relative
    try:
        if path.is_symlink() or not path.is_file():
            raise WorldPackageManifestError(f"Asset is missing or symlinked: {relative}")
        size = path.stat().st_size
        if size <= 0 or size > MAX_ASSET_BYTES:
            raise WorldPackageManifestError(f"Asset size is outside supported bounds: {relative}")
        return {"path": relative, "bytes": size, "sha256": _sha256_file(path)}
    except OSError as error:
        raise WorldPackageManifestError(f"Unable to inspect asset {relative}: {error}") from error


def _files_under(root: Path, directory: str) -> list[str]:
    directory = _safe_path(directory, "component directory")
    base = root / directory
    if base.is_symlink() or not base.is_dir():
        raise WorldPackageManifestError(f"Component directory is missing or symlinked: {directory}")
    result: list[str] = []
    for path in sorted(base.rglob("*")):
        if path.is_symlink():
            raise WorldPackageManifestError(f"Symlink is not allowed in world package: {path}")
        if path.is_file():
            result.append(path.relative_to(root).as_posix())
    if not result:
        raise WorldPackageManifestError(f"Component directory is empty: {directory}")
    return result


def _canonical_hash(value: dict[str, Any]) -> str:
    try:
        encoded = rfc8785.dumps(value)
    except (rfc8785.CanonicalizationError, TypeError) as error:
        raise WorldPackageManifestError(f"World package cannot be represented as RFC 8785 canonical JSON: {error}") from error
    return _sha256_bytes(encoded)


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _asset_ref_from_preview(root: Path, preview_assets: dict[str, Any], key: str) -> dict[str, Any]:
    item = preview_assets.get(key)
    if not isinstance(item, dict):
        raise WorldPackageManifestError(f"Downtown preview is missing required {key} asset metadata")
    relative = _safe_path(item.get("file"), f"downtown preview {key} asset path")
    record = _file_record(root, relative)
    if record["bytes"] != item.get("bytes") or record["sha256"] != item.get("sha256"):
        raise WorldPackageManifestError(f"Downtown preview {key} asset integrity mismatch")
    return {
        "role": key,
        "path": relative,
        "schema_version": str(item.get("schema_version", "unknown")),
        "bytes": record["bytes"],
        "sha256": record["sha256"],
        "media_type": item.get("media_type"),
    }


def _validate_terrain_package(root: Path, directory: str) -> None:
    from scripts.world.validate_citywide_terrain import (
        CitywideTerrainValidationError,
        validate_citywide_terrain,
    )

    try:
        validate_citywide_terrain(root / _safe_path(directory, "terrain package directory"))
    except CitywideTerrainValidationError as error:
        raise WorldPackageManifestError(f"Citywide terrain payload validation failed: {error}") from error


def _terrain_datum_contract(terrain: dict[str, Any]) -> dict[str, Any]:
    if terrain.get("type") != "STLCitywideTerrainGrid":
        raise WorldPackageManifestError("Unsupported citywide terrain package type")
    schema_version = terrain.get("schema_version")
    frame = terrain.get("preview_frame", {})
    if not isinstance(frame, dict):
        raise WorldPackageManifestError("Terrain preview frame must be a JSON object")
    anchor = frame.get("anchor", {})
    if not isinstance(anchor, dict):
        raise WorldPackageManifestError("Terrain datum anchor must be a JSON object")
    limitations = terrain.get("limitations", [])
    if not isinstance(limitations, list) or any(not isinstance(item, str) for item in limitations):
        raise WorldPackageManifestError("Terrain limitations must be a list of text entries")
    anchor_source = frame.get("anchor_source") or anchor.get("source")
    if anchor_source != "Library of Congress HAER MO-40" or anchor.get("source") != anchor_source:
        raise WorldPackageManifestError("Terrain datum must retain the Gateway Arch HAER site-level source")
    if schema_version == "1.0.0":
        if frame.get("status") != "provisional_not_production_world_origin":
            raise WorldPackageManifestError("Terrain schema 1.0.0 must remain explicitly provisional")
        if terrain.get("anchor_elevation_is_vertical_normalization_only") is not True:
            raise WorldPackageManifestError("Terrain schema 1.0.0 must identify its anchor elevation as normalization only")
        if not any(
            isinstance(item, str) and "provisional HAER site locator" in item and "not the surveyed Arch midpoint" in item
            for item in limitations
        ):
            raise WorldPackageManifestError("Provisional terrain must retain its non-survey limitation")
        origin_status = "provisional_game_coordinate_datum"
        precision_class = "site_level_locator"
        survey_control = False
        vertical_base = "relative_to_anchor_elevation_metres"
        vertical_normalization_only = True
        registration_status = "legacy_registration_unstated"
    elif schema_version == "1.1.0":
        if frame.get("status") != "adopted_game_coordinate_datum":
            raise WorldPackageManifestError("Terrain schema 1.1.0 must explicitly declare its adopted game datum")
        precision_class = frame.get("anchor_precision_class")
        survey_control = frame.get("survey_control")
        vertical_base = terrain.get("vertical_base")
        if precision_class != "site_level_locator" or survey_control is not False or vertical_base != "relative_to_game_coordinate_datum_elevation":
            raise WorldPackageManifestError("Adopted terrain datum precision/survey/vertical contract is invalid")
        expected_registration = {
            "grid_registration": "pixel_center",
            "origin_reference": "centre_of_sample_at_row_0_column_0",
            "row_order": "north_to_south",
            "column_order": "west_to_east",
            "array_order": "C_row_major",
        }
        for key, expected in expected_registration.items():
            if terrain.get(key) != expected:
                raise WorldPackageManifestError(f"Adopted terrain {key} must be {expected}")
        column_step = terrain.get("column_step_east_m")
        row_step = terrain.get("row_step_north_m")
        spacing_east = terrain.get("spacing_east")
        spacing_north = terrain.get("spacing_north")
        if any(
            isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0
            for value in (column_step, spacing_east, spacing_north)
        ):
            raise WorldPackageManifestError("Adopted terrain eastward step and spacing magnitudes must be finite and positive")
        if isinstance(row_step, bool) or not isinstance(row_step, (int, float)) or not math.isfinite(row_step) or row_step >= 0:
            raise WorldPackageManifestError("Adopted terrain northing row step must be finite and negative")
        if not math.isclose(float(spacing_east), float(column_step), rel_tol=0, abs_tol=1e-9) or not math.isclose(float(spacing_north), abs(float(row_step)), rel_tol=0, abs_tol=1e-9):
            raise WorldPackageManifestError("Adopted terrain spacing magnitudes disagree with signed sample steps")
        origin_status = "adopted_game_coordinate_datum"
        vertical_normalization_only = True
        registration_status = "validated_pixel_center_north_to_south_c_row_major"
    else:
        raise WorldPackageManifestError("Unsupported citywide terrain schema version")
    accuracy = frame.get("anchor_transform_accuracy_m")
    if isinstance(accuracy, bool) or not isinstance(accuracy, (int, float)) or not math.isfinite(accuracy) or not 0 <= accuracy <= 5:
        raise WorldPackageManifestError("Terrain coordinate transform accuracy must be known and no worse than 5 m")
    operation = frame.get("anchor_transform_operation")
    grid_hash = frame.get("anchor_transform_grid_manifest_sha256")
    pyproj_version = frame.get("anchor_transform_pyproj_version")
    proj_version = frame.get("anchor_transform_proj_version")
    easting, northing = frame.get("anchor_easting"), frame.get("anchor_northing")
    elevation = terrain.get("anchor_elevation_metres")
    for label, value in (("easting", easting), ("northing", northing), ("anchor elevation", elevation)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise WorldPackageManifestError(f"Terrain {label} is missing or invalid")
    if not isinstance(operation, str) or not operation.strip():
        raise WorldPackageManifestError("Terrain coordinate operation provenance is missing")
    if not isinstance(grid_hash, str) or not SHA256_RE.fullmatch(grid_hash):
        raise WorldPackageManifestError("Terrain transform grid manifest SHA-256 is invalid")
    if not isinstance(pyproj_version, str) or not pyproj_version.strip() or not isinstance(proj_version, str) or not proj_version.strip():
        raise WorldPackageManifestError("Terrain pyproj/PROJ version provenance is missing")
    return {
        "schema_version": schema_version,
        "origin_status": origin_status,
        "precision_class": precision_class,
        "survey_control": survey_control,
        "vertical_base": vertical_base,
        "vertical_normalization_only": vertical_normalization_only,
        "registration_status": registration_status,
        "accuracy_m": float(accuracy),
        "operation": operation,
        "grid_manifest_sha256": grid_hash,
        "pyproj_version": pyproj_version,
        "proj_version": proj_version,
        "easting_m": float(easting),
        "northing_m": float(northing),
        "elevation_m": float(elevation),
        "anchor": anchor,
        "limitations": list(limitations),
    }


def _component(
    *,
    component_id: str,
    kind: str,
    role: str,
    required: bool,
    priority: int,
    schema_version: str,
    manifest_path: str,
    asset_paths: list[str],
    depends_on: list[str],
    runtime_policy: str,
    source: Any = None,
    summary: Any = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    value = {
        "id": component_id,
        "kind": kind,
        "role": role,
        "required": required,
        "runtime_enabled": True,
        "priority": priority,
        "schema_version": schema_version,
        "manifest_path": manifest_path,
        "asset_paths": sorted(set(asset_paths)),
        "depends_on": sorted(set(depends_on)),
        "runtime_policy": runtime_policy,
        "source": source or {},
        "summary": summary or {},
    }
    if extra:
        value.update(extra)
    return value


def build_world_package_manifest(root: Path) -> dict[str, Any]:
    """Create the canonical runtime manifest and refresh the legacy audit manifest."""
    _reject_symlink_tree(root)
    root = root.resolve()
    release = _read_json(root, "world-release.json", "static world release manifest")
    if release.get("type") != "STLStaticWorldRelease" or release.get("schema_version") != "1.0.0":
        raise WorldPackageManifestError("Unsupported base static-world release manifest")
    if release.get("status") != "candidate_incomplete" or release.get("deployable") is not False:
        raise WorldPackageManifestError("Only an explicitly incomplete, non-deployable candidate may be wrapped by this builder")

    layers = release.get("layers")
    if not isinstance(layers, dict):
        raise WorldPackageManifestError("Static-world release is missing its layer inventory")

    terrain_layer = layers.get("terrain", {})
    terrain_directory = _safe_path(terrain_layer.get("directory"), "terrain directory")
    terrain_manifest_path = f"{terrain_directory}/{_safe_path(terrain_layer.get('manifest'), 'terrain manifest')}"
    terrain = _read_json(root, terrain_manifest_path, "citywide terrain manifest")
    _validate_terrain_package(root, terrain_directory)
    datum = _terrain_datum_contract(terrain)
    frame = terrain.get("preview_frame", {})
    coordinate_reference = terrain.get("coordinate_reference", {})
    if (
        coordinate_reference.get("horizontal") != "EPSG:6344"
        or coordinate_reference.get("vertical") != "EPSG:5703"
        or coordinate_reference.get("horizontal_axis_order") != ["east", "north"]
    ):
        raise WorldPackageManifestError("Terrain coordinate reference system or axis order is invalid")
    accuracy = datum["accuracy_m"]
    operation = datum["operation"]
    grid_hash = datum["grid_manifest_sha256"]
    pyproj_version = datum["pyproj_version"]

    identity_path = "citywide-identities.json"
    identity_path_obj = root / identity_path
    if identity_path_obj.is_symlink() or not identity_path_obj.is_file() or identity_path_obj.stat().st_size > MAX_IDENTITY_BYTES:
        raise WorldPackageManifestError("Citywide persistent identity registry is missing, symlinked, or oversized")
    try:
        identity_registry = _strict_json_loads(identity_path_obj.read_text(encoding="utf-8"))
        validate_identity_registry(identity_registry)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError, IdentityError) as error:
        raise WorldPackageManifestError(f"Citywide persistent identity registry is invalid: {error}") from error
    if (
        identity_registry.get("type") != "STLWorldIdentityRegistry"
        or identity_registry.get("schema_version") != "1.3.0"
        or identity_registry.get("registry_id") != "stl:saint-louis"
        or identity_registry.get("release_id") != release.get("release_id")
    ):
        raise WorldPackageManifestError("World package requires the matching Saint Louis identity registry schema 1.3.0")

    identity_report = _read_json(root, "citywide-identity-build-report.json", "citywide identity build report")
    if (
        identity_report.get("type") != "STLCitywideIdentityBuildReport"
        or identity_report.get("release_id") != release.get("release_id")
        or identity_report.get("validation", {}).get("identity_registry_valid") is not True
    ):
        raise WorldPackageManifestError("Citywide identity build report does not validate this release")

    preview = _read_json(root, "map-manifest.json", "downtown preview source manifest")
    if preview.get("type") != "STLMapAssetManifest":
        raise WorldPackageManifestError("Downtown preview source manifest has an unsupported type")
    preview_crs = preview.get("coordinate_reference", {})
    if preview_crs.get("horizontal") != "EPSG:6344" or preview_crs.get("axis_order") != ["east", "north"]:
        raise WorldPackageManifestError("Downtown detail is not in the shared EPSG:6344 east/north frame")
    preview_anchor = preview.get("preview_frame", {}).get("anchor", {})
    terrain_anchor = frame.get("anchor", {})
    if (
        preview_anchor.get("source") != "Library of Congress HAER MO-40"
        or terrain_anchor.get("source") != "Library of Congress HAER MO-40"
        or not math.isclose(float(preview_anchor.get("latitude", float("nan"))), float(terrain_anchor.get("latitude", float("nan"))), abs_tol=1e-8)
        or not math.isclose(float(preview_anchor.get("longitude", float("nan"))), float(terrain_anchor.get("longitude", float("nan"))), abs_tol=1e-8)
    ):
        raise WorldPackageManifestError("Downtown detail anchor does not match the adopted HAER game datum")

    preview_assets = preview.get("assets", {})
    preview_terrain_ref = _asset_ref_from_preview(root, preview_assets, "terrain_header")
    preview_terrain_header = _read_json(root, preview_terrain_ref["path"], "downtown preview terrain header")
    preview_terrain_frame = preview_terrain_header.get("preview_frame", {})
    preview_anchor_easting = preview_terrain_frame.get("anchor_easting")
    preview_anchor_northing = preview_terrain_frame.get("anchor_northing")
    if (
        isinstance(preview_anchor_easting, bool) or not isinstance(preview_anchor_easting, (int, float))
        or isinstance(preview_anchor_northing, bool) or not isinstance(preview_anchor_northing, (int, float))
        or not math.isclose(float(preview_anchor_easting), float(frame["anchor_easting"]), abs_tol=0.01)
        or not math.isclose(float(preview_anchor_northing), float(frame["anchor_northing"]), abs_tol=0.01)
    ):
        raise WorldPackageManifestError("Downtown preview projected anchor does not align with the citywide game datum")
    detail_roles = ("buildings", "roads", "connectors", "semantic_graph")
    detail_refs = [_asset_ref_from_preview(root, preview_assets, key) for key in detail_roles]
    detail_manifest = {
        "type": "STLRegionalDetailComponent",
        "schema_version": "1.0.0",
        "component_id": "downtown_detail",
        "source_manifest_sha256": _sha256_file(root / "map-manifest.json"),
        "source_frame_status": preview.get("preview_frame", {}).get("status"),
        "alignment_policy": "Shared HAER site-level locator and EPSG:6344 frame; regional preview geometry is not survey control.",
        "coordinate_reference": {"horizontal": "EPSG:6344", "axis_order": ["east", "north"], "units": "metres"},
        "projected_anchor_alignment": "matches_citywide_game_coordinate_datum",
        "preview_projected_anchor_m": {"easting": float(preview_anchor_easting), "northing": float(preview_anchor_northing)},
        "anchor": {
            "name": preview_anchor.get("name"),
            "source": preview_anchor.get("source"),
            "latitude": preview_anchor.get("latitude"),
            "longitude": preview_anchor.get("longitude"),
            "precision_class": "site_level_locator",
            "survey_control": False,
        },
        "priority": 100,
        "coverage": {"scope_id": "stl-arch-downtown-preview", "method": "derive_from_feature_geometry"},
        "identity_registry_component_id": "persistent_identities",
        "identity_policy": "use_unified_registry_ignore_embedded_preview_registry",
        "ignored_source_asset_keys": ["identities", "terrain_header", "terrain_data"],
        "terrain_component_id": "terrain",
        "terrain_policy": "use_citywide_terrain_ignore_preview_terrain",
        "asset_refs": detail_refs,
    }
    _write_json(root / "downtown-detail.json", detail_manifest)

    components: list[dict[str, Any]] = []
    for layer_id, kind in LAYER_KINDS.items():
        layer = layers.get(layer_id)
        if not isinstance(layer, dict):
            raise WorldPackageManifestError(f"Base release is missing required layer metadata: {layer_id}")
        directory = _safe_path(layer.get("directory"), f"{layer_id} directory")
        manifest_name = _safe_path(layer.get("manifest"), f"{layer_id} manifest")
        manifest_path = f"{directory}/{manifest_name}"
        layer_manifest = _read_json(root, manifest_path, f"{layer_id} component manifest")
        role, required, priority, dependencies, policy = LAYER_POLICIES[layer_id]
        components.append(_component(
            component_id=layer_id,
            kind=kind,
            role=role,
            required=required,
            priority=priority,
            schema_version=str(layer_manifest.get("schema_version", "unknown")),
            manifest_path=manifest_path,
            asset_paths=_files_under(root, directory),
            depends_on=dependencies,
            runtime_policy=policy,
            source=layer.get("source", layer_manifest.get("source", {})),
            summary=layer.get("summary", layer_manifest.get("summary", {})),
        ))

    identity_record = _file_record(root, identity_path)
    components.append(_component(
        component_id="persistent_identities",
        kind="persistent_identity_registry",
        role="identity_authority",
        required=True,
        priority=0,
        schema_version="1.3.0",
        manifest_path=identity_path,
        asset_paths=[identity_path],
        depends_on=[],
        runtime_policy="Canonical persistent identity authority for every source-derived feature and semantic place.",
        source={"registry_id": identity_registry.get("registry_id"), "release_id": identity_registry.get("release_id")},
        summary={"identity_count": len(identity_registry.get("entries", [])), "feature_binding_count": len(identity_registry.get("feature_bindings", []))},
        extra={"asset_sha256": identity_record["sha256"]},
    ))
    detail_asset_paths = ["downtown-detail.json", *[item["path"] for item in detail_refs]]
    components.append(_component(
        component_id="downtown_detail",
        kind="regional_detail",
        role="regional_detail_override",
        required=False,
        priority=100,
        schema_version="1.0.0",
        manifest_path="downtown-detail.json",
        asset_paths=detail_asset_paths,
        depends_on=["terrain", "buildings", "roads", "persistent_identities"],
        runtime_policy="Higher-detail downtown geometry overrides citywide buildings/roads within its derived coverage; use the unified identity registry and citywide terrain.",
        source={"source_manifest_path": "map-manifest.json", "source_manifest_sha256": detail_manifest["source_manifest_sha256"]},
        summary=preview.get("summary", {}),
        extra={"override_targets": ["buildings", "roads"], "identity_registry_component_id": "persistent_identities"},
    ))

    components.sort(key=lambda item: item["id"])
    all_paths = sorted({path for component in components for path in component["asset_paths"]})
    if len(all_paths) > MAX_ASSET_COUNT:
        raise WorldPackageManifestError("World package exceeds the runtime asset count limit")
    assets = [_file_record(root, path) for path in all_paths]
    total_bytes = sum(item["bytes"] for item in assets)
    if total_bytes > MAX_TOTAL_ASSET_BYTES:
        raise WorldPackageManifestError("World package exceeds the total runtime asset byte limit")
    if any(path.startswith("citywide-address-search/") for path in all_paths):
        raise WorldPackageManifestError("Address search is not a runtime world-package component")

    origin = {
        "name": "Gateway Arch site-level locator (provisional game datum)" if datum["origin_status"] == "provisional_game_coordinate_datum" else "Gateway Arch site-level locator (adopted game datum)",
        "source": "Library of Congress HAER MO-40",
        "source_url": datum["anchor"].get("source_url", "https://www.loc.gov/item/mo1124/"),
        "precision_class": datum["precision_class"],
        "survey_control": datum["survey_control"],
        "projected_easting_m": datum["easting_m"],
        "projected_northing_m": datum["northing_m"],
        "vertical_normalization_elevation_m": datum["elevation_m"],
        "vertical_base": datum["vertical_base"],
        "vertical_normalization_only": datum["vertical_normalization_only"],
        "source_terrain_schema_version": datum["schema_version"],
        "source_frame_status": frame.get("status"),
        "transform_accuracy_m": accuracy,
        "transform_operation": operation,
        "transform_grid_manifest_sha256": grid_hash,
        "pyproj_version": pyproj_version,
        "proj_version": datum["proj_version"],
        "limitations": datum["limitations"],
    }
    release_audit_record = _file_record(root, "world-release.json")
    report_record = _file_record(root, "citywide-identity-build-report.json")
    preview_manifest_record = _file_record(root, "map-manifest.json")
    preview_ignored_refs = [
        _asset_ref_from_preview(root, preview_assets, key)
        for key in ("identities", "terrain_header", "terrain_data")
    ]
    preview_ignored_records = [_file_record(root, item["path"]) for item in preview_ignored_refs]
    audit_artifacts = [release_audit_record, report_record, preview_manifest_record, *preview_ignored_records]
    # The report and old preview sidecars are audit-only, never runtime components.
    audit_artifacts = {item["path"]: item for item in audit_artifacts}
    audit_artifacts = [audit_artifacts[key] for key in sorted(audit_artifacts)]

    source_artifacts = release.get("source_artifacts", {})
    build_provenance = {
        "release_id": release["release_id"],
        "source_artifacts": source_artifacts,
        "pipeline": release.get("pipeline", {}),
    }
    manifest = {
        "type": PACKAGE_TYPE,
        "schema_version": PACKAGE_SCHEMA,
        "package_id": "stl-saint-louis-world",
        "world_id": "stl:saint-louis",
        "release_id": release["release_id"],
        "build_id": None,
        "build_identity": {
            "algorithm": "SHA-256",
            "canonicalization": "RFC8785-JCS",
            "excluded_fields": ["build_id"],
        },
        "status": release.get("status"),
        "deployable": False,
        "coverage": {
            "scope_id": "stl-city-of-st-louis",
            "definition": "Playable source coverage represented by component manifests and tile indexes; not a legal boundary or metropolitan coverage claim.",
            "context_policy": "Do not infer metropolitan coverage; each component retains its own source extent and provenance.",
        },
        "coordinate_frame": {
            "frame_id": "stl:epsg6344:haer-site-game-datum:v1",
            "horizontal_crs": "EPSG:6344",
            "vertical_crs": "EPSG:5703",
            "linear_unit": "metre",
            "axis_order": ["east", "north", "up"],
            "origin_status": datum["origin_status"],
            "origin": origin,
        },
        "components": components,
        "assets": assets,
        "asset_count": len(assets),
        "total_asset_bytes": total_bytes,
        "compatibility": {
            "minimum_importer_version": None,
            "importer_status": "not_implemented",
            "identity_registry_schema": "1.3.0",
            "save_compatibility_policy": "Exact release_id and build_id required unless an explicit tested migration is supplied.",
            "unknown_required_component_schema": "hard_error",
        },
        "features": {
            "address_lookup": False,
            "gameplay_overlay_included": False,
            "executable_content_included": False,
            "multiplayer_included": False,
        },
        "quality_gates": {
            "candidate_status": release.get("status"),
            "deployable": False,
            "identity_registry_valid": True,
            "coordinate_frame_status": datum["origin_status"],
            "coordinate_registration": datum["registration_status"],
            "terrain_downtown_alignment": "pending_unity_visual_fixture",
            "osm_poi_summary_reconciliation": identity_report.get("summary_reconciliation", {}),
            "road_identity_continuity": identity_report.get("road_continuity", {}),
            "building_cross_source_aliasing": "withheld_pending_match_method_confidence_and_uniqueness_evidence",
            "residential_estimates": "approximate_non_authoritative",
            "building_visual_appearance": "not_yet_packaged; source footprints and semantic context only, with no approved facade/roof/archetype profile contract yet",
            "bridge_inventory": "road_linked_metadata_not_independent_verified_geometry",
            "withheld_layers": {key: value for key, value in release.get("layers", {}).items() if isinstance(value, dict) and value.get("status", "").startswith("withheld")},
        },
        "provenance": build_provenance,
        "release_audit_manifest": release_audit_record,
        "audit_artifacts": audit_artifacts,
        "excluded_runtime_artifacts": [
            {"path_prefix": "citywide-address-search/", "reason": "Address lookup is not a game capability and is excluded from the Unity world package."},
            {"path": preview_assets["identities"]["file"], "reason": "Superseded by the unified citywide persistent identity registry."},
            {"path": preview_assets["terrain_header"]["file"], "reason": "Superseded by the citywide terrain component."},
            {"path": preview_assets["terrain_data"]["file"], "reason": "Superseded by the citywide terrain component."},
        ],
    }
    # Refresh the legacy audit manifest after adding the identity and downtown-detail assets.
    release["assets"] = [
        _file_record(root, path)
        for path in sorted(
            item.relative_to(root).as_posix()
            for item in root.rglob("*")
            if item.is_file() and not item.is_symlink()
            and item.relative_to(root).as_posix() not in {"world-release.json", "world-release.sha256", "SHA256SUMS.txt", "world-package.json", "world-package.sha256"}
        )
    ]
    release["asset_count"] = len(release["assets"])
    release["total_asset_bytes"] = sum(item["bytes"] for item in release["assets"])
    release.setdefault("layers", {})["persistent_identities"] = {
        "status": "included",
        "manifest": identity_path,
        "schema_version": "1.3.0",
        "identity_count": len(identity_registry.get("entries", [])),
        "feature_binding_count": len(identity_registry.get("feature_bindings", [])),
        "report": "citywide-identity-build-report.json",
    }
    release["layers"]["downtown_detail"] = {
        "status": "included_regional_detail_override",
        "manifest": "downtown-detail.json",
        "priority": 100,
        "identity_registry_component_id": "persistent_identities",
        "terrain_component_id": "terrain",
    }
    release.setdefault("coordinate_reference", {})["world_origin_status"] = datum["origin_status"]
    _write_json(root / "world-release.json", release)
    # The audit manifest hash changed when its inventory was refreshed; bind it in the package envelope.
    manifest["release_audit_manifest"] = _file_record(root, "world-release.json")
    manifest["audit_artifacts"] = [
        manifest["release_audit_manifest"],
        _file_record(root, "citywide-identity-build-report.json"),
        _file_record(root, "map-manifest.json"),
        *preview_ignored_records,
    ]
    manifest["audit_artifacts"] = sorted({item["path"]: item for item in manifest["audit_artifacts"]}.values(), key=lambda item: item["path"])
    # Hash only after every package field, including the refreshed legacy audit
    # manifest digest and complete audit-artifact inventory, has reached its final value.
    manifest["build_id"] = _canonical_hash({key: value for key, value in manifest.items() if key != "build_id"})
    _write_json(root / "world-package.json", manifest)
    return manifest


def validate_world_package(root: Path) -> dict[str, Any]:
    _reject_symlink_tree(root)
    root = root.resolve()
    manifest = _read_json(root, "world-package.json", "world package manifest")
    if manifest.get("type") != PACKAGE_TYPE or manifest.get("schema_version") != PACKAGE_SCHEMA:
        raise WorldPackageManifestError("Unsupported STLWorldPackageManifest type/schema")
    if manifest.get("build_identity") != {
        "algorithm": "SHA-256",
        "canonicalization": "RFC8785-JCS",
        "excluded_fields": ["build_id"],
    }:
        raise WorldPackageManifestError("World package build identity canonicalization contract is invalid")
    if manifest.get("deployable") is not False or manifest.get("status") != "candidate_incomplete":
        raise WorldPackageManifestError("This candidate envelope must remain explicitly non-deployable")
    if manifest.get("package_id") != "stl-saint-louis-world" or manifest.get("world_id") != "stl:saint-louis":
        raise WorldPackageManifestError("World package identity is invalid")
    if not isinstance(manifest.get("release_id"), str) or not manifest["release_id"] or not isinstance(manifest.get("build_id"), str) or not SHA256_RE.fullmatch(manifest["build_id"]):
        raise WorldPackageManifestError("World package release/build identity is invalid")
    features = manifest.get("features", {})
    if features.get("address_lookup") is not False or features.get("gameplay_overlay_included") is not False or features.get("executable_content_included") is not False or features.get("multiplayer_included") is not False:
        raise WorldPackageManifestError("Address lookup, gameplay overlays, and executable content must remain outside this base package")
    if (root / "citywide-address-search").exists():
        raise WorldPackageManifestError("Address-search files must be removed from the Unity package archive")

    frame = manifest.get("coordinate_frame", {})
    origin = frame.get("origin", {})
    if (
        frame.get("frame_id") != "stl:epsg6344:haer-site-game-datum:v1"
        or frame.get("horizontal_crs") != "EPSG:6344"
        or frame.get("vertical_crs") != "EPSG:5703"
        or frame.get("axis_order") != ["east", "north", "up"]
        or origin.get("source") != "Library of Congress HAER MO-40"
        or origin.get("precision_class") != "site_level_locator"
        or origin.get("survey_control") is not False
        or origin.get("vertical_normalization_only") is not True
        or origin.get("source_terrain_schema_version") not in {"1.0.0", "1.1.0"}
        or origin.get("source_frame_status") not in {"provisional_not_production_world_origin", "adopted_game_coordinate_datum"}
        or origin.get("vertical_base") not in {"relative_to_anchor_elevation_metres", "relative_to_game_coordinate_datum_elevation"}
        or frame.get("origin_status") not in {"provisional_game_coordinate_datum", "adopted_game_coordinate_datum"}
    ):
        raise WorldPackageManifestError("World package coordinate frame is invalid")
    quality_gates = manifest.get("quality_gates", {})
    expected_registration_status = "validated_pixel_center_north_to_south_c_row_major" if origin.get("source_terrain_schema_version") == "1.1.0" else "legacy_registration_unstated"
    if (
        quality_gates.get("coordinate_frame_status") != frame.get("origin_status")
        or quality_gates.get("coordinate_registration") != expected_registration_status
        or quality_gates.get("terrain_downtown_alignment") != "pending_unity_visual_fixture"
    ):
        raise WorldPackageManifestError("World package coordinate quality gates do not match the source terrain registration contract")
    if not isinstance(origin.get("transform_operation"), str) or not origin["transform_operation"].strip():
        raise WorldPackageManifestError("World package coordinate transform operation is missing")
    if not isinstance(origin.get("transform_grid_manifest_sha256"), str) or not SHA256_RE.fullmatch(origin["transform_grid_manifest_sha256"]):
        raise WorldPackageManifestError("World package transform grid manifest hash is invalid")
    if not isinstance(origin.get("pyproj_version"), str) or not origin["pyproj_version"].strip() or not isinstance(origin.get("proj_version"), str) or not origin["proj_version"].strip():
        raise WorldPackageManifestError("World package pyproj/PROJ version provenance is missing")
    accuracy = origin.get("transform_accuracy_m")
    if isinstance(accuracy, bool) or not isinstance(accuracy, (int, float)) or not math.isfinite(accuracy) or not 0 <= accuracy <= 5:
        raise WorldPackageManifestError("World package coordinate transform accuracy is invalid")

    compatibility = manifest.get("compatibility", {})
    if compatibility.get("importer_status") != "not_implemented" or compatibility.get("minimum_importer_version") is not None or compatibility.get("identity_registry_schema") != "1.3.0":
        raise WorldPackageManifestError("World package importer/compatibility contract is inconsistent")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or len(assets) > MAX_ASSET_COUNT or len(assets) != manifest.get("asset_count"):
        raise WorldPackageManifestError("World package asset inventory is invalid")
    asset_map: dict[str, dict[str, Any]] = {}
    casefold_paths: dict[str, str] = {}
    total_bytes = 0
    for item in assets:
        if not isinstance(item, dict):
            raise WorldPackageManifestError("World package asset entry must be an object")
        path = _safe_path(item.get("path"), "runtime asset path")
        if path.startswith("citywide-address-search/") or path in asset_map:
            raise WorldPackageManifestError("World package contains an address-search or duplicate runtime asset")
        folded = path.casefold()
        if folded in casefold_paths and casefold_paths[folded] != path:
            raise WorldPackageManifestError("World package contains paths that collide on case-insensitive filesystems")
        casefold_paths[folded] = path
        size = item.get("bytes")
        digest = item.get("sha256")
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0 or size > MAX_ASSET_BYTES or not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
            raise WorldPackageManifestError(f"World package asset metadata is invalid: {path}")
        asset_map[path] = item
        total_bytes += size
    if total_bytes != manifest.get("total_asset_bytes") or total_bytes > MAX_TOTAL_ASSET_BYTES:
        raise WorldPackageManifestError("World package total asset bytes do not reconcile")

    components = manifest.get("components")
    if not isinstance(components, list) or not components:
        raise WorldPackageManifestError("World package must declare components")
    component_map: dict[str, dict[str, Any]] = {}
    union_paths: set[str] = set()
    for component in components:
        if not isinstance(component, dict):
            raise WorldPackageManifestError("World package component must be an object")
        component_id = component.get("id")
        if not isinstance(component_id, str) or not component_id or component_id in component_map:
            raise WorldPackageManifestError("World package component IDs must be unique non-empty strings")
        if component.get("kind") == "address_search" or component.get("runtime_enabled") is not True:
            raise WorldPackageManifestError("Unsupported or disabled component is declared as runtime content")
        if not isinstance(component.get("kind"), str) or not component["kind"] or not isinstance(component.get("schema_version"), str) or not component["schema_version"]:
            raise WorldPackageManifestError(f"Component {component_id} kind/schema is invalid")
        if not isinstance(component.get("required"), bool) or isinstance(component.get("priority"), bool) or not isinstance(component.get("priority"), int):
            raise WorldPackageManifestError(f"Component {component_id} required/priority metadata is invalid")
        paths = component.get("asset_paths")
        if not isinstance(paths, list) or not paths:
            raise WorldPackageManifestError(f"Component {component_id} has no asset paths")
        normalized = [_safe_path(path, f"component {component_id} asset path") for path in paths]
        if len(normalized) != len(set(normalized)):
            raise WorldPackageManifestError(f"Component {component_id} repeats an asset path")
        manifest_path = _safe_path(component.get("manifest_path"), f"component {component_id} manifest path")
        if manifest_path not in normalized:
            raise WorldPackageManifestError(f"Component {component_id} manifest is not in its asset paths")
        for path in normalized:
            if path not in asset_map:
                raise WorldPackageManifestError(f"Component {component_id} references an undeclared runtime asset: {path}")
            suffix = Path(path).suffix.lower()
            if suffix in {".exe", ".dll", ".so", ".dylib", ".cs", ".js", ".mjs", ".cjs", ".ts", ".py", ".ps1", ".bat", ".cmd", ".sh", ".wasm", ".jar", ".class", ".shader", ".compute", ".asmdef", ".c", ".cpp", ".h", ".go", ".rs"}:
                raise WorldPackageManifestError(f"Executable or source-code asset is forbidden in world package: {path}")
            union_paths.add(path)
        if component_id != "persistent_identities":
            component_manifest = _read_json(root, manifest_path, f"component {component_id} manifest")
            if str(component_manifest.get("schema_version")) != component["schema_version"]:
                raise WorldPackageManifestError(f"Component {component_id} schema does not match its manifest")
        component_map[component_id] = component
    if union_paths != set(asset_map):
        raise WorldPackageManifestError("Runtime asset inventory must equal the union of component asset paths")

    allowed_kinds = set(LAYER_KINDS.values()) | {"persistent_identity_registry", "regional_detail", "optional_extension"}
    required_component_ids = {"terrain", "buildings", "roads", "green_space", "water", "persistent_identities", "downtown_detail"}
    allowed_component_ids = required_component_ids | {"bridges", "business_semantics", "residential_estimates"}
    unknown_component_ids = set(component_map) - allowed_component_ids
    if not required_component_ids.issubset(component_map):
        raise WorldPackageManifestError("World package component set is missing required components")
    for unknown_id in unknown_component_ids:
        extension = component_map[unknown_id]
        if extension.get("kind") != "optional_extension" or extension.get("required") is not False or extension.get("skip_if_unsupported") is not True:
            raise WorldPackageManifestError(f"Unknown component {unknown_id} is not explicitly declared as a skippable optional extension")
    for layer_id, expected_kind in LAYER_KINDS.items():
        if layer_id in component_map and component_map[layer_id].get("kind") != expected_kind:
            raise WorldPackageManifestError(f"Component {layer_id} has an invalid kind")
    if component_map["persistent_identities"].get("kind") != "persistent_identity_registry" or component_map["downtown_detail"].get("kind") != "regional_detail":
        raise WorldPackageManifestError("Persistent identity and downtown detail component kinds are invalid")
    for component_id, component in component_map.items():
        if component["kind"] not in allowed_kinds:
            raise WorldPackageManifestError(f"Component {component_id} uses an unsupported kind")
        dependencies = component.get("depends_on", [])
        if not isinstance(dependencies, list) or len(dependencies) != len(set(dependencies)) or any(dep not in component_map for dep in dependencies):
            raise WorldPackageManifestError(f"Component {component_id} has an unknown or duplicate dependency")
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(component_id: str) -> None:
        if component_id in visiting:
            raise WorldPackageManifestError("World package component dependency graph contains a cycle")
        if component_id in visited:
            return
        visiting.add(component_id)
        for dependency in component_map[component_id].get("depends_on", []):
            visit(dependency)
        visiting.remove(component_id)
        visited.add(component_id)

    for component_id in component_map:
        visit(component_id)

    if "persistent_identities" not in component_map or "downtown_detail" not in component_map or "terrain" not in component_map:
        raise WorldPackageManifestError("World package is missing a required identity, terrain, or downtown detail component")
    identity_component = component_map["persistent_identities"]
    if identity_component.get("schema_version") != "1.3.0" or identity_component.get("manifest_path") != "citywide-identities.json":
        raise WorldPackageManifestError("World package identity component must use citywide registry schema 1.3.0")
    registry_path = root / identity_component["manifest_path"]
    registry = _read_json(root, identity_component["manifest_path"], "runtime identity registry", MAX_IDENTITY_BYTES)
    try:
        validate_identity_registry(registry)
    except IdentityError as error:
        raise WorldPackageManifestError(f"Runtime identity registry validation failed: {error}") from error
    if registry.get("schema_version") != "1.3.0" or registry.get("registry_id") != "stl:saint-louis" or registry.get("release_id") != manifest.get("release_id"):
        raise WorldPackageManifestError("Runtime identity registry schema, world, or release identity mismatch")
    if identity_component.get("asset_sha256") != asset_map[identity_component["manifest_path"]]["sha256"]:
        raise WorldPackageManifestError("Runtime identity registry component checksum binding is inconsistent")
    terrain_component = component_map["terrain"]
    terrain_manifest = _read_json(root, terrain_component["manifest_path"], "runtime citywide terrain manifest")
    _validate_terrain_package(root, PurePosixPath(terrain_component["manifest_path"]).parent.as_posix())
    terrain_frame = terrain_manifest.get("preview_frame", {})
    terrain_anchor = terrain_frame.get("anchor", {})
    terrain_datum = _terrain_datum_contract(terrain_manifest)
    if (
        terrain_manifest.get("coordinate_reference", {}).get("horizontal") != frame.get("horizontal_crs")
        or terrain_manifest.get("coordinate_reference", {}).get("vertical") != frame.get("vertical_crs")
        or terrain_datum.get("vertical_base") != origin.get("vertical_base")
        or terrain_datum.get("origin_status") != frame.get("origin_status")
        or terrain_datum.get("schema_version") != origin.get("source_terrain_schema_version")
        or terrain_frame.get("status") != origin.get("source_frame_status")
        or terrain_datum.get("vertical_normalization_only") is not origin.get("vertical_normalization_only")
        or terrain_datum.get("registration_status") != quality_gates.get("coordinate_registration")
        or terrain_datum.get("limitations") != origin.get("limitations")
        or terrain_datum.get("precision_class") != origin.get("precision_class")
        or terrain_datum.get("survey_control") is not origin.get("survey_control")
        or not math.isclose(terrain_datum.get("easting_m", float("nan")), float(origin.get("projected_easting_m", float("nan"))), abs_tol=0.01)
        or not math.isclose(terrain_datum.get("northing_m", float("nan")), float(origin.get("projected_northing_m", float("nan"))), abs_tol=0.01)
        or not math.isclose(terrain_datum.get("elevation_m", float("nan")), float(origin.get("vertical_normalization_elevation_m", float("nan"))), abs_tol=0.001)
        or terrain_datum.get("operation") != origin.get("transform_operation")
        or terrain_datum.get("grid_manifest_sha256") != origin.get("transform_grid_manifest_sha256")
        or terrain_datum.get("pyproj_version") != origin.get("pyproj_version")
        or terrain_datum.get("proj_version") != origin.get("proj_version")
        or terrain_anchor.get("source") != origin.get("source")
    ):
        raise WorldPackageManifestError("World package coordinate frame does not match the citywide terrain header")
    detail_component = component_map["downtown_detail"]
    if detail_component.get("manifest_path") != "downtown-detail.json" or "persistent_identities" not in detail_component.get("depends_on", []):
        raise WorldPackageManifestError("Downtown detail must use the unified persistent identity registry")
    detail_manifest = _read_json(root, "downtown-detail.json", "downtown detail component manifest")
    detail_anchor = detail_manifest.get("preview_projected_anchor_m", {})
    package_origin = frame.get("origin", {})
    if (
        detail_manifest.get("identity_registry_component_id") != "persistent_identities"
        or detail_manifest.get("terrain_component_id") != "terrain"
        or set(detail_manifest.get("ignored_source_asset_keys", [])) != {"identities", "terrain_header", "terrain_data"}
        or detail_manifest.get("source_manifest_sha256") != next((item.get("sha256") for item in manifest.get("audit_artifacts", []) if item.get("path") == "map-manifest.json"), None)
        or detail_manifest.get("projected_anchor_alignment") != "matches_citywide_game_coordinate_datum"
        or not math.isclose(float(detail_anchor.get("easting", float("nan"))), float(package_origin.get("projected_easting_m", float("nan"))), abs_tol=0.01)
        or not math.isclose(float(detail_anchor.get("northing", float("nan"))), float(package_origin.get("projected_northing_m", float("nan"))), abs_tol=0.01)
    ):
        raise WorldPackageManifestError("Downtown detail must ignore embedded preview identities/terrain and bind its source manifest")
    detail_refs = detail_manifest.get("asset_refs", [])
    if not isinstance(detail_refs, list) or {item.get("path") for item in detail_refs if isinstance(item, dict)} != set(detail_component["asset_paths"]) - {"downtown-detail.json"}:
        raise WorldPackageManifestError("Downtown detail asset references do not match its runtime component assets")
    for reference in detail_refs:
        if not isinstance(reference, dict) or reference.get("path") not in asset_map:
            raise WorldPackageManifestError("Downtown detail contains an undeclared asset reference")
        declared = asset_map[reference["path"]]
        if reference.get("bytes") != declared["bytes"] or reference.get("sha256") != declared["sha256"]:
            raise WorldPackageManifestError("Downtown detail asset reference checksum/size mismatch")
    if any(path.startswith("citywide-address-search/") for path in asset_map):
        raise WorldPackageManifestError("Address-search assets are forbidden in the Unity runtime package")

    for path, item in asset_map.items():
        record = _file_record(root, path)
        if record["bytes"] != item["bytes"] or record["sha256"] != item["sha256"]:
            raise WorldPackageManifestError(f"Runtime asset integrity mismatch: {path}")

    audit_artifacts = manifest.get("audit_artifacts", [])
    if not isinstance(audit_artifacts, list):
        raise WorldPackageManifestError("Audit artifact list is invalid")
    audit_paths: set[str] = set()
    for item in audit_artifacts:
        if not isinstance(item, dict):
            raise WorldPackageManifestError("Audit artifact entry must be an object")
        path = _safe_path(item.get("path"), "audit artifact path")
        if path in audit_paths or path in asset_map or path.casefold() in casefold_paths:
            raise WorldPackageManifestError(f"Audit artifact is duplicated or collides with a runtime asset: {path}")
        if path.casefold() in {existing.casefold() for existing in audit_paths}:
            raise WorldPackageManifestError(f"Audit artifacts collide on a case-insensitive filesystem: {path}")
        audit_paths.add(path)
        record = _file_record(root, path)
        if record["bytes"] != item.get("bytes") or record["sha256"] != item.get("sha256"):
            raise WorldPackageManifestError(f"Audit artifact integrity mismatch: {path}")
    release_audit = manifest.get("release_audit_manifest")
    if not isinstance(release_audit, dict) or release_audit.get("path") != "world-release.json":
        raise WorldPackageManifestError("World package must bind the legacy release audit manifest")
    release_audit_record = next((item for item in audit_artifacts if item.get("path") == "world-release.json"), None)
    if release_audit_record is None or release_audit_record != release_audit:
        raise WorldPackageManifestError("Legacy release audit manifest hash is not bound consistently")
    release_manifest = _read_json(root, "world-release.json", "legacy release audit manifest")
    if release_manifest.get("release_id") != manifest.get("release_id") or release_manifest.get("status") != "candidate_incomplete":
        raise WorldPackageManifestError("World package and legacy release manifest identities/status disagree")
    if (
        release_manifest.get("coordinate_reference", {}).get("world_origin_status") != frame.get("origin_status")
        or release_manifest.get("layers", {}).get("address_search", {}).get("status") != "excluded_from_game_package"
    ):
        raise WorldPackageManifestError("Legacy release audit manifest does not reflect the adopted datum and address-search exclusion")
    report = _read_json(root, "citywide-identity-build-report.json", "citywide identity build report")
    if report.get("release_id") != manifest.get("release_id") or report.get("validation", {}).get("identity_registry_valid") is not True:
        raise WorldPackageManifestError("Citywide identity audit report is invalid or belongs to another release")
    release_assets = release_manifest.get("assets", [])
    if not isinstance(release_assets, list):
        raise WorldPackageManifestError("Legacy release asset inventory is invalid")
    declared_release_assets: dict[str, dict[str, Any]] = {}
    release_casefold: dict[str, str] = {}
    for item in release_assets:
        if not isinstance(item, dict):
            raise WorldPackageManifestError("Legacy release asset entry must be an object")
        path = _safe_path(item.get("path"), "legacy release asset path")
        if path in declared_release_assets or path.casefold() in release_casefold:
            raise WorldPackageManifestError("Legacy release asset paths are duplicated or case-colliding")
        declared_release_assets[path] = item
        release_casefold[path.casefold()] = path
    audit_asset_map = {item["path"]: item for item in audit_artifacts if item["path"] != "world-release.json"}
    expected_release_assets = {**asset_map, **audit_asset_map}
    if set(declared_release_assets) != set(expected_release_assets):
        missing = sorted(set(expected_release_assets) - set(declared_release_assets))
        extra = sorted(set(declared_release_assets) - set(expected_release_assets))
        raise WorldPackageManifestError(f"Legacy release inventory does not exactly classify package files; missing={missing[:5]}, extra={extra[:5]}")
    for path, item in expected_release_assets.items():
        if declared_release_assets[path] != item:
            raise WorldPackageManifestError(f"Release asset metadata does not reconcile: {path}")
    if release_manifest.get("asset_count") != len(release_assets) or release_manifest.get("total_asset_bytes") != sum(item["bytes"] for item in release_assets):
        raise WorldPackageManifestError("Legacy release asset count/byte total does not reconcile")
    excluded = manifest.get("excluded_runtime_artifacts", [])
    if not isinstance(excluded, list):
        raise WorldPackageManifestError("Excluded runtime artifact list is invalid")
    for item in excluded:
        if not isinstance(item, dict):
            raise WorldPackageManifestError("Excluded runtime artifact entry is invalid")
        if "path" in item:
            path = _safe_path(item["path"], "excluded artifact path")
            if path in asset_map:
                raise WorldPackageManifestError(f"Excluded artifact is also declared runtime: {path}")
        elif "path_prefix" in item:
            prefix = _safe_path(item["path_prefix"].rstrip("/"), "excluded artifact prefix") + "/"
            if any(path.startswith(prefix) for path in asset_map):
                raise WorldPackageManifestError("Excluded artifact prefix appears in runtime assets")
        else:
            raise WorldPackageManifestError("Excluded runtime artifact must declare path or path_prefix")
    required_audit_paths = {"world-release.json", "citywide-identity-build-report.json", "map-manifest.json"}
    if not required_audit_paths.issubset(audit_paths):
        raise WorldPackageManifestError("Required release, identity, or preview provenance audit artifacts are missing")
    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        raise WorldPackageManifestError("World package build provenance is invalid")
    expected_build_id = _canonical_hash({key: value for key, value in manifest.items() if key != "build_id"})
    if expected_build_id != manifest.get("build_id"):
        raise WorldPackageManifestError("World package build ID does not match its provenance")

    return {
        "valid": True,
        "package_id": manifest["package_id"],
        "release_id": manifest["release_id"],
        "build_id": manifest["build_id"],
        "component_count": len(components),
        "runtime_asset_count": len(assets),
        "runtime_asset_bytes": total_bytes,
        "identity_count": len(registry.get("entries", [])),
        "feature_binding_count": len(registry.get("feature_bindings", [])),
        "address_lookup": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package_root", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        result = validate_world_package(args.package_root)
        if args.report:
            _write_json(args.report, result)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (WorldPackageManifestError, IdentityError, OSError, KeyError, TypeError) as error:
        print(f"ERROR: {error}", flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
