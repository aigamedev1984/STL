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
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from scripts.world.package_static_world_release import _write_deterministic_zip
from scripts.world.world_package_manifest import (
    WorldPackageManifestError,
    build_world_package_manifest,
    validate_world_package,
    _terrain_datum_contract,
    _read_json,
    _safe_path,
    _strict_json_loads,
    MAX_ASSET_BYTES,
    MAX_ASSET_COUNT,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_ARCHIVE_TOTAL_BYTES = 3 * 1024 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = MAX_ASSET_COUNT + 64
MAX_ARCHIVE_COMPRESSION_RATIO = 1000


def _reject_symlinks(root: Path) -> None:
    if root.is_symlink():
        raise WorldPackageManifestError("Release root cannot be a symlink")
    for path in root.rglob("*"):
        if path.is_symlink():
            raise WorldPackageManifestError(f"Symlink is not allowed in release package: {path.relative_to(root)}")


def _asset_inventory(root: Path) -> list[dict[str, Any]]:
    excluded_root_paths = {
        "world-release.json", "world-release.sha256", "world-package.json",
        "world-package.sha256", "SHA256SUMS.txt",
    }
    records: list[dict[str, Any]] = []
    _reject_symlinks(root)
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative in excluded_root_paths:
            continue
        records.append({"path": relative, "bytes": path.stat().st_size, "sha256": _sha256(path)})
    return records


def _refresh_base_release_manifest(root: Path) -> dict[str, Any]:
    release_path = root / "world-release.json"
    if release_path.is_symlink() or not release_path.is_file():
        raise WorldPackageManifestError("Base static-world release manifest is missing")
    release = _strict_json_loads(release_path.read_text(encoding="utf-8"))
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
    terrain_directory = _safe_path(terrain_layer.get("directory"), "terrain directory")
    terrain_manifest_name = _safe_path(terrain_layer.get("manifest"), "terrain manifest")
    terrain_manifest = _read_json(root, f"{terrain_directory}/{terrain_manifest_name}", "citywide terrain manifest")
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
    for path in sorted(item for item in root.rglob("*") if item.is_file() and item.relative_to(root).as_posix() != "SHA256SUMS.txt"):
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
        if item.is_file() and item.relative_to(root).as_posix() != "SHA256SUMS.txt"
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


def _verify_archive(root: Path, archive_path: Path) -> None:
    expected_paths = {
        item.relative_to(root).as_posix()
        for item in root.rglob("*")
        if item.is_file()
    }
    observed_paths: set[str] = set()
    casefold_paths: dict[str, str] = {}
    total_uncompressed = 0
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise WorldPackageManifestError("Final archive exceeds the compressed-size limit")
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ARCHIVE_ENTRIES:
                raise WorldPackageManifestError("Final archive exceeds the entry-count limit")
            if sum(info.compress_size for info in infos) > MAX_ARCHIVE_BYTES:
                raise WorldPackageManifestError("Final archive exceeds the aggregate compressed-size limit")
            for info in infos:
                if len(info.filename) > 4096 or any(len(part) > 255 for part in PurePosixPath(info.filename).parts):
                    raise WorldPackageManifestError("Final archive contains an overlong member path")
                if info.is_dir() or info.flag_bits & 0x41:
                    raise WorldPackageManifestError("Final archive contains a directory entry or encrypted member")
                relative = _safe_path(info.filename, "archive member path")
                if relative != info.filename or relative in observed_paths:
                    raise WorldPackageManifestError("Final archive contains a duplicate or non-canonical member path")
                folded = relative.casefold()
                if folded in casefold_paths and casefold_paths[folded] != relative:
                    raise WorldPackageManifestError("Final archive contains case-colliding member paths")
                casefold_paths[folded] = relative
                observed_paths.add(relative)
                mode = (info.external_attr >> 16) & 0xFFFF
                file_type = stat.S_IFMT(mode)
                if stat.S_ISLNK(mode):
                    raise WorldPackageManifestError("Final archive contains a symbolic link")
                if file_type not in (0, stat.S_IFREG):
                    raise WorldPackageManifestError("Final archive contains a non-regular filesystem entry")
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise WorldPackageManifestError("Final archive uses an unsupported compression method")
                if info.file_size < 0 or info.file_size > MAX_ASSET_BYTES:
                    raise WorldPackageManifestError(f"Final archive member exceeds the per-file limit: {relative}")
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_ARCHIVE_TOTAL_BYTES:
                    raise WorldPackageManifestError("Final archive exceeds the total uncompressed-size limit")
                if info.file_size and (info.compress_size <= 0 or info.file_size / info.compress_size > MAX_ARCHIVE_COMPRESSION_RATIO):
                    raise WorldPackageManifestError(f"Final archive member has an unsafe compression ratio: {relative}")
            if observed_paths != expected_paths:
                missing = sorted(expected_paths - observed_paths)
                extra = sorted(observed_paths - expected_paths)
                raise WorldPackageManifestError(f"Final archive file inventory mismatch; missing={missing[:5]}, extra={extra[:5]}")
            # Only read/decompress members after the complete path inventory has
            # been proven to match the trusted package directory exactly.
            for info in infos:
                relative = info.filename
                digest = hashlib.sha256()
                observed_bytes = 0
                with archive.open(info, "r") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        observed_bytes += len(chunk)
                        if observed_bytes > info.file_size or observed_bytes > MAX_ASSET_BYTES:
                            raise WorldPackageManifestError(f"Final archive member expanded beyond its declared size: {relative}")
                        digest.update(chunk)
                if observed_bytes != info.file_size:
                    raise WorldPackageManifestError(f"Final archive member byte count mismatch: {relative}")
                if digest.hexdigest() != _sha256(root / relative):
                    raise WorldPackageManifestError(f"Final archive content mismatch: {relative}")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, OSError) as error:
        raise WorldPackageManifestError(f"Final archive failed integrity validation: {error}") from error


def build_unified_world_package(root: Path, archive_path: Path | None = None) -> dict[str, Any]:
    if root.is_symlink():
        raise WorldPackageManifestError("Release root cannot be a symlink")
    root = root.resolve()
    if not root.is_dir():
        raise WorldPackageManifestError(f"Release root does not exist: {root}")
    _reject_symlinks(root)
    if archive_path is None:
        base_release = _read_json(root, "world-release.json", "base static-world release manifest")
        release_id = base_release.get("release_id")
        if not isinstance(release_id, str) or not release_id.strip():
            raise WorldPackageManifestError("Base static-world release has no valid release ID")
        archive_path = root.parent / f"stl-world-package-{release_id}.zip"
    if archive_path.is_symlink():
        raise WorldPackageManifestError("Final archive output cannot be a symlink")
    archive_name = archive_path.name
    if not archive_name or archive_name in (".", ".."):
        raise WorldPackageManifestError("Final archive output filename is invalid")
    archive_path = archive_path.parent.resolve() / archive_name
    if archive_path == root or root in archive_path.parents:
        raise WorldPackageManifestError("Final archive must be outside the release root")
    _refresh_base_release_manifest(root)
    _run_citywide_identity_builder(root)
    build_world_package_manifest(root)
    validation = validate_world_package(root)
    _reject_symlinks(root)
    _write_checksums(root)
    _verify_checksums(root)
    release_manifest = json.loads((root / "world-release.json").read_text(encoding="utf-8"))

    if archive_path.exists():
        if not archive_path.is_file():
            raise WorldPackageManifestError("Final archive output path exists and is not a regular file")
        archive_path.unlink()
    _write_deterministic_zip(root, archive_path)
    _verify_archive(root, archive_path)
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
