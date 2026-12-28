#!/usr/bin/env python3
"""Header-only inventory of the independent 2012 St. Louis USGS LiDAR tiles.

Reads LAS public headers using HTTP byte ranges only. It never downloads or
decompresses point records. Header bounding boxes identify candidate tiles for
a later, bounded pilot. This is research-only; no heights are derived here.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    from .inspect_laz_header import (
        HEADER_RANGE_BYTES,
        epsg_codes_from_wkt,
        fetch_range,
        parse_las_header,
    )
except ImportError:
    from inspect_laz_header import (
        HEADER_RANGE_BYTES,
        epsg_codes_from_wkt,
        fetch_range,
        parse_las_header,
    )

BASE_URL = (
    "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/LPC/"
    "Projects/legacy/MO_STLOUIS_2012/LAZ"
)
AOI_DEFAULT = Path("research/aois/arch-downtown-preflight.geojson")
TILE_NUMBERS = tuple(range(1, 100))


def tile_url(tile_number: int) -> str:
    if isinstance(tile_number, bool) or not 1 <= tile_number <= 99:
        raise ValueError("2012 tile number must be between 1 and 99")
    return f"{BASE_URL}/USGS_LPC_MO_STLOUIS_2012_{tile_number:06d}.laz"


def bounds_intersect(a: dict, b: dict) -> bool:
    """Inclusive XY bounding-box intersection; inputs use min/max X/Y keys."""
    required = ("minX", "minY", "maxX", "maxY")
    if any(key not in a or key not in b for key in required):
        raise ValueError("Both bounds must contain minX, minY, maxX, and maxY")
    left = {key: float(a[key]) for key in required}
    right = {key: float(b[key]) for key in required}
    values = list(left.values()) + list(right.values())
    if not all(value == value and abs(value) != float("inf") for value in values):
        raise ValueError("Bounds must contain finite coordinates")
    if left["minX"] > left["maxX"] or left["minY"] > left["maxY"]:
        raise ValueError("First bounds are inverted")
    if right["minX"] > right["maxX"] or right["minY"] > right["maxY"]:
        raise ValueError("Second bounds are inverted")
    return not (
        left["maxX"] < right["minX"] or right["maxX"] < left["minX"]
        or left["maxY"] < right["minY"] or right["maxY"] < left["minY"]
    )


def projected_ring_bounds(ring: list, transform, subdivisions: int = 16) -> dict:
    """Project and densify a closed ring, returning a conservative XY envelope."""
    if subdivisions < 1:
        raise ValueError("subdivisions must be positive")
    if len(ring) < 4 or ring[0] != ring[-1]:
        raise ValueError("Ring must be closed and contain at least four coordinates")
    samples = []
    for first, second in zip(ring, ring[1:]):
        if len(first) < 2 or len(second) < 2:
            raise ValueError("Ring coordinates must contain X and Y")
        x1, y1 = float(first[0]), float(first[1])
        x2, y2 = float(second[0]), float(second[1])
        for index in range(subdivisions):
            fraction = index / subdivisions
            samples.append((x1 + (x2 - x1) * fraction, y1 + (y2 - y1) * fraction))
    samples.append((float(ring[-1][0]), float(ring[-1][1])))
    east, north = transform(
        [point[0] for point in samples],
        [point[1] for point in samples],
    )
    coordinates = [(float(x), float(y)) for x, y in zip(east, north)]
    if not coordinates or not all(
        x == x and y == y and abs(x) != float("inf") and abs(y) != float("inf")
        for x, y in coordinates
    ):
        raise ValueError("Projected AOI coordinates must be finite")
    return {
        "minX": min(point[0] for point in coordinates),
        "minY": min(point[1] for point in coordinates),
        "maxX": max(point[0] for point in coordinates),
        "maxY": max(point[1] for point in coordinates),
    }


def project_aoi_bounds(aoi_path: Path, source_epsg: int = 4326, target_epsg: int = 26915) -> dict:
    try:
        from pyproj import Transformer
    except ImportError as error:
        raise RuntimeError(
            "Install requirements-research-lidar.txt for AOI projection."
        ) from error

    document = json.loads(aoi_path.read_text(encoding="utf-8"))
    if document.get("type") != "FeatureCollection" or len(document.get("features", [])) != 1:
        raise ValueError("AOI must be a single-feature GeoJSON FeatureCollection")
    geometry = document["features"][0].get("geometry") or {}
    if geometry.get("type") != "Polygon":
        raise ValueError("AOI must be a Polygon")
    rings = geometry.get("coordinates") or []
    if len(rings) != 1:
        raise ValueError("AOI must have exactly one exterior ring")
    transformer = Transformer.from_crs(source_epsg, target_epsg, always_xy=True)
    return projected_ring_bounds(rings[0], transformer.transform)


def inspect_tile_header(tile_number: int) -> dict:
    url = tile_url(tile_number)
    first = fetch_range(url, 0, 16_384, timeout_seconds=10, max_attempts=2)
    header = parse_las_header(first["data"])
    # LAS VLRs can extend beyond the first 16 KiB. Re-read a larger header
    # window only when the parser reports a truncated VLR.
    if any("outside the retrieved byte range" in item or "exceeds the retrieved byte range" in item
           for item in header.get("warnings", [])):
        first = fetch_range(url, 0, HEADER_RANGE_BYTES, timeout_seconds=25)
        header = parse_las_header(first["data"])
    content_range = str(first.get("contentRange") or "")
    total_bytes = None
    if "/" in content_range and content_range.rsplit("/", 1)[1].isdigit():
        total_bytes = int(content_range.rsplit("/", 1)[1])
    wkt = header.get("wkt") or ""
    bounds = header["bounds"]
    return {
        "tileNumber": tile_number,
        "tileId": f"{tile_number:06d}",
        "dataUrl": url,
        "fileBytes": total_bytes,
        "headerBytesRead": first["bytesRead"],
        "rangeHonored": first["rangeHonored"],
        "lasSignatureValid": header["fileSignature"] == "LASF",
        "lasVersion": header["version"],
        "pointFormat": header["pointFormat"],
        "compressed": header["compressed"],
        "pointCount": header["pointCount"],
        "bounds": bounds,
        "wktEpsgCodes": epsg_codes_from_wkt(wkt),
        "wktPresent": bool(wkt),
        "vlrCount": header["vlrCount"],
        "warnings": header.get("warnings", []),
    }


def create_report(aoi_path: Path, tile_numbers=TILE_NUMBERS) -> dict:
    aoi_bounds = project_aoi_bounds(aoi_path)
    inspections = []
    failures = []

    def inspect_one(number: int) -> tuple[int, dict | None, str | None]:
        try:
            item = inspect_tile_header(number)
            item["aoiBoundsCandidate"] = bounds_intersect(item["bounds"], aoi_bounds)
            return number, item, None
        except (HTTPError, URLError, TimeoutError, ValueError, OSError) as error:
            return number, None, str(error)

    # Low concurrency respects the USGS archive rate limit; map() retains deterministic tile ordering.
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="lidar-header") as executor:
        for number, item, error in executor.map(inspect_one, tile_numbers):
            if error is not None:
                failures.append({"tileNumber": number, "error": error})
            else:
                inspections.append(item)

    candidates = [item for item in inspections if item["aoiBoundsCandidate"]]
    candidate_ids = {item["tileNumber"] for item in candidates}
    return {
        "reportSchemaVersion": "1.0.0",
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "provider": "U.S. Geological Survey 3D Elevation Program",
            "project": "MO_STLOUIS_2012",
            "collectionDates": "2012-01-29 through 2012-02-01",
            "surveyDensityPointsPerSquareMetre": 2.10,
            "horizontalCRSFromUSGSIndex": "EPSG:26915",
            "verticalCRSFromUSGSIndex": "Unknown",
            "verticalReferenceSecondaryCatalog": "OpenTopography reports NAVD88 / GEOID03 metres; not yet reconciled with USGS tile metadata and LAS headers.",
            "directory": BASE_URL,
            "metadataDirectory": BASE_URL.rsplit("/LAZ", 1)[0] + "/metadata",
            "sourceTerms": "USGS 3DEP source; verify each project metadata/terms record before any runtime distribution.",
        },
        "aoi": {
            "file": str(aoi_path),
            "inputCRS": "EPSG:4326",
            "headerComparisonCRS": "EPSG:26915",
            "projectedBounds": aoi_bounds,
        },
        "inventory": {
            "expectedTileCount": len(tile_numbers),
            "inspectedTileCount": len(inspections),
            "failedTileCount": len(failures),
            "aoiBoundingBoxCandidateTileCount": len(candidates),
            "aoiBoundingBoxCandidateTileNumbers": sorted(candidate_ids),
            "candidatePointCount": sum(int(item.get("pointCount") or 0) for item in candidates),
            "candidateFileBytes": sum(int(item.get("fileBytes") or 0) for item in candidates),
            "allTileHeadersInspected": len(inspections) == len(tile_numbers) and not failures,
        },
        "tiles": inspections,
        "failures": failures,
        "interpretation": {
            "independentAcquisitionFrom2017": True,
            "buildingClassPresenceVerified": False,
            "verticalDatumVerified": False,
            "heightDerivationPerformed": False,
            "productionEligible": False,
            "note": "This is a header-only coverage inventory. Bounding-box overlap is a candidate-tile test, not point-level AOI clipping. No point records were downloaded or decoded, and no building heights were derived.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aoi", type=Path, default=AOI_DEFAULT)
    parser.add_argument("--tile-numbers", type=int, nargs="+", default=None,
                        help="Optional targeted tile numbers; defaults to all 99 project tiles.")
    parser.add_argument("--output", type=Path, default=Path("artifacts/usgs-2012-lidar-header-inventory.json"))
    args = parser.parse_args()
    try:
        tile_numbers = TILE_NUMBERS if args.tile_numbers is None else tuple(args.tile_numbers)
        if not tile_numbers or len(set(tile_numbers)) != len(tile_numbers):
            raise ValueError("tile numbers must be a non-empty list without duplicates")
        for number in tile_numbers:
            tile_url(number)  # validate every requested tile number
        report = create_report(args.aoi, tile_numbers=tile_numbers)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except Exception as error:
        print(f"2012 LiDAR header inventory failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report["inventory"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
