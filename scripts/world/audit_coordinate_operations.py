#!/usr/bin/env python3
"""Audit authoritative PROJ operations for STL's known source CRSs.

Research-only. This reports operation metadata and grid availability; it does not
transform or rewrite any production geometry.
"""
from __future__ import annotations

import argparse
import json
import math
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
    "EPSG:4152",   # NAD83(HARN), used by two NGS Missouri control marks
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
REQUIRED_GRID_NAMES_BY_SOURCE = {
    "EPSG:4269": {
        "us_noaa_nadcon5_nad83_1986_nad83_harn_conus.tif",
        "us_noaa_nadcon5_nad83_harn_nad83_fbn_conus.tif",
        "us_noaa_nadcon5_nad83_fbn_nad83_2007_conus.tif",
        "us_noaa_nadcon5_nad83_2007_nad83_2011_conus.tif",
    },
    "EPSG:4152": {
        "us_noaa_nadcon5_nad83_harn_nad83_fbn_conus.tif",
        "us_noaa_nadcon5_nad83_fbn_nad83_2007_conus.tif",
        "us_noaa_nadcon5_nad83_2007_nad83_2011_conus.tif",
    },
    "EPSG:26915": {
        "us_noaa_nadcon5_nad83_1986_nad83_harn_conus.tif",
        "us_noaa_nadcon5_nad83_harn_nad83_fbn_conus.tif",
        "us_noaa_nadcon5_nad83_fbn_nad83_2007_conus.tif",
        "us_noaa_nadcon5_nad83_2007_nad83_2011_conus.tif",
    },
    "EPSG:4759": {
        "us_noaa_nadcon5_nad83_2007_nad83_2011_conus.tif",
    },
}
EXPECTED_OPERATION_ACCURACY_M = {
    "EPSG:4326": 2.0,
    "EPSG:4269": 0.2,
    "EPSG:4152": 0.15,
    "EPSG:26915": 0.2,
    "EPSG:4759": 0.05,
    "EPSG:6318": None,
    "EPSG:3857": 2.0,
}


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


def build_report(
    grid_dir: str | None = None, require_best_available: bool = False
) -> dict[str, Any]:
    if grid_dir:
        pyproj.datadir.append_data_dir(str(Path(grid_dir).resolve()))
    pyproj.network.set_network_enabled(False)
    results = []
    for source in SOURCE_CRSES:
        try:
            results.append(audit_source(source))
        except Exception as exc:  # preserve all CRS results even if one fails
            results.append({"source_crs": source, "error": f"{type(exc).__name__}: {exc}"})

    if require_best_available:
        for result in results:
            source = result.get("source_crs")
            if result.get("best_available") is not True or not result.get("available_operations"):
                raise RuntimeError(f"No best available non-ballpark operation for {source}")
            best = result["available_operations"][0]
            expected_accuracy = EXPECTED_OPERATION_ACCURACY_M[source]
            actual_accuracy = best.get("accuracy_m")
            if expected_accuracy is None:
                if actual_accuracy is not None:
                    raise RuntimeError(f"Unexpected stated operation accuracy for {source}: {actual_accuracy}")
            elif actual_accuracy is None or not math.isclose(actual_accuracy, expected_accuracy, abs_tol=1e-9):
                raise RuntimeError(
                    f"Unexpected operation accuracy for {source}: {actual_accuracy} != {expected_accuracy}"
                )
            used_grids = {
                grid.get("short_name"): grid
                for operation in best.get("operations", [])
                for grid in operation.get("grids", [])
            }
            missing_grids = sorted(REQUIRED_GRID_NAMES_BY_SOURCE.get(source, set()) - set(used_grids))
            if missing_grids:
                raise RuntimeError(f"Selected operation for {source} is missing expected grids: {missing_grids}")
            for grid_name, grid in used_grids.items():
                if grid.get("available") is not True or grid.get("open_license") is not True:
                    raise RuntimeError(f"Selected operation uses an unavailable or non-open grid: {grid_name}")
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
        "ncat_control_validation": _validate_ncat_controls() if grid_dir else None,
        "require_best_available": require_best_available,
        "safety": [
            "No source coordinates or production geometry are transformed by this audit.",
            "No ballpark operation is accepted.",
            "A missing grid is reported, not silently downloaded or substituted.",
            "The 4 m figure in the 2026-12-28 citywide inventory belongs to the temporary AOI bounding-box inverse-projection/acquisition calculation; it is not a production building-geometry accuracy statement.",
            "Operation accuracy does not establish the source dataset's positional accuracy.",
            "A source realization must be confirmed from its actual metadata before selecting an operation.",
        ],
    }


def _validate_ncat_controls() -> list[dict[str, Any]]:
    """Compare source-frame coordinates with published NOAA NGS NCAT outputs."""
    controls = (
        {
            "pid": "JC0188",
            "source_crs": "EPSG:4269",
            "source_frame": "NAD83(1986)",
            "source_lon": -90.18511111111111,
            "source_lat": 38.62415,
            "ncat_easting_m": 745052.345,
            "ncat_northing_m": 4278828.094,
            "tolerance_m": 0.05,
            "source_position_note": "NGS datasheet horizontal position estimate +/- 3 m.",
        },
        {
            "pid": "JC1598",
            "source_crs": "EPSG:4152",
            "source_frame": "NAD83(HARN), mapped from Missouri NAD83(1997:MO)",
            "source_lon": -90.18930172777779,
            "source_lat": 38.6256908,
            "ncat_easting_m": 744682.340,
            "ncat_northing_m": 4278988.444,
            "tolerance_m": 0.05,
            "source_position_note": "NGS third-order horizontal position; no numeric local/network accuracy is published in the datasheet.",
        },
        {
            "pid": "JC1590",
            "source_crs": "EPSG:4152",
            "source_frame": "NAD83(HARN), mapped from Missouri NAD83(1997:MO)",
            "source_lon": -90.20532486111111,
            "source_lat": 38.612415472222224,
            "ncat_easting_m": 743332.107,
            "ncat_northing_m": 4277472.340,
            "tolerance_m": 0.05,
            "source_position_note": "NGS third-order horizontal position; no numeric local/network accuracy is published in the datasheet.",
        },
    )
    results = []
    for control in controls:
        transformer = Transformer.from_crs(
            control["source_crs"],
            TARGET_CRS,
            always_xy=True,
            allow_ballpark=False,
            only_best=True,
        )
        east, north = transformer.transform(
            control["source_lon"], control["source_lat"], errcheck=True
        )
        east_residual = float(east - control["ncat_easting_m"])
        north_residual = float(north - control["ncat_northing_m"])
        residual = (east_residual ** 2 + north_residual ** 2) ** 0.5
        results.append({
            **control,
            "proj_easting_m": float(east),
            "proj_northing_m": float(north),
            "residual_east_m": east_residual,
            "residual_north_m": north_residual,
            "horizontal_residual_m": residual,
            "within_acceptance_limit": residual <= control["tolerance_m"],
        })
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="artifacts/coordinate-operation-audit.json")
    parser.add_argument("--grid-dir", default=None, help="Additional directory containing locally pinned PROJ grids")
    parser.add_argument("--require-best-available", action="store_true", help="Fail unless every listed source CRS has a non-ballpark operation")
    args = parser.parse_args()
    report = build_report(args.grid_dir, args.require_best_available)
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
    control_ok = report["ncat_control_validation"] is None or all(
        item["within_acceptance_limit"] for item in report["ncat_control_validation"]
    )
    best_available_ok = not args.require_best_available or all(
        item.get("best_available") is True for item in report["sources"]
    )
    return 0 if sources_ok and control_ok and best_available_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
