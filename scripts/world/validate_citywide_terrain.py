#!/usr/bin/env python3
"""Validate the citywide USGS 3DEP terrain grid and its compressed payload."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import zlib
from pathlib import Path

import struct


class CitywideTerrainValidationError(ValueError):
    """Raised when the citywide terrain package fails its integrity contract."""


def validate_citywide_terrain(root: Path) -> dict:
    header_path = root / "terrain-citywide.json"
    data_path = root / "terrain-citywide.bin.gz"
    try:
        if header_path.is_symlink() or data_path.is_symlink():
            raise CitywideTerrainValidationError("terrain package cannot contain symlinked header or payload files")
        if header_path.stat().st_size > 1024 * 1024:
            raise CitywideTerrainValidationError("terrain header exceeds 1 MiB")
        compressed_size = data_path.stat().st_size
        if compressed_size > 32 * 1024 * 1024:
            raise CitywideTerrainValidationError("compressed terrain payload exceeds 32 MiB")
        header = json.loads(header_path.read_text(encoding="utf-8"))
        compressed = data_path.read_bytes()
    except CitywideTerrainValidationError:
        raise
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideTerrainValidationError(f"cannot read terrain package: {error}") from error
    if not isinstance(header, dict) or header.get("type") != "STLCitywideTerrainGrid" or header.get("schema_version") not in {"1.0.0", "1.1.0"}:
        raise CitywideTerrainValidationError("unsupported citywide terrain header")
    if header.get("schema_version") == "1.1.0" and header.get("data_file") != data_path.name:
        raise CitywideTerrainValidationError("terrain data filename does not match the package payload")
    width, height = header.get("width"), header.get("height")
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 2 or value > 2048 for value in (width, height)):
        raise CitywideTerrainValidationError("terrain dimensions are invalid")
    expected_raw_bytes = width * height * 4
    if header.get("data_bytes") != expected_raw_bytes:
        raise CitywideTerrainValidationError("declared terrain byte count does not match dimensions")
    if len(compressed) != header.get("data_gzip_bytes") or hashlib.sha256(compressed).hexdigest() != header.get("data_gzip_sha256"):
        raise CitywideTerrainValidationError("compressed terrain payload integrity mismatch")
    try:
        with gzip.open(data_path, "rb") as stream:
            raw = stream.read(expected_raw_bytes + 1)
    except (OSError, EOFError, zlib.error) as error:
        raise CitywideTerrainValidationError(f"terrain payload is not valid gzip: {error}") from error
    if len(raw) != expected_raw_bytes:
        raise CitywideTerrainValidationError("decompressed terrain payload exceeds or does not match its declared dimensions")
    if len(raw) != header.get("data_bytes") or hashlib.sha256(raw).hexdigest() != header.get("data_sha256"):
        raise CitywideTerrainValidationError("uncompressed terrain payload integrity mismatch")
    if len(raw) != width * height * 4:
        raise CitywideTerrainValidationError("terrain binary length does not match dimensions")
    valid_count = 0
    no_data_count = 0
    minimum = math.inf
    maximum = -math.inf
    for (value,) in struct.iter_unpack("<f", raw):
        if math.isnan(value):
            no_data_count += 1
            continue
        if not math.isfinite(value):
            raise CitywideTerrainValidationError("terrain contains infinite values")
        valid_count += 1
        minimum = min(minimum, value)
        maximum = max(maximum, value)
    if not valid_count:
        raise CitywideTerrainValidationError("terrain contains no valid samples")
    if no_data_count != header.get("no_data_count") or valid_count != header.get("valid_pixel_count"):
        raise CitywideTerrainValidationError("terrain NoData/valid counts disagree with header")
    minimum = float(minimum)
    maximum = float(maximum)
    if not math.isclose(minimum, header.get("elevation_min_relative_metres"), abs_tol=1e-4):
        raise CitywideTerrainValidationError("terrain minimum elevation disagrees with header")
    if not math.isclose(maximum, header.get("elevation_max_relative_metres"), abs_tol=1e-4):
        raise CitywideTerrainValidationError("terrain maximum elevation disagrees with header")
    coordinate_reference = header.get("coordinate_reference") or {}
    if coordinate_reference.get("horizontal") != "EPSG:6344":
        raise CitywideTerrainValidationError("terrain horizontal coordinate reference must be EPSG:6344")
    if header.get("schema_version") == "1.1.0":
        if coordinate_reference.get("vertical") != "EPSG:5703":
            raise CitywideTerrainValidationError("terrain vertical coordinate reference must be EPSG:5703")
        if coordinate_reference.get("horizontal_axis_order") != ["east", "north"]:
            raise CitywideTerrainValidationError("terrain horizontal axis order must be [east, north]")
    source = header.get("source") or {}
    if source.get("provider") != "U.S. Geological Survey 3D Elevation Program" or source.get("license") != "US Government Public Domain":
        raise CitywideTerrainValidationError("terrain source provenance/license is invalid")
    if not isinstance(source.get("catalog_intersection_candidates"), list) or not source["catalog_intersection_candidates"]:
        raise CitywideTerrainValidationError("terrain source catalog candidates are missing")
    if not isinstance(source.get("vertical_datums"), list) or not source["vertical_datums"]:
        raise CitywideTerrainValidationError("terrain source vertical datum metadata is missing")
    frame = header.get("preview_frame") or {}
    if header.get("schema_version") == "1.0.0":
        if frame.get("status") != "provisional_not_production_world_origin":
            raise CitywideTerrainValidationError("legacy terrain frame must remain explicitly provisional")
        coordinate_contract = {"grid_registration": "legacy_unstated", "row_order": "legacy_unstated"}
    else:
        if frame.get("status") != "adopted_game_coordinate_datum":
            raise CitywideTerrainValidationError("terrain must identify the adopted game coordinate datum")
        if frame.get("anchor_precision_class") != "site_level_locator" or frame.get("survey_control") is not False:
            raise CitywideTerrainValidationError("terrain origin must be a site-level locator, not survey control")
        if frame.get("anchor_source") != "Library of Congress HAER MO-40":
            raise CitywideTerrainValidationError("terrain game datum source is invalid")
        operation = frame.get("anchor_transform_operation")
        grid_hash = frame.get("anchor_transform_grid_manifest_sha256")
        pyproj_version = frame.get("anchor_transform_pyproj_version")
        if not isinstance(operation, str) or not operation.strip():
            raise CitywideTerrainValidationError("terrain coordinate operation provenance is missing")
        if not isinstance(grid_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", grid_hash):
            raise CitywideTerrainValidationError("terrain transform grid manifest SHA-256 is invalid")
        if not isinstance(pyproj_version, str) or not pyproj_version.strip():
            raise CitywideTerrainValidationError("terrain pyproj version provenance is missing")
        accuracy = frame.get("anchor_transform_accuracy_m")
        if isinstance(accuracy, bool) or not isinstance(accuracy, (int, float)) or not math.isfinite(accuracy) or not 0 <= accuracy <= 5:
            raise CitywideTerrainValidationError("terrain anchor transform accuracy must be known and no worse than 5 m")
        if header.get("vertical_base") != "relative_to_game_coordinate_datum_elevation":
            raise CitywideTerrainValidationError("terrain elevation normalization must reference the adopted game datum")
        expected = {
            "grid_registration": "pixel_center",
            "origin_reference": "centre_of_sample_at_row_0_column_0",
            "row_order": "north_to_south",
            "column_order": "west_to_east",
            "array_order": "C_row_major",
        }
        for key, value in expected.items():
            if header.get(key) != value:
                raise CitywideTerrainValidationError(f"terrain {key} must be {value}")
        column_step, row_step = header.get("column_step_east_m"), header.get("row_step_north_m")
        spacing_east, spacing_north = header.get("spacing_east"), header.get("spacing_north")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0 for value in (column_step, spacing_east, spacing_north)):
            raise CitywideTerrainValidationError("terrain eastward step and spacing magnitudes must be finite and positive")
        if isinstance(row_step, bool) or not isinstance(row_step, (int, float)) or not math.isfinite(row_step) or row_step >= 0:
            raise CitywideTerrainValidationError("terrain northing row step must be finite and negative")
        if not math.isclose(float(spacing_east), float(column_step), rel_tol=0, abs_tol=1e-9) or not math.isclose(float(spacing_north), abs(float(row_step)), rel_tol=0, abs_tol=1e-9):
            raise CitywideTerrainValidationError("terrain spacing magnitudes do not match signed sample steps")
        for key in ("origin_east", "origin_north", "origin_east_absolute", "origin_north_absolute"):
            value = header.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise CitywideTerrainValidationError(f"terrain {key} must be finite")
        anchor_e, anchor_n = frame.get("anchor_easting"), frame.get("anchor_northing")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in (anchor_e, anchor_n)):
            raise CitywideTerrainValidationError("terrain anchor coordinates must be finite")
        if not math.isclose(header["origin_east"], header["origin_east_absolute"] - anchor_e, rel_tol=0, abs_tol=1e-6):
            raise CitywideTerrainValidationError("terrain local east origin does not match absolute pixel-centre origin")
        if not math.isclose(header["origin_north"], header["origin_north_absolute"] - anchor_n, rel_tol=0, abs_tol=1e-6):
            raise CitywideTerrainValidationError("terrain local north origin does not match absolute pixel-centre origin")
        if "little-endian float32 C-order row-major" not in str(header.get("data_encoding", "")):
            raise CitywideTerrainValidationError("terrain data encoding must declare little-endian Float32 C-order row-major")
        coordinate_contract = {"grid_registration": header["grid_registration"], "row_order": header["row_order"]}
    return {
        "valid": True,
        "width": width,
        "height": height,
        "valid_pixel_count": valid_count,
        "no_data_count": no_data_count,
        "elevation_min_relative_metres": minimum,
        "elevation_max_relative_metres": maximum,
        "compressed_bytes": len(compressed),
        "uncompressed_bytes": len(raw),
        "source_catalog_candidate_count": len(source["catalog_intersection_candidates"]),
        "vertical_datums": source["vertical_datums"],
        "compressed_sha256": header["data_gzip_sha256"],
        "schema_version": header["schema_version"],
        **coordinate_contract,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    print(json.dumps(validate_citywide_terrain(args.package), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
