#!/usr/bin/env python3
"""Acquire the NOAA-derived PROJ NADCON5 grids needed for the EPSG:4269 chain.

Research/build-time only. Files are fetched from the public PROJ datum-grid CDN,
hashed, and retained as workflow artifacts. No grid is loaded by the browser.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

GRID_FILES = (
    "us_noaa_nadcon5_nad83_1986_nad83_harn_conus.tif",
    "us_noaa_nadcon5_nad83_harn_nad83_fbn_conus.tif",
    "us_noaa_nadcon5_nad83_fbn_nad83_2007_conus.tif",
    "us_noaa_nadcon5_nad83_2007_nad83_2011_conus.tif",
)
BASE_URL = "https://cdn.proj.org/"
MINIMUM_BYTES = 100_000
MAXIMUM_BYTES = 100_000_000


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_grid(filename: str, output_dir: Path, retries: int = 3) -> dict[str, Any]:
    url = BASE_URL + filename
    target = output_dir / filename
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "STL-world-data-research/1.0"},
    )
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                if response.status != 200:
                    raise RuntimeError(f"unexpected HTTP status {response.status}")
                content_type = response.headers.get("Content-Type", "")
                data = response.read(MAXIMUM_BYTES + 1)
            if len(data) < MINIMUM_BYTES or len(data) > MAXIMUM_BYTES:
                raise RuntimeError(f"unexpected grid size: {len(data)} bytes")
            if data[:4] not in (b"II*\\x00", b"MM\\x00*", b"II+\\x00", b"MM\\x00+"):
                raise RuntimeError(f"download does not have a recognized TIFF/BigTIFF signature: first16={data[:16].hex()} content_type={content_type!r} bytes={len(data)}")
            target.write_bytes(data)
            return {
                "filename": filename,
                "url": url,
                "http_status": 200,
                "content_type": content_type,
                "bytes": len(data),
                "sha256": sha256_file(target),
                "format_signature_valid": True,
                "source": "OSGeo PROJ-data CDN; NOAA NGS NADCON5 grid",
                "license_status": "PROJ database marks this grid as open-license",
            }
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            last_error = exc
            if target.exists():
                target.unlink()
            if attempt + 1 < retries:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"failed to acquire {filename}: {last_error}") from last_error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="artifacts/nadcon5-grids")
    parser.add_argument("--manifest", default="artifacts/nadcon5-grid-manifest.json")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    records = [download_grid(name, output_dir) for name in GRID_FILES]
    manifest = {
        "schema_version": 1,
        "provider": "OSGeo PROJ-data CDN",
        "upstream_agency": "U.S. NOAA National Geodetic Survey",
        "grid_model": "NADCON5 CONUS horizontal transformation chain",
        "source_to_target": "EPSG:4269 NAD83 to EPSG:6318 NAD83(2011), then EPSG:6344 UTM zone 15N",
        "operation_accuracy_m": 0.2,
        "files": records,
        "note": "Initial acquisition manifest. SHA-256 values must be reviewed and pinned in source before production use.",
    }
    manifest_path = Path(args.manifest)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
