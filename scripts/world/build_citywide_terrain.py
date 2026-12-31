#!/usr/bin/env python3
"""Build a citywide St. Louis bare-earth terrain preview from the USGS 3DEP mosaic.

The source is the public-domain USGS 3DEP dynamic elevation service. The service
selects from its best available multi-resolution DEM sources. This build is a
low-frequency terrain base for the city; the existing downtown 4 m LiDAR patch
remains the local high-detail overlay.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pyproj
import time
import urllib.error
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pyproj import CRS, Transformer
from shapely import transform as shapely_transform
from scripts.research.inspect_citywide_overture import census_city_geometry
from scripts.world.build_preview_terrain import ANCHOR, build_products
from scripts.world.coordinate_transform import build_transform, configure_grid_directory

SERVICE_URL = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer"
SERVICE_AS_OF = "2026-12-21"
TARGET_EPSG = 6344
DEFAULT_WIDTH = 768
DEFAULT_HEIGHT = 1536
DEFAULT_MARGIN_M = 1500.0
MAX_ACCEPTED_TRANSFORM_ACCURACY_M = 5.0
USER_AGENT = "STL-World-Preview/1.0 (USGS 3DEP terrain research)"


class CitywideTerrainError(ValueError):
    """Raised when citywide terrain source data cannot be validated."""


def _urlopen_with_retries(request: Request, *, timeout: int, attempts: int = 4):
    """Retry transient public-service failures without masking permanent errors."""
    if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 1:
        raise CitywideTerrainError("request attempts must be a positive integer")
    retryable_http_statuses = {408, 429, 500, 502, 503, 504}
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            if error.code not in retryable_http_statuses or attempt == attempts:
                raise
            last_error = error
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            if attempt == attempts:
                raise
            last_error = error
        time.sleep(min(2 ** (attempt - 1), 8))
    raise CitywideTerrainError(f"public terrain service request failed after retries: {last_error}") from last_error


def _finite(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise CitywideTerrainError(label + " must be finite")
    return float(value)


def _check_transform_accuracy(transformer: Transformer, label: str) -> float:
    accuracy = float(transformer.accuracy)
    if not math.isfinite(accuracy) or accuracy < 0 or accuracy > MAX_ACCEPTED_TRANSFORM_ACCURACY_M:
        raise CitywideTerrainError(
            f"{label} coordinate operation accuracy is unknown or exceeds "
            f"{MAX_ACCEPTED_TRANSFORM_ACCURACY_M:.1f} m"
        )
    return accuracy


def projected_city_bounds(year: int = 2026, margin_m: float = DEFAULT_MARGIN_M) -> tuple[dict[str, float], dict]:
    if not math.isfinite(margin_m) or margin_m < 0 or margin_m > 10000:
        raise CitywideTerrainError("context margin must be between 0 and 10,000 metres")
    grid_directory = os.environ.get("STL_NADCON5_GRID_DIR")
    if grid_directory:
        configure_grid_directory(grid_directory)
    boundary, source_crs, boundary_url = census_city_geometry(year)
    # Transform the Census NAD83 boundary directly into the project's NAD83(2011)
    # projected CRS using the same AOI-aware, grid-verified operation policy as
    # the rest of the world pipeline. The former intermediate EPSG:26915 step
    # had no explicit area of interest and PROJ reported unknown accuracy.
    to_world, _ = build_transform(source_crs.to_string(), grid_dir=grid_directory)
    world_accuracy = _check_transform_accuracy(to_world, "Census boundary to EPSG:6344")
    city_world = shapely_transform(boundary, to_world.transform, interleaved=False)
    if city_world.is_empty or not city_world.is_valid:
        raise CitywideTerrainError("Census city boundary is invalid in the world coordinate frame")
    context_world = city_world.buffer(margin_m) if margin_m else city_world
    if context_world.is_empty or not context_world.is_valid:
        raise CitywideTerrainError("Buffered city AOI is invalid in the world coordinate frame")
    west, south, east, north = context_world.bounds
    bounds = {
        "xmin": _finite(west, "minimum easting"),
        "ymin": _finite(south, "minimum northing"),
        "xmax": _finite(east, "maximum easting"),
        "ymax": _finite(north, "maximum northing"),
    }
    if bounds["xmax"] <= bounds["xmin"] or bounds["ymax"] <= bounds["ymin"]:
        raise CitywideTerrainError("Projected city terrain bounds have no area")
    return bounds, {
        "boundary_year": year,
        "boundary_source_url": boundary_url,
        "boundary_geoid": "29510",
        "boundary_source_crs": source_crs.to_string(),
        "buffer_crs": f"EPSG:{TARGET_EPSG}",
        "world_crs": f"EPSG:{TARGET_EPSG}",
        "context_margin_m": float(margin_m),
        "nadcon5_grid_directory": grid_directory,
        "boundary_to_world_operation_accuracy_m": world_accuracy,
        "world_operation_accuracy_m": world_accuracy,
        "projected_city_area_sq_km": float(city_world.area / 1_000_000.0),
        "projected_context_bounds_m": bounds,
    }


def expand_bounds_to_road_tiles(
    bounds: dict[str, float],
    road_tile_index: dict,
    anchor_e: float,
    anchor_n: float,
    coverage_margin_m: float = 100.0,
) -> tuple[dict[str, float], dict]:
    """Expand the terrain extent to cover every indexed citywide road tile."""
    if not math.isfinite(coverage_margin_m) or coverage_margin_m < 0 or coverage_margin_m > 5000:
        raise CitywideTerrainError("road coverage margin must be between 0 and 5,000 metres")
    if not all(math.isfinite(value) for value in (anchor_e, anchor_n)):
        raise CitywideTerrainError("road coverage anchor must be finite")
    if road_tile_index.get("type") != "STLPreviewRoadTileIndex":
        raise CitywideTerrainError("road tile index type is unsupported")
    coordinate_reference = road_tile_index.get("coordinate_reference") or {}
    if coordinate_reference.get("projected") != f"EPSG:{TARGET_EPSG}" or coordinate_reference.get("axis_order") != ["east", "north"]:
        raise CitywideTerrainError("road tile index must use EPSG:6344 east/north coordinates")
    tile_size = road_tile_index.get("tile_size_m")
    if isinstance(tile_size, bool) or not isinstance(tile_size, (int, float)) or not math.isclose(float(tile_size), 500.0, abs_tol=1e-6):
        raise CitywideTerrainError("road tile index must use the canonical 500 m grid")
    frame = road_tile_index.get("preview_frame") or {}
    indexed_anchor = frame.get("anchor_projected_m")
    if not isinstance(indexed_anchor, list) or len(indexed_anchor) != 2:
        raise CitywideTerrainError("road tile index anchor is missing")
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in indexed_anchor):
        raise CitywideTerrainError("road tile index anchor is invalid")
    anchor_delta = max(abs(float(indexed_anchor[0]) - anchor_e), abs(float(indexed_anchor[1]) - anchor_n))
    if anchor_delta > 0.01:
        raise CitywideTerrainError(
            f"road tile index anchor differs from the terrain anchor by {anchor_delta:.4f} m"
        )

    tiles = road_tile_index.get("tiles")
    if not isinstance(tiles, list) or not tiles:
        raise CitywideTerrainError("road tile index contains no tiles")
    local_xmin = local_ymin = math.inf
    local_xmax = local_ymax = -math.inf
    seen: set[tuple[int, int]] = set()
    for tile in tiles:
        if not isinstance(tile, dict):
            raise CitywideTerrainError("road tile index contains an invalid tile record")
        tile_x, tile_y = tile.get("tile_x"), tile.get("tile_y")
        if (
            isinstance(tile_x, bool) or not isinstance(tile_x, int)
            or isinstance(tile_y, bool) or not isinstance(tile_y, int)
            or (tile_x, tile_y) in seen
        ):
            raise CitywideTerrainError("road tile index contains invalid or duplicate tile coordinates")
        seen.add((tile_x, tile_y))
        expected = [
            tile_x * float(tile_size),
            tile_y * float(tile_size),
            (tile_x + 1) * float(tile_size),
            (tile_y + 1) * float(tile_size),
        ]
        tile_bounds = tile.get("bounds_local_m")
        if (
            not isinstance(tile_bounds, list) or len(tile_bounds) != 4
            or not all(isinstance(value, (int, float)) and math.isfinite(value) for value in tile_bounds)
            or any(abs(float(actual) - wanted) > 0.01 for actual, wanted in zip(tile_bounds, expected))
        ):
            raise CitywideTerrainError(f"road tile {tile.get('tile_id')} has invalid local bounds")
        local_xmin = min(local_xmin, expected[0])
        local_ymin = min(local_ymin, expected[1])
        local_xmax = max(local_xmax, expected[2])
        local_ymax = max(local_ymax, expected[3])

    road_bounds_projected = {
        "xmin": anchor_e + local_xmin,
        "ymin": anchor_n + local_ymin,
        "xmax": anchor_e + local_xmax,
        "ymax": anchor_n + local_ymax,
    }
    expanded = {
        "xmin": min(float(bounds["xmin"]), road_bounds_projected["xmin"] - coverage_margin_m),
        "ymin": min(float(bounds["ymin"]), road_bounds_projected["ymin"] - coverage_margin_m),
        "xmax": max(float(bounds["xmax"]), road_bounds_projected["xmax"] + coverage_margin_m),
        "ymax": max(float(bounds["ymax"]), road_bounds_projected["ymax"] + coverage_margin_m),
    }
    metadata = {
        "road_tile_count": len(tiles),
        "road_tile_extent_local_m": [local_xmin, local_ymin, local_xmax, local_ymax],
        "road_tile_extent_projected_m": [
            road_bounds_projected["xmin"], road_bounds_projected["ymin"],
            road_bounds_projected["xmax"], road_bounds_projected["ymax"],
        ],
        "coverage_margin_m": coverage_margin_m,
        "anchor_match_max_delta_m": anchor_delta,
    }
    return expanded, metadata


def grid_dimensions_for_pixel_size(
    bounds: dict[str, float],
    pixel_size_m: float,
    *,
    maximum_dimension: int = 2048,
) -> tuple[int, int]:
    if not math.isfinite(pixel_size_m) or pixel_size_m <= 0 or pixel_size_m > 100:
        raise CitywideTerrainError("target terrain pixel size must be greater than 0 and at most 100 metres")
    width = math.ceil((bounds["xmax"] - bounds["xmin"]) / pixel_size_m) + 1
    height = math.ceil((bounds["ymax"] - bounds["ymin"]) / pixel_size_m) + 1
    if width > maximum_dimension or height > maximum_dimension:
        raise CitywideTerrainError(
            f"expanded terrain grid dimensions {width}x{height} exceed the {maximum_dimension}-pixel validation limit"
        )
    return width, height


def catalog_query_url(bounds: dict[str, float]) -> str:
    geometry = {
        "xmin": bounds["xmin"], "ymin": bounds["ymin"],
        "xmax": bounds["xmax"], "ymax": bounds["ymax"],
        "spatialReference": {"wkid": TARGET_EPSG},
    }
    params = {
        "where": "1=1",
        "geometry": json.dumps(geometry, separators=(",", ":")),
        "geometryType": "esriGeometryEnvelope",
        "inSR": str(TARGET_EPSG),
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "Name,Dataset_ID,VerticalDatum,Resolution_X,Resolution_Y,Source,Best,AcquisitionDate,StartDate,EndDate",
        "returnGeometry": "false",
        "orderByFields": "Name,Dataset_ID",
        "resultRecordCount": "2000",
        "f": "json",
    }
    return SERVICE_URL + "/query?" + urlencode(params)


def fetch_source_inventory(bounds: dict[str, float], timeout: int = 90) -> list[dict]:
    request = Request(catalog_query_url(bounds), headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with _urlopen_with_retries(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if "error" in payload:
        raise CitywideTerrainError("USGS 3DEP source inventory query failed: " + json.dumps(payload["error"], sort_keys=True))
    features = payload.get("features")
    if not isinstance(features, list) or not features:
        raise CitywideTerrainError("USGS 3DEP source inventory returned no intersecting DEM sources")
    inventory = []
    for feature in features:
        attributes = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attributes, dict):
            raise CitywideTerrainError("USGS 3DEP source inventory contains a malformed record")
        inventory.append({
            "name": attributes.get("Name"),
            "dataset_id": attributes.get("Dataset_ID"),
            "vertical_datum": attributes.get("VerticalDatum"),
            "resolution_x": attributes.get("Resolution_X"),
            "resolution_y": attributes.get("Resolution_Y"),
            "source": attributes.get("Source"),
            "best_rank": attributes.get("Best"),
            "acquisition_date": attributes.get("AcquisitionDate"),
            "start_date": attributes.get("StartDate"),
            "end_date": attributes.get("EndDate"),
        })
    inventory.sort(key=lambda item: (str(item["name"]), str(item["dataset_id"])))
    return inventory


def export_dem(bounds: dict[str, float], width: int, height: int, timeout: int = 240) -> tuple[bytes, dict]:
    if not 16 <= width <= 8000 or not 16 <= height <= 8000:
        raise CitywideTerrainError("USGS 3DEP export dimensions must be between 16 and 8000 pixels")
    params = {
        "bbox": ",".join(f"{bounds[key]:.3f}" for key in ("xmin", "ymin", "xmax", "ymax")),
        "bboxSR": str(TARGET_EPSG),
        "imageSR": str(TARGET_EPSG),
        "size": f"{width},{height}",
        "format": "tiff",
        "pixelType": "F32",
        "interpolation": "RSP_BilinearInterpolation",
        "adjustAspectRatio": "false",
        "noData": "0",
        "noDataInterpretation": "esriNoDataMatchAny",
        "f": "image",
    }
    url = SERVICE_URL + "/exportImage?" + urlencode(params)
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/tiff,application/octet-stream"})
    with _urlopen_with_retries(request, timeout=timeout) as response:
        data = response.read()
        content_type = response.headers.get("Content-Type", "").lower()
    if not data or b"<html" in data[:256].lower() or b'"error"' in data[:512].lower():
        raise CitywideTerrainError("USGS 3DEP ImageServer did not return a GeoTIFF image")
    if "tiff" not in content_type and not data.startswith((b"II*\x00", b"MM\x00*")):
        raise CitywideTerrainError("USGS 3DEP response is not a TIFF image (content type: " + content_type + ")")
    return data, {"request_url": url, "content_type": content_type, "response_bytes": len(data)}


def build_citywide_terrain(
    output_dir: Path,
    *,
    year: int = 2026,
    margin_m: float = DEFAULT_MARGIN_M,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    road_tile_index_path: Path | None = None,
    road_coverage_margin_m: float = 100.0,
    target_pixel_size_m: float | None = None,
) -> dict:
    grid_directory = os.environ.get("STL_NADCON5_GRID_DIR")
    if not grid_directory:
        raise CitywideTerrainError("STL_NADCON5_GRID_DIR is required; pinned NADCON5 grids must be acquired before production-frame reprojection")
    configure_grid_directory(grid_directory)
    bounds, aoi = projected_city_bounds(year, margin_m)
    anchor_transformer, _ = build_transform("OGC:CRS84", grid_dir=grid_directory)
    _check_transform_accuracy(anchor_transformer, "Anchor to EPSG:6344")
    anchor_e, anchor_n = anchor_transformer.transform(ANCHOR["longitude"], ANCHOR["latitude"], errcheck=True)
    road_coverage_metadata = None
    if road_tile_index_path is not None:
        try:
            road_index_bytes = road_tile_index_path.read_bytes()
            road_tile_index = json.loads(road_index_bytes)
        except (OSError, json.JSONDecodeError) as error:
            raise CitywideTerrainError(f"cannot read citywide road tile index: {error}") from error
        bounds, road_coverage_metadata = expand_bounds_to_road_tiles(
            bounds,
            road_tile_index,
            float(anchor_e),
            float(anchor_n),
            road_coverage_margin_m,
        )
        road_coverage_metadata["road_tile_index_sha256"] = hashlib.sha256(road_index_bytes).hexdigest()
        aoi["road_tile_coverage"] = road_coverage_metadata
    if target_pixel_size_m is not None:
        width, height = grid_dimensions_for_pixel_size(bounds, target_pixel_size_m)
        aoi["target_pixel_size_m"] = float(target_pixel_size_m)
    aoi["terrain_bounds_m"] = dict(bounds)
    inventory = fetch_source_inventory(bounds)
    tiff, request_info = export_dem(bounds, width, height)
    header, compressed = build_products(tiff, bounds, float(anchor_e), float(anchor_n), width, height)

    header["type"] = "STLCitywideTerrainGrid"
    header["schema_version"] = "1.0.0"
    header["source"] = {
        "provider": "U.S. Geological Survey 3D Elevation Program",
        "service": "3DEPElevation ImageServer",
        "service_url": SERVICE_URL,
        "data_available_as_of": SERVICE_AS_OF,
        "product": "Multi-resolution bare-earth DEM mosaic",
        "attribution": "U.S. Geological Survey 3D Elevation Program (3DEP)",
        "license": "US Government Public Domain",
        "catalog_intersection_candidates": inventory,
        "catalog_candidate_count": len(inventory),
        "vertical_datums": sorted({str(item["vertical_datum"]) for item in inventory if item["vertical_datum"]}),
        "mosaic_policy": "USGS service default ByAttribute mosaic sorted by Best; catalog records are intersecting candidates, not a per-pixel source attribution.",
        "limitations": [
            "The dynamic service mosaics source DEMs at different native resolutions; the export is resampled to the requested citywide grid.",
            "Source rasters can have different acquisition dates and vertical-datum realizations; inventory metadata is retained for QA.",
            "The citywide grid is a broad terrain base. The existing downtown 2017 4 m DEM remains the high-detail overlay.",
            "This grid is normalized to the provisional HAER site locator and is not a production vertical datum approval.",
        ],
    }
    header["aoi"] = aoi
    header["acquisition_request"] = request_info
    header["source"]["export_sha256"] = hashlib.sha256(tiff).hexdigest()
    header["source"]["export_bytes"] = len(tiff)
    header["preview_frame"]["anchor_elevation_is_vertical_normalization_only"] = True
    header["preview_frame"]["anchor_transform_operation"] = anchor_transformer.description
    header["preview_frame"]["anchor_transform_accuracy_m"] = (
        None if anchor_transformer.accuracy is None or anchor_transformer.accuracy < 0
        else float(anchor_transformer.accuracy)
    )
    header["preview_frame"]["anchor_transform_grid_manifest_sha256"] = hashlib.sha256(
        (Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json").read_bytes()
    ).hexdigest()
    header["preview_frame"]["anchor_transform_pyproj_version"] = pyproj.__version__
    header["preview_frame"]["anchor_transform_proj_version"] = pyproj.proj_version_str

    output_dir.mkdir(parents=True, exist_ok=True)
    header_path = output_dir / "terrain-citywide.json"
    data_path = output_dir / "terrain-citywide.bin.gz"
    header_path.write_text(json.dumps(header, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    data_path.write_bytes(compressed)
    return {
        "header_file": str(header_path),
        "data_file": str(data_path),
        "width": width,
        "height": height,
        "terrain_bounds_m": dict(bounds),
        "road_tile_coverage": road_coverage_metadata,
        "spacing_east_m": header["spacing_east"],
        "spacing_north_m": header["spacing_north"],
        "valid_pixels": header["valid_pixel_count"],
        "no_data_pixels": header["no_data_count"],
        "catalog_candidate_count": len(inventory),
        "vertical_datums": header["source"]["vertical_datums"],
        "compressed_bytes": len(compressed),
        "uncompressed_bytes": header["data_bytes"],
        "sha256": header["data_gzip_sha256"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/citywide-terrain"))
    parser.add_argument("--boundary-year", type=int, default=2026)
    parser.add_argument("--context-margin-m", type=float, default=DEFAULT_MARGIN_M)
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    parser.add_argument("--road-tile-index", type=Path)
    parser.add_argument("--road-coverage-margin-m", type=float, default=100.0)
    parser.add_argument("--target-pixel-size-m", type=float)
    args = parser.parse_args()
    report = build_citywide_terrain(
        args.output_dir, year=args.boundary_year, margin_m=args.context_margin_m,
        width=args.width, height=args.height, road_tile_index_path=args.road_tile_index,
        road_coverage_margin_m=args.road_coverage_margin_m,
        target_pixel_size_m=args.target_pixel_size_m,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
