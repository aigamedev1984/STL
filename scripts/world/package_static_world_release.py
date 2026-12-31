#!/usr/bin/env python3
"""Package approved citywide tiles into a deterministic static-world candidate.

This tool never acquires source data. It copies only validated, already-baked
runtime directories from a pinned source-workflow artifact and a committed
downtown preview package. Raw source extracts are deliberately excluded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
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
    "business_semantics": {
        "status": "withheld_pending_redistribution_review",
        "reason": (
            "The candidate semantic package contains Assessor-derived parcel-use/zoning "
            "associations and records City dataset terms without a clear redistribution "
            "license. DATA_GOVERNANCE.md requires unresolved or restricted data to be "
            "quarantined from public outputs. Overture/OSM-only semantic extraction is a "
            "separate future task."
        ),
    },
    "residential_estimates": {
        "status": "withheld_research_only",
        "reason": (
            "The committed source manifest declares automatic_runtime_approval=false "
            "and status=research_only_not_measured_or_runtime_approved."
        ),
    },
    "road_surfaces": {
        "status": "withheld_quality_gate",
        "reason": (
            "The terrain-conformed road-surface replacement has not passed the complete "
            "coverage and production-renderer acceptance gates."
        ),
    },
    "address_search": {
        "status": "withheld_external_runtime_dependency",
        "reason": (
            "Address navigation still calls Nominatim. A baked local address index and "
            "provider-free resolver are required before the runtime-independence gate."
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
    if manifest.get("type") != spec["type"] or manifest.get("schema_version") != "1.0.0":
        raise StaticWorldPackageError(
            f"{spec['id']} manifest has unsupported type/schema: "
            f"{manifest.get('type')} / {manifest.get('schema_version')}"
        )
    coordinate_reference = manifest.get("coordinate_reference", {})
    projected = coordinate_reference.get("horizontal") if spec["anchor_kind"] == "terrain" else coordinate_reference.get("projected")
    if projected != "EPSG:6344":
        raise StaticWorldPackageError(f"{spec['id']} is not in EPSG:6344.")
    if spec["anchor_kind"] == "terrain":
        if coordinate_reference.get("vertical") != "EPSG:5703":
            raise StaticWorldPackageError("Terrain vertical reference must remain EPSG:5703.")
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


def package_static_world_release(
    *,
    preview_data_dir: Path,
    source_package_dir: Path,
    business_semantics_dir: Path,
    residential_estimates_manifest: Path,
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
    business_manifest = _read_json(business_semantics_dir / "manifest.json", "business semantic manifest")
    business_source = business_manifest.get("source", {})
    if business_manifest.get("type") != "STLCitywideBusinessSemanticIndex":
        raise StaticWorldPackageError("Business semantic artifact has an unsupported type.")
    if business_source.get("building_tile_index_sha256") != building_index_sha:
        raise StaticWorldPackageError("Business semantic artifact does not match the selected building tile index.")

    residential_manifest = _read_json(residential_estimates_manifest, "residential estimate status manifest")
    if residential_manifest.get("status") != "research_only_not_measured_or_runtime_approved" or residential_manifest.get("policy", {}).get("automatic_runtime_approval") is not False:
        raise StaticWorldPackageError("Residential estimate status changed; require a fresh approval review.")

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
        "business_semantics_withheld": True,
        "residential_estimates_withheld": True,
        "address_search_withheld": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview-data-dir", type=Path, required=True)
    parser.add_argument("--source-package-dir", type=Path, required=True)
    parser.add_argument("--business-semantics-dir", type=Path, required=True)
    parser.add_argument("--residential-estimates-manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--archive-path", type=Path, required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--source-run-id", required=True)
    parser.add_argument("--business-run-id", required=True)
    parser.add_argument("--source-run-sha", required=True)
    parser.add_argument("--business-run-sha", required=True)
    args = parser.parse_args()
    result = package_static_world_release(
        preview_data_dir=args.preview_data_dir,
        source_package_dir=args.source_package_dir,
        business_semantics_dir=args.business_semantics_dir,
        residential_estimates_manifest=args.residential_estimates_manifest,
        output_dir=args.output_dir,
        archive_path=args.archive_path,
        release_id=args.release_id,
        source_run_id=args.source_run_id,
        business_run_id=args.business_run_id,
        source_run_sha=args.source_run_sha,
        business_run_sha=args.business_run_sha,
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
