#!/usr/bin/env python3
"""Acquire NOAA NADCON5 grids with pinned sizes and SHA-256 checksums.

Research/build-time only. Grid files are downloaded from the public PROJ-data
CDN and verified against research/NADCON5_GRID_MANIFEST.json. They are never
loaded by the browser runtime.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_PINNED_MANIFEST = Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json"
MINIMUM_BYTES = 100_000
MAXIMUM_BYTES = 100_000_000
TIFF_SIGNATURES = {
    bytes.fromhex("49492a00"),  # little-endian TIFF
    bytes.fromhex("4d4d002a"),  # big-endian TIFF
    bytes.fromhex("49492b00"),  # little-endian BigTIFF
    bytes.fromhex("4d4d002b"),  # big-endian BigTIFF
}


class GridAcquisitionError(RuntimeError):
    """Raised when a pinned projection grid cannot be acquired safely."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_pinned_manifest(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise GridAcquisitionError(f"Pinned grid manifest does not exist: {path}")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    files = manifest.get("files")
    if manifest.get("schema_version") != "1.0.0" or manifest.get("target_crs") != "EPSG:6344":
        raise GridAcquisitionError("Unsupported NADCON5 manifest schema or target CRS")
    if not isinstance(files, list) or len(files) != 4:
        raise GridAcquisitionError("Expected exactly four pinned NADCON5 CONUS grids")
    if sum(item.get("bytes", 0) for item in files) != manifest.get("total_bytes"):
        raise GridAcquisitionError("Pinned NADCON5 manifest total byte count is inconsistent")
    for item in files:
        filename = item.get("filename")
        if not isinstance(filename, str) or not filename.endswith(".tif"):
            raise GridAcquisitionError(f"Invalid grid filename: {filename}")
        if item.get("url") != f"https://cdn.proj.org/{filename}":
            raise GridAcquisitionError(f"Unexpected CDN URL for {filename}")
        if not isinstance(item.get("sha256"), str) or len(item["sha256"]) != 64:
            raise GridAcquisitionError(f"Invalid SHA-256 for {filename}")
        if not MINIMUM_BYTES <= item.get("bytes", 0) <= MAXIMUM_BYTES:
            raise GridAcquisitionError(f"Unexpected pinned size for {filename}")
    return manifest


def download_grid(item: dict[str, Any], output_dir: Path, retries: int = 3) -> dict[str, Any]:
    filename = item["filename"]
    url = item["url"]
    target = output_dir / filename
    partial = output_dir / f"{filename}.part"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "STL-world-data-research/1.0"},
    )
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        partial.unlink(missing_ok=True)
        digest = hashlib.sha256()
        byte_count = 0
        first_four = b""
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                if response.status != 200:
                    raise GridAcquisitionError(f"Unexpected HTTP status {response.status} for {filename}")
                content_type = response.headers.get("Content-Type", "")
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) != item["bytes"]:
                    raise GridAcquisitionError(
                        f"Content-Length mismatch for {filename}: {content_length} != {item['bytes']}"
                    )
                with partial.open("wb") as output:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        if not first_four:
                            first_four = chunk[:4]
                        byte_count += len(chunk)
                        if byte_count > MAXIMUM_BYTES:
                            raise GridAcquisitionError(f"Grid exceeds maximum size: {filename}")
                        output.write(chunk)
                        digest.update(chunk)

            actual_sha256 = digest.hexdigest()
            if first_four not in TIFF_SIGNATURES:
                raise GridAcquisitionError(
                    f"Invalid TIFF/BigTIFF signature for {filename}: {first_four.hex()}"
                )
            if byte_count != item["bytes"]:
                raise GridAcquisitionError(
                    f"Size mismatch for {filename}: {byte_count} != {item['bytes']}"
                )
            if actual_sha256 != item["sha256"]:
                raise GridAcquisitionError(
                    f"SHA-256 mismatch for {filename}: {actual_sha256} != {item['sha256']}"
                )
            partial.replace(target)
            return {
                "filename": filename,
                "url": url,
                "content_type": content_type,
                "bytes": byte_count,
                "sha256": actual_sha256,
                "expected_sha256": item["sha256"],
                "format_signature_valid": True,
                "source_id": "us_noaa",
                "source": "NOAA National Geodetic Survey NADCON5 via OSGeo PROJ-data CDN",
                "license_status": "Verified as open-license by PROJ TransformerGroup during the operation audit",
                "download_attempts": attempt,
            }
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError, GridAcquisitionError) as exc:
            last_error = exc
            partial.unlink(missing_ok=True)
            if attempt < retries:
                time.sleep(2 ** (attempt - 1))

    raise GridAcquisitionError(f"Failed to acquire pinned grid {filename}: {last_error}") from last_error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="artifacts/nadcon5-grids")
    parser.add_argument("--manifest", default="artifacts/nadcon5-grid-manifest.json", help="Output acquisition report")
    parser.add_argument("--pinned-manifest", type=Path, default=DEFAULT_PINNED_MANIFEST)
    args = parser.parse_args()

    pinned = load_pinned_manifest(args.pinned_manifest)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    records = [download_grid(item, output_dir) for item in pinned["files"]]
    if sum(record["bytes"] for record in records) != pinned["total_bytes"]:
        raise GridAcquisitionError("Downloaded grid byte total differs from pinned manifest")

    manifest = {
        "schema_version": "1.0.0",
        "provider": "OSGeo PROJ-data CDN",
        "upstream_agency": "U.S. NOAA National Geodetic Survey",
        "grid_model": "NADCON5 CONUS horizontal transformation chain",
        "target_crs": pinned["target_crs"],
        "pinned_manifest_path": str(args.pinned_manifest),
        "pinned_manifest_sha256": sha256_file(args.pinned_manifest),
        "source_metadata": pinned["source_metadata"],
        "operation_accuracy_by_source": pinned["operation_accuracy_by_source"],
        "total_bytes": pinned["total_bytes"],
        "files": records,
        "note": "All downloaded files are checked against committed SHA-256 and byte-size pins before the workflow can continue.",
    }
    manifest_path = Path(args.manifest)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
