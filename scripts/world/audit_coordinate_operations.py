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
from pyproj import CRS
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


def build_report() -> dict[str, Any]:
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
        "environment": {
            "pyproj_version": pyproj.__version__,
            "proj_version": pyproj.proj_version_str,
            "proj_data_directory": pyproj.datadir.get_data_dir(),
            "proj_network_enabled": pyproj.network.is_network_enabled(),
        },
        "sources": results,
        "safety": [
            "No source coordinates or production geometry are transformed by this audit.",
            "No ballpark operation is accepted.",
            "A missing grid is reported, not silently downloaded or substituted.",
            "The 4 m figure in the 2026-12-28 citywide inventory belongs to the temporary AOI bounding-box inverse-projection/acquisition calculation; it is not a production building-geometry accuracy statement.",
            "Operation accuracy does not establish the source dataset's positional accuracy.",
            "A source realization must be confirmed from its actual metadata before selecting an operation.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="artifacts/coordinate-operation-audit.json")
    args = parser.parse_args()
    report = build_report()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(output),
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
    return 0 if all("error" not in item for item in report["sources"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
