#!/usr/bin/env python3
"""Download and audit the official PROJ NADCON5 grids needed for STL's EPSG:6344 frame."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any

import pyproj
from pyproj import CRS
from pyproj.aoi import AreaOfInterest
from pyproj import datadir, network
from pyproj.transformer import TransformerGroup

PROJECT_CRS = "EPSG:6344"
AOI = (-90.4, 38.4, -90.0, 38.9)
GRID_FILES = (
    "us_noaa_nadcon5_nad83_1986_nad83_harn_conus.tif",
    "us_noaa_nadcon5_nad83_harn_nad83_fbn_conus.tif",
    "us_noaa_nadcon5_nad83_fbn_nad83_2007_conus.tif",
    "us_noaa_nadcon5_nad83_2007_nad83_2011_conus.tif",
)
DEFAULT_MANIFEST = Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json"
CONTROL_POINTS = (
    {
        "pid": "JC0188",
        "source_crs": "EPSG:4269",
        "source_frame": "NAD83(1986)",
        "longitude": -90.18511111111111,
        "latitude": 38.62415,
        "ncat_easting_m": 745052.345,
        "ncat_northing_m": 4278828.094,
        "tolerance_m": 0.05,
        "source_accuracy_note": "NGS datasheet horizontal position estimate +/- 3 m; transformation check only.",
    },
    {
        "pid": "JC1598",
        "source_crs": "EPSG:4152",
        "source_frame": "NAD83(HARN), mapped from Missouri NAD83(1997:MO)",
        "longitude": -90.18930172777779,
        "latitude": 38.6256908,
        "ncat_easting_m": 744682.340,
        "ncat_northing_m": 4278988.444,
        "tolerance_m": 0.05,
        "source_accuracy_note": "NGS third-order horizontal position; datasheet does not publish a numeric local/network accuracy. Transformation check only.",
    },
    {
        "pid": "JC1590",
        "source_crs": "EPSG:4152",
        "source_frame": "NAD83(HARN), mapped from Missouri NAD83(1997:MO)",
        "longitude": -90.20532486111111,
        "latitude": 38.612415472222224,
        "ncat_easting_m": 743332.107,
        "ncat_northing_m": 4277472.340,
        "tolerance_m": 0.05,
        "source_accuracy_note": "NGS third-order horizontal position; datasheet does not publish a numeric local/network accuracy. Transformation check only.",
    },
)
METADATA_KEYS = (
    "name", "url", "source_id", "source_url", "package_name",
    "open_license", "size", "sha256", "area_of_use", "description",
)


class ProjectionGridAuditError(RuntimeError):
    """Raised when the pinned projection-grid audit cannot be completed safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _download_grid(filename: str, target_dir: Path) -> None:
    command = [
        sys.executable, "-m", "pyproj", "sync",
        "--file", filename,
        "--target-directory", str(target_dir),
        "--verbose",
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ProjectionGridAuditError(
            f"pyproj sync failed for {filename}: {result.stderr[-4000:]}"
        )
    if not (target_dir / filename).is_file():
        raise ProjectionGridAuditError(f"PROJ grid was not downloaded: {filename}")


def _grid_metadata(target_dir: Path, filename: str) -> dict[str, Any]:
    index_path = target_dir / "files.geojson"
    if not index_path.is_file():
        raise ProjectionGridAuditError("pyproj sync did not retain the PROJ grid metadata index")
    document = json.loads(index_path.read_text(encoding="utf-8"))
    for feature in document.get("features", []):
        properties = feature.get("properties", {})
        if properties.get("name") == filename:
            return {key: properties.get(key) for key in METADATA_KEYS}
    raise ProjectionGridAuditError(f"Grid metadata is missing for {filename}")


def _operation_report(
    source_crs: str, grid_dir: Path, max_accuracy_m: float = 0.25
) -> tuple[dict[str, Any], Any]:
    area = AreaOfInterest(*AOI)
    group = TransformerGroup(
        CRS.from_user_input(source_crs),
        CRS.from_user_input(PROJECT_CRS),
        always_xy=True,
        area_of_interest=area,
        allow_ballpark=False,
    )
    if not group.best_available or not group.transformers:
        missing = [
            grid.short_name
            for operation in group.unavailable_operations
            for grid in operation.grids
            if not grid.available
        ]
        raise ProjectionGridAuditError(
            f"Best transformation is unavailable for {source_crs}; missing grids: {sorted(set(missing))}"
        )
    transformer = group.transformers[0]
    if transformer.accuracy < 0 or transformer.accuracy > max_accuracy_m:
        raise ProjectionGridAuditError(
            f"{source_crs} to {PROJECT_CRS} operation accuracy exceeds {max_accuracy_m} m: {transformer.accuracy}"
        )
    definition = transformer.definition
    used_grids = []
    for operation in transformer.operations:
        for grid in operation.grids:
            detail = {
                "short_name": grid.short_name,
                "available": grid.available,
                "open_license": grid.open_license,
                "url": grid.url,
                "source_operation": operation.name,
            }
            if not grid.available:
                raise ProjectionGridAuditError(f"Selected operation still lacks grid {grid.short_name}")
            if grid.open_license is not True:
                raise ProjectionGridAuditError(f"Selected operation grid is not marked open-license: {grid.short_name}")
            used_grids.append(detail)
    return {
        "source_crs": source_crs,
        "target_crs": PROJECT_CRS,
        "area_of_interest_wgs84": list(AOI),
        "best_available": group.best_available,
        "operation": transformer.description,
        "operation_accuracy_m": transformer.accuracy,
        "operation_definition": definition,
        "used_grids": used_grids,
        "unavailable_operation_count": len(group.unavailable_operations),
    }, transformer


def _load_grid_manifest(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ProjectionGridAuditError(f"Pinned grid manifest does not exist: {path}")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "1.0.0" or manifest.get("target_crs") != PROJECT_CRS:
        raise ProjectionGridAuditError("Pinned grid manifest schema or target CRS is unsupported")
    files = manifest.get("files")
    if not isinstance(files, list) or tuple(item.get("filename") for item in files) != GRID_FILES:
        raise ProjectionGridAuditError("Pinned grid manifest file inventory does not match the required NADCON5 chain")
    if manifest.get("source_metadata", {}).get("source_id") != "us_noaa":
        raise ProjectionGridAuditError("Pinned grid manifest does not identify NOAA as the source")
    if manifest.get("source_metadata", {}).get("open_license") is not True:
        raise ProjectionGridAuditError("Pinned grid manifest does not record an open-license source")
    if sum(item.get("bytes", 0) for item in files) != manifest.get("total_bytes"):
        raise ProjectionGridAuditError("Pinned grid manifest total byte count is inconsistent")
    for item in files:
        if not isinstance(item.get("sha256"), str) or len(item["sha256"]) != 64:
            raise ProjectionGridAuditError(f"Invalid SHA-256 in grid manifest: {item.get('filename')}")
        if item.get("url") != f"https://cdn.proj.org/{item['filename']}":
            raise ProjectionGridAuditError(f"Unexpected grid URL in manifest: {item.get('filename')}")
    return manifest


def audit_projection_grids(output_dir: Path, manifest_path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    manifest = _load_grid_manifest(manifest_path)
    grid_dir = output_dir / "proj-data"
    grid_dir.mkdir(parents=True, exist_ok=True)

    download_logs = []
    for item in manifest["files"]:
        filename = item["filename"]
        _download_grid(filename, grid_dir)
        metadata = _grid_metadata(grid_dir, filename)
        if metadata.get("source_id") != "us_noaa" or not str(metadata.get("source_url", "")).startswith("https://www.ngs.noaa.gov/"):
            raise ProjectionGridAuditError(
                f"Grid provenance is not the expected NOAA NGS source for {filename}: {metadata}"
            )
        local_path = grid_dir / filename
        actual_bytes = local_path.stat().st_size
        actual_sha256 = _sha256(local_path)
        if actual_bytes != item["bytes"] or actual_sha256 != item["sha256"]:
            raise ProjectionGridAuditError(
                f"Pinned NADCON5 grid checksum/size mismatch for {filename}: "
                f"bytes={actual_bytes}, sha256={actual_sha256}"
            )
        download_logs.append({
            "filename": filename,
            "bytes": actual_bytes,
            "sha256": actual_sha256,
            "expected_sha256": item["sha256"],
            "cdn_url": item["url"],
            "proj_data_metadata": metadata,
        })

    datadir.append_data_dir(str(grid_dir))
    network.set_network_enabled(False)

    source_operations = []
    transformers = {}
    for source_crs in ("EPSG:4269", "EPSG:4152"):
        report, transformer = _operation_report(source_crs, grid_dir)
        source_operations.append(report)
        transformers[source_crs] = transformer

    required_by_source = {
        "EPSG:4269": set(GRID_FILES),
        "EPSG:4152": set(GRID_FILES[1:]),
    }
    for source_crs, required in required_by_source.items():
        definition = transformers[source_crs].definition
        used_names = {
            grid.short_name
            for operation in transformers[source_crs].operations
            for grid in operation.grids
        }
        missing = sorted(filename for filename in required if filename not in definition or filename not in used_names)
        if missing:
            raise ProjectionGridAuditError(
                f"{source_crs} operation does not use all expected NADCON5 grids: {missing}"
            )

    control_results = []
    for point in CONTROL_POINTS:
        transformer = transformers[point["source_crs"]]
        easting, northing = transformer.transform(
            point["longitude"], point["latitude"], errcheck=True
        )
        residual = math.hypot(
            easting - point["ncat_easting_m"],
            northing - point["ncat_northing_m"],
        )
        if residual > point["tolerance_m"]:
            raise ProjectionGridAuditError(
                f"{point['pid']} differs from NOAA NGS NCAT by {residual:.4f} m "
                f"(limit {point['tolerance_m']:.3f} m)"
            )
        control_results.append({
            **point,
            "proj_easting_m": easting,
            "proj_northing_m": northing,
            "ncat_residual_m": residual,
            "passed": True,
        })

    wgs84_report, _ = _operation_report("OGC:CRS84", grid_dir, max_accuracy_m=2.0)
    # WGS84 ensemble to NAD83(2011) is a separate, lower-confidence operation.
    # Record its metadata, but do not conflate its 2 m operation accuracy with NADCON5.
    if wgs84_report["operation_accuracy_m"] > 2.0:
        raise ProjectionGridAuditError("WGS84-to-project operation unexpectedly exceeds 2 m")

    report = {
        "schema_version": "1.0.0",
        "status": "passed",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "grid_manifest_path": str(manifest_path),
        "grid_manifest_sha256": _sha256(manifest_path),
        "source": "NOAA NGS NADCON5 grids distributed through the OSGeo PROJ-data CDN",
        "license_policy": "The PROJ-data repository README states that all grids in its package are released under permissive licenses. The CDN metadata does not expose a per-file open_license flag for these NOAA grids; source_id and source_url are checked against NOAA NGS, and local SHA-256 values are recorded for pinning.",
        "license_evidence_url": "https://github.com/OSGeo/PROJ-data/blob/master/README.DATA",
        "target_crs": PROJECT_CRS,
        "area_of_interest_wgs84": list(AOI),
        "pyproj_version": pyproj.__version__,
        "proj_version": pyproj.proj_version_str,
        "proj_network_enabled_after_download": False,
        "grid_files": download_logs,
        "nad83_to_nad83_2011_operations": source_operations,
        "wgs84_ensemble_operation": wgs84_report,
        "ncat_control_point_comparisons": control_results,
        "limitations": [
            "Control-point comparisons validate transformation reproducibility against NOAA NGS NCAT; they do not upgrade the original mark-coordinate accuracy.",
            "JC0188 has an estimated +/-3 m horizontal position; JC1598 and JC1590 have third-order positions without numeric local/network accuracy in their datasheets.",
            "This audit does not resolve the Gateway Arch ground-level midpoint or authorize production geometry placement.",
            "No vertical datum transformation is performed.",
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "nadcon5-projection-audit.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    report = audit_projection_grids(args.output_dir, args.manifest)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
