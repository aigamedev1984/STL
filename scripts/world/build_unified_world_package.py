#!/usr/bin/env python3
"""Finalize a static-world candidate as a canonical STLWorldPackageManifest package."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from scripts.world.package_static_world_release import _write_deterministic_zip
from scripts.world.world_package_manifest import (
    WorldPackageManifestError,
    build_world_package_manifest,
    validate_world_package,
    _terrain_datum_contract,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _asset_inventory(root: Path) -> list[dict[str, Any]]:
    excluded = {
        "world-release.json", "world-release.sha256", "world-package.json",
        "world-package.sha256", "SHA256SUMS.txt",
    }
    records: list[dict[str, Any]] = []
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        if path.is_symlink():
            raise WorldPackageManifestError(f"Symlink is not allowed in release package: {path}")
        if path.name in excluded:
            continue
        relative = path.relative_to(root).as_posix()
        records.append({"path": relative, "bytes": path.stat().st_size, "sha256": _sha256(path)})
    return records


def _refresh_base_release_manifest(root: Path) -> dict[str, Any]:
    release_path = root / "world-release.json"
    if release_path.is_symlink() or not release_path.is_file():
        raise WorldPackageManifestError("Base static-world release manifest is missing")
    release = json.loads(release_path.read_text(encoding="utf-8"))
    if release.get("type") != "STLStaticWorldRelease" or release.get("status") != "candidate_incomplete":
        raise WorldPackageManifestError("Only an incomplete STLStaticWorldRelease candidate can be finalized")

    # Address lookup is not a game capability. Remove its package entirely before
    # identity generation, inventory reconciliation, and final archive creation.
    address_directory = root / "citywide-address-search"
    if address_directory.is_symlink():
        raise WorldPackageManifestError("Address-search directory cannot be a symlink")
    if address_directory.exists():
        shutil.rmtree(address_directory)

    for stale_name in ("citywide-identities.json", "citywide-identity-build-report.json", "downtown-detail.json", "world-package.json", "world-package.sha256"):
        stale = root / stale_name
        if stale.is_symlink():
            raise WorldPackageManifestError(f"Generated package file cannot be a symlink: {stale_name}")
        if stale.exists():
            stale.unlink()
    layers = release.setdefault("layers", {})
    layers.pop("persistent_identities", None)
    layers.pop("downtown_detail", None)
    layers["address_search"] = {
        "status": "excluded_from_game_package",
        "reason": "Address lookup is not a gameplay or world-rendering requirement.",
    }
    exclusions = release.setdefault("exclusions", [])
    exclusion_note = "Address-search index excluded from the Unity world package; no address lookup capability is provided."
    if exclusion_note not in exclusions:
        exclusions.append(exclusion_note)
    terrain_layer = release.get("layers", {}).get("terrain", {})
    terrain_directory = terrain_layer.get("directory")
    terrain_manifest_name = terrain_layer.get("manifest")
    if not isinstance(terrain_directory, str) or not isinstance(terrain_manifest_name, str):
        raise WorldPackageManifestError("Base release does not identify its citywide terrain manifest")
    terrain_manifest = json.loads((root / terrain_directory / terrain_manifest_name).read_text(encoding="utf-8"))
    datum = _terrain_datum_contract(terrain_manifest)
    release.setdefault("coordinate_reference", {})["world_origin_status"] = datum["origin_status"]
    release["assets"] = _asset_inventory(root)
    release["asset_count"] = len(release["assets"])
    release["total_asset_bytes"] = sum(item["bytes"] for item in release["assets"])
    _write_json(release_path, release)
    return release


def _run_citywide_identity_builder(root: Path) -> None:
    repository_root = Path(__file__).resolve().parents[2]
    command = [
        sys.executable,
        "-m",
        "scripts.world.build_citywide_identity_registry",
        str(root),
        str(root / "citywide-identities.json"),
        "--allow-incomplete-candidate",
        "--report",
        str(root / "citywide-identity-build-report.json"),
    ]
    result = subprocess.run(command, cwd=repository_root, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "identity builder failed").strip()
        raise WorldPackageManifestError(f"Citywide identity registry build failed: {detail}")


def _write_checksums(root: Path) -> None:
    release_path = root / "world-release.json"
    package_path = root / "world-package.json"
    (root / "world-release.sha256").write_text(f"{_sha256(release_path)}  world-release.json\n", encoding="utf-8")
    (root / "world-package.sha256").write_text(f"{_sha256(package_path)}  world-package.json\n", encoding="utf-8")
    lines = []
    for path in sorted(item for item in root.rglob("*") if item.is_file() and item.name != "SHA256SUMS.txt"):
        lines.append(f"{_sha256(path)}  {path.relative_to(root).as_posix()}")
    (root / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _verify_checksums(root: Path) -> None:
    for filename, target in (("world-release.sha256", "world-release.json"), ("world-package.sha256", "world-package.json")):
        fields = (root / filename).read_text(encoding="ascii").strip().split()
        if len(fields) != 2 or fields[1] != target or fields[0] != _sha256(root / target):
            raise WorldPackageManifestError(f"Checksum sidecar is invalid: {filename}")
    checksum_path = root / "SHA256SUMS.txt"
    expected_paths = {
        item.relative_to(root).as_posix()
        for item in root.rglob("*")
        if item.is_file() and item.name != "SHA256SUMS.txt"
    }
    observed: dict[str, str] = {}
    for line in checksum_path.read_text(encoding="ascii").splitlines():
        fields = line.split(None, 1)
        if len(fields) != 2:
            raise WorldPackageManifestError("SHA256SUMS.txt contains a malformed line")
        digest, relative = fields[0], fields[1].strip()
        if relative in observed or relative not in expected_paths or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise WorldPackageManifestError("SHA256SUMS.txt contains a duplicate, unknown path, or invalid digest")
        observed[relative] = digest
    if set(observed) != expected_paths:
        raise WorldPackageManifestError("SHA256SUMS.txt does not cover every package file exactly once")
    for relative, digest in observed.items():
        if _sha256(root / relative) != digest:
            raise WorldPackageManifestError(f"SHA256SUMS.txt integrity mismatch: {relative}")


def build_unified_world_package(root: Path, archive_path: Path | None = None) -> dict[str, Any]:
    root = root.resolve()
    if not root.is_dir():
        raise WorldPackageManifestError(f"Release root does not exist: {root}")
    _refresh_base_release_manifest(root)
    _run_citywide_identity_builder(root)
    build_world_package_manifest(root)
    validation = validate_world_package(root)
    _write_checksums(root)
    _verify_checksums(root)
    release_manifest = json.loads((root / "world-release.json").read_text(encoding="utf-8"))

    if archive_path is None:
        archive_path = root.parent / f"stl-world-package-{validation['release_id']}.zip"
    archive_path = archive_path.resolve()
    if archive_path == root or root in archive_path.parents:
        raise WorldPackageManifestError("Final archive must be outside the release root")
    if archive_path.exists():
        archive_path.unlink()
    _write_deterministic_zip(root, archive_path)
    return {
        **validation,
        "archive_path": str(archive_path),
        "archive_bytes": archive_path.stat().st_size,
        "archive_sha256": _sha256(archive_path),
        "manifest_sha256": _sha256(root / "world-release.json"),
        "world_package_manifest_sha256": _sha256(root / "world-package.json"),
        "address_search_included": False,
        "address_search_withheld": True,
        "asset_count": release_manifest["asset_count"],
        "total_asset_bytes": release_manifest["total_asset_bytes"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release_root", type=Path)
    parser.add_argument("--archive-path", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        result = build_unified_world_package(args.release_root, args.archive_path)
        if args.report:
            _write_json(args.report, result)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (WorldPackageManifestError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"ERROR: {error}", flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
