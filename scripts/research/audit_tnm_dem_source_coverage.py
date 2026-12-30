#!/usr/bin/env python3
"""Discover public USGS 3DEP DEM products intersecting the preview NoData region.

The script queries TNMAccess for metadata only. It does not download elevation
products, alter terrain, or make any runtime network dependency.
"""
from __future__ import annotations

import argparse
import json
import math
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from pyproj.enums import TransformDirection

from scripts.research.audit_preview_terrain_nodata import (
    DEFAULT_BINARY,
    DEFAULT_HEADER,
    DEFAULT_ROADS,
    audit as audit_preview,
)
from scripts.world.coordinate_transform import build_transform

TNM_PRODUCTS_URL = "https://tnmaccess.nationalmap.gov/api/v1/products"
USER_AGENT = "STL-world-data-research/1.0"
QUERY_DATASETS = (
    "Digital Elevation Model (DEM) 1 meter",
    "Seamless 1-m DEM (S1M)",
    "Original Product Resolution (OPR) Digital Elevation Model (DEM)",
    "Digital Elevation Model (DEM) 1/3 arc-second",
)


def projected_bounds_to_geographic_bbox(
    bounds: dict[str, float],
    anchor_easting: float,
    anchor_northing: float,
    transformer: Any,
    edge_sample_spacing_m: float = 50.0,
) -> list[float]:
    """Transform a local EPSG:6344 rectangle to a conservative CRS84 bbox."""
    east_min = anchor_easting + float(bounds["east_min"])
    east_max = anchor_easting + float(bounds["east_max"])
    north_min = anchor_northing + float(bounds["north_min"])
    north_max = anchor_northing + float(bounds["north_max"])
    if not east_min < east_max or not north_min < north_max:
        raise ValueError("projected bounds must have positive area")
    if not math.isfinite(edge_sample_spacing_m) or edge_sample_spacing_m <= 0:
        raise ValueError("edge_sample_spacing_m must be positive and finite")

    corners = (
        (east_min, north_min), (east_min, north_max),
        (east_max, north_min), (east_max, north_max),
    )
    samples: list[tuple[float, float]] = []
    edges = (
        ((east_min, north_min), (east_min, north_max)),
        ((east_max, north_min), (east_max, north_max)),
        ((east_min, north_min), (east_max, north_min)),
        ((east_min, north_max), (east_max, north_max)),
    )
    for start, end in edges:
        distance = math.hypot(end[0] - start[0], end[1] - start[1])
        count = max(1, math.ceil(distance / edge_sample_spacing_m))
        for index in range(count + 1):
            fraction = index / count
            easting = start[0] + (end[0] - start[0]) * fraction
            northing = start[1] + (end[1] - start[1]) * fraction
            lon, lat = transformer.transform(
                easting, northing, direction=TransformDirection.INVERSE
            )
            if not math.isfinite(lon) or not math.isfinite(lat):
                raise ValueError("projected boundary inverse transform returned non-finite coordinates")
            samples.append((float(lon), float(lat)))
    if not samples:
        raise ValueError("projected bounds produced no geographic boundary samples")
    west = min(point[0] for point in samples)
    south = min(point[1] for point in samples)
    east = max(point[0] for point in samples)
    north = max(point[1] for point in samples)
    return [west, south, east, north]


def build_products_url(dataset: str, bbox: list[float], maximum: int = 100) -> str:
    if len(bbox) != 4 or not all(math.isfinite(float(value)) for value in bbox):
        raise ValueError("bbox must contain four finite coordinates")
    west, south, east, north = map(float, bbox)
    if west >= east or south >= north:
        raise ValueError("bbox must have positive area")
    if maximum < 1 or maximum > 1000:
        raise ValueError("maximum must be between 1 and 1000")
    params = {
        "bbox": ",".join(f"{value:.9f}" for value in (west, south, east, north)),
        "datasets": dataset,
        "prodFormats": "GeoTIFF",
        "outputFormat": "JSON",
        "max": str(maximum),
        "offset": "0",
    }
    return f"{TNM_PRODUCTS_URL}?{urllib.parse.urlencode(params)}"


def query_products(url: str, retries: int = 3, timeout_seconds: int = 90) -> dict[str, Any]:
    last_error: str | None = None
    attempts = 0
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(1, retries + 1):
        attempts = attempt
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                if response.status != 200:
                    raise RuntimeError(f"unexpected HTTP status {response.status}")
                payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("TNMAccess response root must be a JSON object")
            api_error = payload.get("error") or payload.get("toastMessage")
            if api_error or payload.get("showToast"):
                raise RuntimeError("TNMAccess API warning/error: " + str(api_error or payload.get("toastType")))
            items = payload.get("items", [])
            if items is None:
                items = []
            if not isinstance(items, list):
                raise ValueError("TNMAccess response 'items' must be an array")
            return {
                "status": "products_found" if items else "no_products_found",
                "http_status": 200,
                "attempts": attempts,
                "total": payload.get("total", len(items)),
                "returned_count": len(items),
                "items": items,
                "response_metadata": {
                    key: value for key, value in payload.items()
                    if key not in {"items"}
                },
                "error": None,
            }
        except (urllib.error.URLError, urllib.error.HTTPError, socket.timeout, TimeoutError,
                ConnectionError, OSError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(2 ** (attempt - 1))
    return {
        "status": "upstream_unavailable",
        "http_status": None,
        "attempts": attempts,
        "total": None,
        "returned_count": 0,
        "items": [],
        "response_metadata": {},
        "error": last_error,
    }


def run_audit(grid_dir: Path, header_path: Path, binary_path: Path, roads_path: Path) -> dict[str, Any]:
    preview_report = audit_preview(header_path, binary_path, roads_path)
    components = preview_report["terrain"]["largest_components"]
    if not components:
        raise ValueError("preview terrain contains no NoData component to investigate")
    largest = components[0]
    if not largest["touches_grid_edge"]:
        raise ValueError("largest NoData component does not touch the grid edge")

    header = json.loads(header_path.read_text(encoding="utf-8"))
    frame = header.get("preview_frame", {})
    anchor_easting = float(frame["anchor_easting"])
    anchor_northing = float(frame["anchor_northing"])
    transformer, target_crs = build_transform("OGC:CRS84", grid_dir=str(grid_dir))
    bbox = projected_bounds_to_geographic_bbox(
        largest["bounds_local_m"], anchor_easting, anchor_northing, transformer
    )

    queries = []
    for dataset in QUERY_DATASETS:
        url = build_products_url(dataset, bbox)
        result = query_products(url)
        queries.append({
            "dataset": dataset,
            "url": url,
            **result,
        })
    return {
        "schema_version": "1.0.0",
        "status": "completed",
        "query_only": True,
        "terrain_source": {
            "name": "checked-in St. Louis downtown terrain preview",
            "data_gzip_sha256": preview_report["terrain"]["data_gzip_sha256"],
            "nodata_pixels": preview_report["terrain"]["nodata_pixel_count"],
            "nodata_fraction": preview_report["terrain"]["nodata_fraction"],
            "largest_component_bounds_local_m": largest["bounds_local_m"],
            "largest_component_touches_grid_edge": largest["touches_grid_edge"],
        },
        "coordinate_transform": {
            "source_crs": "EPSG:6344",
            "target_crs": "OGC:CRS84",
            "operation": transformer.description,
            "accuracy_m": transformer.accuracy,
            "target_project_crs": target_crs.to_string(),
        },
        "geographic_bbox_wgs84": {
            "west": bbox[0], "south": bbox[1], "east": bbox[2], "north": bbox[3],
            "axis_order": "longitude, latitude",
            "edge_sampling_spacing_m_max": 50.0,
        },
        "usgs_tnm_access": {
            "api": TNM_PRODUCTS_URL,
            "documentation": "https://tnmaccess.nationalmap.gov/api/v1/docs",
            "product_license_context": "USGS 3DEP products are free of charge and without use restrictions; retain product metadata and source attribution.",
            "queries": queries,
        },
        "safety": [
            "Metadata discovery only; no DEM files are downloaded or modified.",
            "A returned tile footprint does not prove every pixel in the NoData region has valid bare-earth data.",
            "Any recovered terrain must be validated for source coverage, vertical datum, horizontal CRS, water treatment, and bridge/tunnel exclusions before use.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--header", type=Path, default=DEFAULT_HEADER)
    parser.add_argument("--binary", type=Path, default=DEFAULT_BINARY)
    parser.add_argument("--roads", type=Path, default=DEFAULT_ROADS)
    parser.add_argument("--output", type=Path, default=Path("artifacts/terrain-source-coverage.json"))
    args = parser.parse_args()
    report = run_audit(args.grid_dir, args.header, args.binary, args.roads)
    payload = json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
