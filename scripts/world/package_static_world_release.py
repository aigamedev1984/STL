#!/usr/bin/env python3
"""Package approved citywide tiles into a deterministic static-world candidate.

This tool never acquires source data. It copies only validated, already-baked
runtime directories from a pinned source-workflow artifact and a committed
downtown preview package. Raw source extracts are deliberately excluded.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any


LAYER_SPECS: tuple[dict[str, str], ...] = (
    {"id": "terrain", "directory": "citywide-terrain", "manifest": "terrain-citywide.json",
     "type": "STLCitywideTerrainGrid", "anchor_kind": "terrain"},
    {"id": "buildings", "directory": "citywide-building-tiles", "manifest": "manifest.json",
     "type": "STLPreviewBuildingTileIndex", "anchor_kind": "projected"},
    {"id": "roads", "directory": "citywide-road-tiles", "manifest": "manifest.json",
     "type": "STLPreviewRoadTileIndex", "anchor_kind": "projected"},
    {"id": "green_space", "directory": "citywide-green-space-tiles", "manifest": "manifest.json",
     "type": "STLCitywideGreenSpaceTileIndex", "anchor_kind": "projected"},
    {"id": "water", "directory": "citywide-water-tiles", "manifest": "manifest.json",
     "type": "STLCitywideWaterTileIndex", "anchor_kind": "projected"},
    {"id": "bridges", "directory": "citywide-bridge-inventory", "manifest": "manifest.json",
     "type": "STLCitywideBridgeInventory", "anchor_kind": "projected"},
)

WITHHELD_LAYERS = {
    "assessor_enrichment": {
        "status": "withheld_pending_redistribution_review",
        "reason": (
            "Assessor-derived parcel-use, parcel geometry, and zoning attributes are excluded. "
            "The current City dataset/GIS terms do not establish a clear redistribution basis."
        ),
    },
    "road_surfaces": {
        "status": "withheld_quality_gate",
        "reason": (
            "The terrain-conformed road-surface replacement has not passed the complete "
            "coverage and production-renderer acceptance gates."
        ),
    },
}


class StaticWorldPackageError(ValueError):
    """Raised when a static-world candidate is incomplete or internally inconsistent."""


def _read_json(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise StaticWorldPackageError(f"Missing {label}: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise StaticWorldPackageError(f"Unable to read {label}: {path}: {error}") from error
    if not isinstance(value, dict):
        raise StaticWorldPackageError(f"{label} root must be a JSON object: {path}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _anchor(manifest: dict[str, Any], kind: str) -> tuple[float, float]:
    frame = manifest.get("preview_frame")
    if not isinstance(frame, dict):
        raise StaticWorldPackageError("Layer manifest is missing preview_frame.")
    if kind == "terrain":
        values = (frame.get("anchor_easting"), frame.get("anchor_northing"))
    else:
        raw = frame.get("anchor_projected_m")
        values = tuple(raw) if isinstance(raw, list) and len(raw) == 2 else ()
    if len(values) != 2:
        raise StaticWorldPackageError("Layer manifest has no valid projected preview anchor.")
    try:
        result = (float(values[0]), float(values[1]))
    except (TypeError, ValueError) as error:
        raise StaticWorldPackageError("Layer preview anchor must contain two numbers.") from error
    if not all(map(lambda value: value == value and abs(value) != float("inf"), result)):
        raise StaticWorldPackageError("Layer preview anchor contains a non-finite value.")
    return result


def _validate_layer(root: Path, spec: dict[str, str]) -> dict[str, Any]:
    directory = root / spec["directory"]
    manifest_path = directory / spec["manifest"]
    manifest = _read_json(manifest_path, spec["id"] + " manifest")
    supported_versions = {"1.0.0", "1.1.0"} if spec["anchor_kind"] == "terrain" else {"1.0.0"}
    if manifest.get("type") != spec["type"] or manifest.get("schema_version") not in supported_versions:
        raise StaticWorldPackageError(
            f"{spec['id']} manifest has unsupported type/schema: "
            f"{manifest.get('type')} / {manifest.get('schema_version')}"
        )
    coordinate_reference = manifest.get("coordinate_reference", {})
    projected = coordinate_reference.get("horizontal") if spec["anchor_kind"] == "terrain" else coordinate_reference.get("projected")
    if projected != "EPSG:6344":
        raise StaticWorldPackageError(f"{spec['id']} is not in EPSG:6344.")
    terrain_validation = None
    if spec["anchor_kind"] == "terrain":
        if coordinate_reference.get("vertical") != "EPSG:5703":
            raise StaticWorldPackageError("Terrain vertical reference must remain EPSG:5703.")
        try:
            try:
                from scripts.world.validate_citywide_terrain import validate_citywide_terrain
            except ModuleNotFoundError:
                from validate_citywide_terrain import validate_citywide_terrain
            terrain_validation = validate_citywide_terrain(directory)
        except (ImportError, ValueError, TypeError, KeyError, OSError) as error:
            raise StaticWorldPackageError(f"Terrain raster contract validation failed: {error}") from error
    else:
        if coordinate_reference.get("units") != "metres" or coordinate_reference.get("axis_order") != ["east", "north"]:
            raise StaticWorldPackageError(f"{spec['id']} coordinate units/axis order are invalid.")
    files = [path for path in directory.rglob("*") if path.is_file()]
    if not files:
        raise StaticWorldPackageError(f"{spec['id']} package is empty.")
    if any(path.is_symlink() for path in directory.rglob("*")):
        raise StaticWorldPackageError(f"{spec['id']} package contains a symbolic link.")
    return {
        "manifest": manifest,
        "anchor": _anchor(manifest, spec["anchor_kind"]),
        "file_count": len(files),
        "bytes": sum(path.stat().st_size for path in files),
        "source": manifest.get("source", {}),
        "summary": manifest.get("summary", {}),
        "terrain_validation": terrain_validation,
    }


def _copy_tree(source: Path, destination: Path, label: str) -> None:
    if not source.is_dir():
        raise StaticWorldPackageError(f"Missing {label} directory: {source}")
    if destination.exists():
        raise StaticWorldPackageError(f"Refusing to overwrite staged directory: {destination}")
    shutil.copytree(source, destination)


def _copy_preview_files(source: Path, destination: Path) -> None:
    if not source.is_dir():
        raise StaticWorldPackageError(f"Missing downtown preview directory: {source}")
    for path in sorted(source.iterdir()):
        if path.is_symlink() or not path.is_file():
            raise StaticWorldPackageError(
                "Downtown preview package must contain only flat regular files; "
                f"unexpected entry: {path.name}"
            )
        shutil.copy2(path, destination / path.name)


def _asset_inventory(output_dir: Path) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for path in sorted(item for item in output_dir.rglob("*") if item.is_file()):
        if path.name in {"world-release.json", "world-release.sha256", "SHA256SUMS.txt"}:
            continue
        relative = path.relative_to(output_dir).as_posix()
        result.append({"path": relative, "bytes": path.stat().st_size, "sha256": _sha256(path)})
    return result


def _write_deterministic_zip(source_dir: Path, archive_path: Path) -> None:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(item for item in source_dir.rglob("*") if item.is_file()):
            relative = path.relative_to(source_dir).as_posix()
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def _validate_open_business_semantics(
    package_dir: Path,
    reference_dir: Path,
    places_root: Path,
    expected_building_index_sha: str,
    expected_osm_manifest_sha: str,
) -> dict[str, Any]:
    manifest = _read_json(package_dir / "manifest.json", "open-source business semantic manifest")
    reference = _read_json(reference_dir / "manifest.json", "business semantic compatibility manifest")
    places_manifest_path = places_root / "manifest.json"
    if not places_manifest_path.is_file():
        raise StaticWorldPackageError("Missing pinned Overture Places snapshot manifest.")
    places_manifest_sha = _sha256(places_manifest_path)
    source = manifest.get("source", {})
    reference_source = reference.get("source", {})
    if manifest.get("type") != "STLCitywideBusinessSemanticIndex" or manifest.get("schema_version") != "1.0.0":
        raise StaticWorldPackageError("Open-source business semantic package has an unsupported schema.")
    if source.get("building_tile_index_sha256") != expected_building_index_sha:
        raise StaticWorldPackageError("Open-source business semantics do not match the selected building tile index.")
    if reference_source.get("building_tile_index_sha256") != expected_building_index_sha:
        raise StaticWorldPackageError("Reference business semantics do not match the selected building tile index.")
    if source.get("places_manifest_sha256") != places_manifest_sha or reference_source.get("places_manifest_sha256") != places_manifest_sha:
        raise StaticWorldPackageError("Business semantics do not use the exact pinned Overture Places snapshot.")
    if source.get("osm_manifest_sha256") != expected_osm_manifest_sha:
        raise StaticWorldPackageError("Business semantics do not use the exact pinned OSM source snapshot.")
    if any(path.is_symlink() for path in package_dir.rglob("*")):
        raise StaticWorldPackageError("Business semantic package contains a symbolic link.")
    if any(key.startswith(("assessor", "zoning")) for key in source):
        raise StaticWorldPackageError("Open-source business package still contains Assessor/zoning source provenance.")
    license_info = manifest.get("license", {})
    if license_info.get("additional_terms") != []:
        raise StaticWorldPackageError("Open-source business package contains unresolved additional license terms.")
    allowed_licenses = {"ODbL-1.0", "CDLA-Permissive-2.0", "Apache-2.0", "CC0-1.0"}
    if not set(license_info.get("source_licenses", [])) <= allowed_licenses:
        raise StaticWorldPackageError("Open-source business package contains an unapproved source license.")
    summary = manifest.get("summary", {})
    if summary.get("buildings_with_assessor_use", 0) != 0 or summary.get("buildings_with_zoning", 0) != 0:
        raise StaticWorldPackageError("Open-source business package contains Assessor-derived use or zoning counts.")
    index_path = package_dir / "business-tile-index.json"
    if not index_path.is_file() or _sha256(index_path) != manifest.get("index_sha256"):
        raise StaticWorldPackageError("Open-source business tile index checksum mismatch.")
    index = _read_json(index_path, "open-source business tile index")
    if (
        index.get("type") != manifest["type"]
        or index.get("schema_version") != manifest["schema_version"]
        or index.get("coordinate_reference") != manifest.get("coordinate_reference")
        or index.get("summary") != summary
        or index.get("tiles") != manifest.get("assets", {}).get("tiles")
    ):
        raise StaticWorldPackageError("Open-source business manifest and tile index disagree.")
    tiles = manifest.get("assets", {}).get("tiles")
    if not isinstance(tiles, list) or not tiles or len(tiles) != summary.get("tile_count"):
        raise StaticWorldPackageError("Open-source business semantic tile inventory is invalid.")
    feature_count = 0
    for tile in tiles:
        asset = tile.get("asset", {})
        relative = Path(str(asset.get("file", "")))
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise StaticWorldPackageError("Business semantic tile path is unsafe.")
        path = package_dir / relative
        if not path.is_file() or path.stat().st_size != asset.get("bytes") or _sha256(path) != asset.get("sha256"):
            raise StaticWorldPackageError(f"Business semantic tile failed integrity validation: {relative}")
        try:
            raw = gzip.decompress(path.read_bytes())
            payload = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise StaticWorldPackageError(f"Business semantic tile is corrupt: {relative}") from error
        if len(raw) != asset.get("uncompressed_bytes") or hashlib.sha256(raw).hexdigest() != asset.get("uncompressed_sha256"):
            raise StaticWorldPackageError(f"Business semantic tile decompressed checksum mismatch: {relative}")
        features = payload.get("features")
        if payload.get("type") != "STLCitywideBusinessSemanticTile" or not isinstance(features, list):
            raise StaticWorldPackageError(f"Business semantic tile has an unsupported payload: {relative}")
        if len(features) != tile.get("feature_count") or payload.get("feature_count") != len(features):
            raise StaticWorldPackageError(f"Business semantic tile feature count mismatch: {relative}")
        for feature in features:
            if (
                "parcel_use" in feature
                or feature.get("assessor_game_categories") not in (None, [])
                or feature.get("assessor_association_method") is not None
                or feature.get("assessor_association_methods") not in (None, [])
            ):
                raise StaticWorldPackageError("Business feature contains Assessor-derived parcel-use categories.")
            if feature.get("zoning_primary_category") is not None or feature.get("zoning_categories") not in (None, []) or feature.get("zoning_districts") not in (None, []):
                raise StaticWorldPackageError("Business feature contains Assessor-derived zoning attributes.")
            for place in feature.get("places", []):
                if any(key in place for key in ("address", "addresses", "phone", "owner", "owner_name", "site_address")):
                    raise StaticWorldPackageError("Business place record contains an address/contact/owner field.")
                for record_source in place.get("sources", []):
                    if record_source.get("license") not in allowed_licenses:
                        raise StaticWorldPackageError("Business place record contains an unapproved source license.")
        feature_count += len(features)
    return {
        "manifest": manifest,
        "reference_manifest": reference,
        "file_count": sum(1 for path in package_dir.rglob("*") if path.is_file()),
        "bytes": sum(path.stat().st_size for path in package_dir.rglob("*") if path.is_file()),
        "feature_count": feature_count,
        "places_manifest_sha256": places_manifest_sha,
    }


def _validate_address_search_package(
    package_dir: Path,
    expected_osm_snapshot_sha: str,
    expected_osm_manifest_sha: str,
) -> dict[str, Any]:
    manifest = _read_json(package_dir / "manifest.json", "static address-search manifest")
    asset = manifest.get("assets", {}).get("index", {})
    relative = Path(str(asset.get("file", "")))
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise StaticWorldPackageError("Static address-search index path is unsafe.")
    index_path = package_dir / relative
    if not index_path.is_file():
        raise StaticWorldPackageError("Static address-search index asset is missing.")
    compressed = index_path.read_bytes()
    if len(compressed) != asset.get("bytes") or _sha256_bytes(compressed) != asset.get("sha256"):
        raise StaticWorldPackageError("Static address-search compressed checksum mismatch.")
    try:
        raw = compressed
        index = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise StaticWorldPackageError("Static address-search index is corrupt.") from error
    if len(raw) != asset.get("uncompressed_bytes") or hashlib.sha256(raw).hexdigest() != asset.get("uncompressed_sha256"):
        raise StaticWorldPackageError("Static address-search uncompressed checksum mismatch.")
    source = manifest.get("source", {})
    if (
        manifest.get("type") != "STLCitywideAddressSearchPackage"
        or manifest.get("schema_version") != "1.0.0"
        or source.get("license") != "ODbL-1.0"
        or source.get("source_snapshot_sha256") != expected_osm_snapshot_sha
        or source.get("osm_manifest_sha256") != expected_osm_manifest_sha
    ):
        raise StaticWorldPackageError("Static address-search provenance does not match the pinned OSM snapshot.")
    if manifest.get("privacy_policy", {}).get("raw_addresses_included") is not False:
        raise StaticWorldPackageError("Static address-search package does not satisfy the raw-address exclusion policy.")
    if (
        index.get("type") != "STLCitywideAddressSearchIndex"
        or index.get("source") != source
        or index.get("summary") != manifest.get("summary")
        or manifest.get("coordinate_reference", {}).get("coordinates") != "OGC:CRS84"
        or manifest.get("coordinate_reference", {}).get("axis_order") != ["longitude", "latitude"]
        or index.get("coordinate_reference") != manifest.get("coordinate_reference")
    ):
        raise StaticWorldPackageError("Static address-search payload provenance or coordinate contract is inconsistent.")
    records = index.get("records")
    if not isinstance(records, list) or len(records) != manifest.get("summary", {}).get("record_count"):
        raise StaticWorldPackageError("Static address-search record count mismatch.")
    for record in records:
        if (
            not re.fullmatch(r"[0-9a-f]{64}", str(record.get("base_key_sha256", "")))
            or (record.get("unit_key_sha256") is not None and not re.fullmatch(r"[0-9a-f]{64}", str(record["unit_key_sha256"])))
            or not isinstance(record.get("source_feature_id"), str)
            or not record["source_feature_id"].startswith("osm:")
            or record.get("geometry_role") not in ("area", "point")
        ):
            raise StaticWorldPackageError("Static address-search record has invalid identity/hash fields.")
        if any(key in record for key in ("address", "street", "house_number", "name", "phone", "owner")):
            raise StaticWorldPackageError("Static address-search record contains raw address or contact data.")
    return {
        "manifest": manifest,
        "summary": manifest.get("summary", {}),
        "file_count": sum(1 for path in package_dir.rglob("*") if path.is_file()),
        "bytes": sum(path.stat().st_size for path in package_dir.rglob("*") if path.is_file()),
    }


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def package_static_world_release(
    *,
    preview_data_dir: Path,
    source_package_dir: Path,
    business_semantics_dir: Path,
    business_reference_dir: Path,
    places_root: Path,
    residential_estimates_manifest: Path,
    residential_estimates_dir: Path,
    address_search_dir: Path,
    output_dir: Path,
    archive_path: Path,
    release_id: str,
    source_run_id: str,
    business_run_id: str,
    source_run_sha: str,
    business_run_sha: str,
) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,79}", release_id):
        raise StaticWorldPackageError("release_id must be 3–80 safe filename characters.")
    if not source_run_id.isdigit() or not business_run_id.isdigit():
        raise StaticWorldPackageError("Source workflow run IDs must be numeric.")
    if not re.fullmatch(r"[0-9a-f]{40}", source_run_sha) or not re.fullmatch(r"[0-9a-f]{40}", business_run_sha):
        raise StaticWorldPackageError("Source workflow head commits must be full 40-character SHA-1 values.")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise StaticWorldPackageError(f"Output directory must be empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    preview_manifest = _read_json(preview_data_dir / "map-manifest.json", "downtown preview manifest")
    if preview_manifest.get("type") != "STLMapAssetManifest":
        raise StaticWorldPackageError("Downtown preview manifest has an unsupported type.")
    _copy_preview_files(preview_data_dir, output_dir)

    layer_reports: dict[str, dict[str, Any]] = {}
    for spec in LAYER_SPECS:
        report = _validate_layer(source_package_dir, spec)
        _copy_tree(source_package_dir / spec["directory"], output_dir / spec["directory"], spec["id"])
        layer_reports[spec["id"]] = report

    building_index_sha = layer_reports["buildings"]["manifest"].get("index_sha256")
    osm_manifest_path = source_package_dir / "source" / "osm" / "manifest.json"
    if not osm_manifest_path.is_file():
        raise StaticWorldPackageError("Pinned OSM source manifest is missing from the source artifact.")
    business_report = _validate_open_business_semantics(
        business_semantics_dir,
        business_reference_dir,
        places_root,
        building_index_sha,
        _sha256(osm_manifest_path),
    )
    _copy_tree(business_semantics_dir, output_dir / "citywide-business-semantics", "open-source business semantics")

    residential_source_manifest = _read_json(residential_estimates_manifest, "residential estimate source status manifest")
    if residential_source_manifest.get("status") != "research_only_not_measured_or_runtime_approved" or residential_source_manifest.get("policy", {}).get("automatic_runtime_approval") is not False:
        raise StaticWorldPackageError("Residential estimate source status changed; require a fresh review.")
    residential_package_manifest = _read_json(residential_estimates_dir / "manifest.json", "residential estimate tile package")
    residential_index_path = residential_estimates_dir / "residential-estimate-tile-index.json"
    if (
        residential_package_manifest.get("type") != "STLResidentialEstimateTileIndex"
        or residential_package_manifest.get("schema_version") != "1.0.0"
        or residential_package_manifest.get("source", {}).get("license") != "ODbL-1.0"
        or residential_package_manifest.get("package_status") != "approximate_residential_layer_separate_from_observed_source_layers"
        or not residential_index_path.is_file()
        or _sha256(residential_index_path) != residential_package_manifest.get("index_sha256")
    ):
        raise StaticWorldPackageError("Residential estimate tile package is not a verified non-authoritative ODbL layer.")
    _copy_tree(residential_estimates_dir, output_dir / "citywide-residential-estimates", "residential estimate tiles")

    anchor = layer_reports["terrain"]["anchor"]
    for layer_id, report in layer_reports.items():
        delta = max(abs(report["anchor"][0] - anchor[0]), abs(report["anchor"][1] - anchor[1]))
        if delta > 0.01:
            raise StaticWorldPackageError(f"{layer_id} preview anchor differs from terrain by {delta:.4f} m.")
    osm_hashes = {
        str(layer_reports[layer_id]["source"].get("source_snapshot_sha256")
            or layer_reports[layer_id]["source"].get("source_pbf_sha256")
            or layer_reports[layer_id]["source"].get("extract_sha256") or "")
        for layer_id in ("roads", "green_space", "water", "bridges")
    }
    if len(osm_hashes) != 1 or "" in osm_hashes:
        raise StaticWorldPackageError("OSM-derived layers do not share one pinned source snapshot.")
    address_report = _validate_address_search_package(
        address_search_dir,
        next(iter(osm_hashes)),
        _sha256(osm_manifest_path),
    )
    _copy_tree(address_search_dir, output_dir / "citywide-address-search", "static address-search index")

    assets = _asset_inventory(output_dir)
    total_bytes = sum(item["bytes"] for item in assets)
    release_manifest = {
        "type": "STLStaticWorldRelease",
        "schema_version": "1.0.0",
        "release_id": release_id,
        "status": "candidate_incomplete",
        "deployable": False,
        "source_artifacts": {
            "citywide_geometry_run_id": source_run_id,
            "citywide_geometry_head_sha": source_run_sha,
            "business_semantics_run_id": business_run_id,
            "business_semantics_head_sha": business_run_sha,
            "business_semantics_building_index_match": True,
            "business_semantics_places_snapshot_match": True,
        },
        "pipeline": {
            "repository": "aigamedev1984/STL",
            "application_commit": os.environ.get("GITHUB_SHA", "unknown"),
            "packager_sha256": _sha256(Path(__file__)),
            "python_version": platform.python_version(),
        },
        "coordinate_reference": {
            "horizontal": "EPSG:6344",
            "axis_order": ["east", "north"],
            "units": "metres",
            "terrain_vertical": "EPSG:5703",
            "world_origin_status": "provisional_not_production_world_origin",
            "preview_anchor_projected_m": list(anchor),
        },
        "layers": {
            "downtown_preview": {
                "status": "included",
                "directory": ".",
                "manifest": "map-manifest.json",
                "feature_summary": preview_manifest.get("summary", {}),
            },
            **{
                layer_id: {
                    "status": "included",
                    "directory": next(spec["directory"] for spec in LAYER_SPECS if spec["id"] == layer_id),
                    "manifest": next(spec["manifest"] for spec in LAYER_SPECS if spec["id"] == layer_id),
                    "source": report["source"],
                    "summary": report["summary"],
                    "file_count": report["file_count"],
                    "bytes": report["bytes"],
                }
                for layer_id, report in layer_reports.items()
            },
            "business_semantics": {
                "status": "included_partial_open_sources",
                "directory": "citywide-business-semantics",
                "manifest": "manifest.json",
                "source": business_report["manifest"].get("source", {}),
                "summary": business_report["manifest"].get("summary", {}),
                "file_count": business_report["file_count"],
                "bytes": business_report["bytes"],
                "feature_count": business_report["feature_count"],
            },
            "residential_estimates": {
                "status": "included_non_authoritative_estimate",
                "directory": "citywide-residential-estimates",
                "manifest": "manifest.json",
                "source_status": residential_source_manifest.get("status"),
                "runtime_height_policy": residential_package_manifest.get("runtime_height_policy"),
                "summary": residential_package_manifest.get("summary", {}),
            },
            "address_search": {
                "status": "included_static_privacy_preserving_hash_index",
                "directory": "citywide-address-search",
                "manifest": "manifest.json",
                "summary": address_report["summary"],
                "file_count": address_report["file_count"],
                "bytes": address_report["bytes"],
            },
            **WITHHELD_LAYERS,
        },
        "assets": assets,
        "asset_count": len(assets),
        "total_asset_bytes": total_bytes,
        "exclusions": [
            "Raw Microsoft, OSM, Overture, municipal, and terrain source downloads are not included.",
            "Temporary source-workflow intermediate files are not included.",
            "The candidate is not deployable until all withheld-layer and provider-independence gates pass.",
        ],
    }
    manifest_path = output_dir / "world-release.json"
    manifest_path.write_text(json.dumps(release_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest_hash = _sha256(manifest_path)
    (output_dir / "world-release.sha256").write_text(f"{manifest_hash}  world-release.json\n", encoding="ascii")
    checksum_lines = [f"{item['sha256']}  {item['path']}" for item in assets]
    checksum_lines.append(f"{manifest_hash}  world-release.json")
    checksum_lines.append(f"{_sha256(output_dir / 'world-release.sha256')}  world-release.sha256")
    (output_dir / "SHA256SUMS.txt").write_text("\n".join(sorted(checksum_lines)) + "\n", encoding="ascii")
    _write_deterministic_zip(output_dir, archive_path)
    return {
        "release_id": release_id,
        "status": release_manifest["status"],
        "deployable": release_manifest["deployable"],
        "asset_count": len(assets),
        "total_asset_bytes": total_bytes,
        "archive_bytes": archive_path.stat().st_size,
        "manifest_sha256": manifest_hash,
        "osm_source_sha256": next(iter(osm_hashes)),
        "building_tile_index_sha256": building_index_sha,
        "business_semantics_withheld": False,
        "assessor_enrichment_withheld": True,
        "residential_estimates_withheld": False,
        "address_search_withheld": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview-data-dir", type=Path, required=True)
    parser.add_argument("--source-package-dir", type=Path, required=True)
    parser.add_argument("--business-semantics-dir", type=Path, required=True)
    parser.add_argument("--business-reference-dir", type=Path, required=True)
    parser.add_argument("--places-root", type=Path, required=True)
    parser.add_argument("--residential-estimates-manifest", type=Path, required=True)
    parser.add_argument("--residential-estimates-dir", type=Path, required=True)
    parser.add_argument("--address-search-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--archive-path", type=Path, required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--source-run-id", required=True)
    parser.add_argument("--business-run-id", required=True)
    parser.add_argument("--source-run-sha", required=True)
    parser.add_argument("--business-run-sha", required=True)
    parser.add_argument("--legacy-only", action="store_true", help="Build only the legacy audit candidate; production workflow should use the unified package finalizer.")
    args = parser.parse_args()
    result = package_static_world_release(
        preview_data_dir=args.preview_data_dir,
        source_package_dir=args.source_package_dir,
        business_semantics_dir=args.business_semantics_dir,
        business_reference_dir=args.business_reference_dir,
        places_root=args.places_root,
        residential_estimates_manifest=args.residential_estimates_manifest,
        residential_estimates_dir=args.residential_estimates_dir,
        address_search_dir=args.address_search_dir,
        output_dir=args.output_dir,
        archive_path=args.archive_path,
        release_id=args.release_id,
        source_run_id=args.source_run_id,
        business_run_id=args.business_run_id,
        source_run_sha=args.source_run_sha,
        business_run_sha=args.business_run_sha,
    )
    if not args.legacy_only:
        repository_root = Path(__file__).resolve().parents[2]
        command = [
            sys.executable, "-m", "scripts.world.build_unified_world_package",
            str(args.output_dir), "--archive-path", str(args.archive_path),
        ]
        finalized = subprocess.run(command, cwd=repository_root, capture_output=True, text=True, check=False)
        if finalized.returncode != 0:
            detail = (finalized.stderr or finalized.stdout or "unified world package finalization failed").strip()
            raise StaticWorldPackageError(detail)
        result.update(json.loads(finalized.stdout.strip().splitlines()[-1]))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
