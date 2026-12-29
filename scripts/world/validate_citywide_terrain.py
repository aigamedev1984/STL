#!/usr/bin/env python3
"""Validate the citywide USGS 3DEP terrain grid and its compressed payload."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path

import numpy as np


class CitywideTerrainValidationError(ValueError):
    """Raised when the citywide terrain package fails its integrity contract."""


def validate_citywide_terrain(root: Path) -> dict:
    header_path = root / "terrain-citywide.json"
    data_path = root / "terrain-citywide.bin.gz"
    try:
        header = json.loads(header_path.read_text(encoding="utf-8"))
        compressed = data_path.read_bytes()
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideTerrainValidationError(f"cannot read terrain package: {error}") from error
    if not isinstance(header, dict) or header.get("type") != "STLCitywideTerrainGrid" or header.get("schema_version") != "1.0.0":
        raise CitywideTerrainValidationError("unsupported citywide terrain header")
    width, height = header.get("width"), header.get("height")
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 2 or value > 2048 for value in (width, height)):
        raise CitywideTerrainValidationError("terrain dimensions are invalid")
    if len(compressed) != header.get("data_gzip_bytes") or hashlib.sha256(compressed).hexdigest() != header.get("data_gzip_sha256"):
        raise CitywideTerrainValidationError("compressed terrain payload integrity mismatch")
    try:
        raw = gzip.decompress(compressed)
    except (OSError, EOFError) as error:
        raise CitywideTerrainValidationError(f"terrain payload is not valid gzip: {error}") from error
    if len(raw) != header.get("data_bytes") or hashlib.sha256(raw).hexdigest() != header.get("data_sha256"):
        raise CitywideTerrainValidationError("uncompressed terrain payload integrity mismatch")
    if len(raw) != width * height * np.dtype("<f4").itemsize:
        raise CitywideTerrainValidationError("terrain binary length does not match dimensions")
    elevations = np.frombuffer(raw, dtype="<f4")
    finite = np.isfinite(elevations)
    if np.isinf(elevations).any() or not finite.any():
        raise CitywideTerrainValidationError("terrain contains infinite values or no valid samples")
    no_data_count = int(np.isnan(elevations).sum())
    if no_data_count != header.get("no_data_count") or int(finite.sum()) != header.get("valid_pixel_count"):
        raise CitywideTerrainValidationError("terrain NoData/valid counts disagree with header")
    minimum = float(elevations[finite].min())
    maximum = float(elevations[finite].max())
    if not math.isclose(minimum, header.get("elevation_min_relative_metres"), abs_tol=1e-4):
        raise CitywideTerrainValidationError("terrain minimum elevation disagrees with header")
    if not math.isclose(maximum, header.get("elevation_max_relative_metres"), abs_tol=1e-4):
        raise CitywideTerrainValidationError("terrain maximum elevation disagrees with header")
    source = header.get("source") or {}
    if source.get("provider") != "U.S. Geological Survey 3D Elevation Program" or source.get("license") != "US Government Public Domain":
        raise CitywideTerrainValidationError("terrain source provenance/license is invalid")
    if not isinstance(source.get("catalog_intersection_candidates"), list) or not source["catalog_intersection_candidates"]:
        raise CitywideTerrainValidationError("terrain source catalog candidates are missing")
    if not isinstance(source.get("vertical_datums"), list) or not source["vertical_datums"]:
        raise CitywideTerrainValidationError("terrain source vertical datum metadata is missing")
    frame = header.get("preview_frame") or {}
    if frame.get("status") != "provisional_not_production_world_origin":
        raise CitywideTerrainValidationError("terrain preview frame must remain explicitly provisional")
    return {
        "valid": True,
        "width": width,
        "height": height,
        "valid_pixel_count": int(finite.sum()),
        "no_data_count": no_data_count,
        "elevation_min_relative_metres": minimum,
        "elevation_max_relative_metres": maximum,
        "compressed_bytes": len(compressed),
        "uncompressed_bytes": len(raw),
        "source_catalog_candidate_count": len(source["catalog_intersection_candidates"]),
        "vertical_datums": source["vertical_datums"],
        "compressed_sha256": header["data_gzip_sha256"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    print(json.dumps(validate_citywide_terrain(args.package), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
