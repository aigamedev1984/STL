#!/usr/bin/env python3
"""Audit authoritative PROJ operations for STL's known source CRSs.

Research-only. This reports operation metadata and grid availability; it does not
transform or rewrite any production geometry.
"""
from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path
from typing import Any

import pyproj
from pyproj import CRS, Transformer
from pyproj.aoi import AreaOfInterest
from pyproj.database import get_authorities
from pyproj.transformer import TransformerGroup

TARGET_CRS = "EPSG:6344"
SOURCE_CRSES = (
    "EPSG:4326",   # Overture / OSM GeoJSON longitude-latitude
    "EPSG:4269",   # NAD83 geographic, realization unspecified
    "EPSG:26915",  # NAD83 / UTM 15N (e.g. Missouri GRS layer metadata)
    "EPSG:4759",   # NAD83(NSRS2007), candidate for NADCON5 CONUS grids
    "EPSG:6318",   # NAD83(2011) geographic
    "EPSG:3857",   # CityWorks Web Mercator layer
)
AOI = AreaOfInterest(
    west_lon_degree=-90.33771567496971,
    south_lat_degree=38.51850425421473,
    east_lon_degree=-90.14946765520892,
    north_lat_degree=38.78779295866304,
)


def _grid(grid: Any) -> dict[str, Any]:
    return {
        "short_name": getattr(grid, "short_name", None),
        "full_name": getattr(grid, "full_name", None),
        "url": getattr(grid, "url", None),
        "available": getattr(grid, "available", None),
        "direct_download": getattr(grid, "direct_download", None),
        "open_license": getattr(grid, "open_license", None),
    }


def _operation(operation: Any) -> dict[str, Any]:
    return {
        "name": getattr(operation, "name", None),
        "method_name": getattr(operation, "method_name", None),
        "accuracy_m": (
            float(operation.accuracy)
            if getattr(operation, "accuracy", None) is not None
            and operation.accuracy >= 0
            else None
        ),
        "grids": [_grid(grid) for grid in getattr(operation, "grids", ())],
    }


def _transformer(transformer: Any) -> dict[str, Any]:
    return {
        "description": transformer.description,
        "accuracy_m": (
            float(transformer.accuracy)
            if transformer.accuracy is not None and transformer.accuracy >= 0
            else None
        ),
        "definition": transformer.definition,
        "operations": [_operation(op) for op in transformer.operations],
    }


def audit_source(source_text: str) -> dict[str, Any]:
    source = CRS.from_user_input(source_text)
    captured: list[str] = []
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        group = TransformerGroup(
            source,
            CRS.from_user_input(TARGET_CRS),
            always_xy=True,
            area_of_interest=AOI,
            allow_ballpark=False,
        )
        captured = [str(item.message) for item in caught]

    available = [_transformer(item) for item in group.transformers]
    unavailable = [_operation(item) for item in group.unavailable_operations]
    return {
        "source_crs": source.to_string(),
        "source_name": source.name,
        "target_crs": TARGET_CRS,
        "best_available": bool(group.best_available),
        "available_operation_count": len(available),
        "available_operations": available,
        "unavailable_operation_count": len(unavailable),
        "unavailable_operations": unavailable,
        "warnings": captured,
        "interpretation": (
            "PROJ operation accuracy is the stated accuracy of the coordinate operation, "
            "not the positional accuracy of the source data."
        ),
    }


def build_report(grid_dir: str | None = None) -> dict[str, Any]:
    if grid_dir:
        pyproj.datadir.append_data_dir(str(Path(grid_dir).resolve()))
    results = []
    for source in SOURCE_CRSES:
        try:
            results.append(audit_source(source))
        except Exception as exc:  # preserve all CRS results even if one fails
            results.append({"source_crs": source, "error": f"{type(exc).__name__}: {exc}"})
    return {
        "schema_version": 1,
        "purpose": "research-only source-CRS operation and grid-availability audit",
        "target_crs": TARGET_CRS,
        "area_of_interest_wgs84": {
            "west": AOI.west_lon_degree,
            "south": AOI.south_lat_degree,
            "east": AOI.east_lon_degree,
            "north": AOI.north_lat_degree,
        },
        "grid_directory": str(Path(grid_dir).resolve()) if grid_dir else None,
        "environment": {
            "pyproj_version": pyproj.__version__,
            "proj_version": pyproj.proj_version_str,
            "proj_data_directory": pyproj.datadir.get_data_dir(),
            "proj_network_enabled": pyproj.network.is_network_enabled(),
        },
        "sources": results,
        "ncat_control_validation": _validate_ncat_control() if grid_dir else None,
        "safety": [
            "No source coordinates or production geometry are transformed by this audit.",
            "No ballpark operation is accepted.",
            "A missing grid is reported, not silently downloaded or substituted.",
            "The 4 m figure in the 2026-12-28 citywide inventory belongs to the temporary AOI bounding-box inverse-projection/acquisition calculation; it is not a production building-geometry accuracy statement.",
            "Operation accuracy does not establish the source dataset's positional accuracy.",
            "A source realization must be confirmed from its actual metadata before selecting an operation.",
        ],
    }


def _validate_ncat_control() -> dict[str, Any]:
    # Original NGS PID API/datasheet coordinates for JC0188 in NAD83(1986).
    # Do not use the transformed latitude/longitude from the NCAT result as input.
    # This is a datum-operation cross-check, not a statement of monument accuracy
    # (the source position is estimated +/- 3 m).
    source_lon, source_lat = -90.1851111111, 38.6241500000
    expected_easting, expected_northing = 745052.345, 4278828.094
    transformer = Transformer.from_crs(
        "EPSG:4269", TARGET_CRS, always_xy=True,
        allow_ballpark=False, only_best=True,
    )
    east, north = transformer.transform(source_lon, source_lat, errcheck=True)
    east_residual = float(east - expected_easting)
    north_residual = float(north - expected_northing)
    return {
        "pid": "JC0188",
        "source_datum": "NAD83(1986), EPSG:4269",
        "target_datum": "NAD83(2011), EPSG:6344",
        "source_longitude_latitude": [source_lon, source_lat],
        "proj_easting_northing_m": [float(east), float(north)],
        "ncat_easting_northing_m": [expected_easting, expected_northing],
        "residual_east_m": east_residual,
        "residual_north_m": north_residual,
        "horizontal_residual_m": (east_residual ** 2 + north_residual ** 2) ** 0.5,
        "acceptance_limit_m": 0.10,
        "within_acceptance_limit": (east_residual ** 2 + north_residual ** 2) ** 0.5 <= 0.10,
        "caveat": "NCAT transformation residual only; source monument horizontal position remains approximately +/- 3 m.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="artifacts/coordinate-operation-audit.json")
    parser.add_argument("--grid-dir", default=None, help="Additional directory containing locally pinned PROJ grids")
    args = parser.parse_args()
    report = build_report(args.grid_dir)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "grid_directory": report["grid_directory"],
        "ncat_control_validation": report["ncat_control_validation"],
        "pyproj_version": report["environment"]["pyproj_version"],
        "proj_version": report["environment"]["proj_version"],
        "proj_network_enabled": report["environment"]["proj_network_enabled"],
        "sources": [
            {
                "source_crs": item["source_crs"],
                "best_available": item.get("best_available"),
                "available_operation_count": item.get("available_operation_count"),
                "unavailable_operation_count": item.get("unavailable_operation_count"),
                "error": item.get("error"),
            }
            for item in report["sources"]
        ],
    }, indent=2, sort_keys=True))
    sources_ok = all("error" not in item for item in report["sources"])
    control_ok = report["ncat_control_validation"] is None or report["ncat_control_validation"]["within_acceptance_limit"]
    return 0 if sources_ok and control_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
