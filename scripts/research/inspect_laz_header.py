#!/usr/bin/env python3
"""Inspect the original LAS 1.4 header of the LAZ tile containing the Gateway Arch.

Only HTTP byte ranges for the file header and optional EVLR metadata are read.
The point-cloud records are never downloaded or decompressed.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USER_AGENT = "STL-3D-Explorer-Research/1.0"
HEADER_RANGE_BYTES = 1_048_576
EVLR_RANGE_BYTES = 1_048_576
EPSG_PATTERN = re.compile(r'(?:AUTHORITY|ID)\["EPSG",\s*"?(\d+)"?\]')


def epsg_codes_from_wkt(wkt: str) -> list[str]:
    return sorted(set(EPSG_PATTERN.findall(wkt or "")))


def fetch_range(url: str, start: int, length: int, timeout_seconds: int = 60, max_attempts: int = 4) -> dict:
    end = start + length - 1
    request = Request(
        url,
        headers={
            "Range": "bytes={}-{}".format(start, end),
            "Accept-Encoding": "identity",
            "User-Agent": USER_AGENT,
        },
        method="GET",
    )

    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
        raise ValueError("max_attempts must be a positive integer")

    for attempt in range(max_attempts):
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                data = response.read(length)
                content_range = response.headers.get("Content-Range")
                if not data:
                    raise ValueError("The range request returned no bytes.")
                if response.status == 206 and not str(content_range or "").startswith(
                    "bytes {}-".format(start)
                ):
                    raise ValueError("The server returned an unexpected Content-Range.")
                return {
                    "status": response.status,
                    "rangeHonored": response.status == 206,
                    "contentRange": content_range,
                    "contentLength": response.headers.get("Content-Length"),
                    "bytesRead": len(data),
                    "data": data,
                }
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == max_attempts - 1:
                raise
            retry_after = error.headers.get("Retry-After")
            try:
                delay = int(retry_after)
            except (TypeError, ValueError):
                delay = min(3 * (2 ** attempt), 20)
            time.sleep(min(max(delay, 1), 30))
        except (URLError, TimeoutError):
            if attempt == max_attempts - 1:
                raise
            time.sleep(min(3 * (2 ** attempt), 20))

    raise RuntimeError("The range request exhausted its retry attempts.")


def decode_text(value: bytes) -> str:
    return value.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()


def parse_vlrs(data: bytes, header_size: int, vlr_count: int) -> tuple[list[dict], str | None, list[str]]:
    records = []
    wkt = None
    warnings = []
    offset = header_size

    for index in range(vlr_count):
        if offset + 54 > len(data):
            warnings.append("VLR {} header is outside the retrieved byte range.".format(index))
            break

        user_id = decode_text(data[offset + 2 : offset + 18])
        record_id = struct.unpack_from("<H", data, offset + 18)[0]
        record_length = struct.unpack_from("<H", data, offset + 20)[0]
        description = decode_text(data[offset + 22 : offset + 54])
        payload_start = offset + 54
        payload_end = payload_start + record_length
        record = {
            "userId": user_id,
            "recordId": record_id,
            "recordLength": record_length,
            "description": description,
        }
        records.append(record)

        if payload_end > len(data):
            warnings.append("VLR {} payload exceeds the retrieved byte range.".format(index))
            break

        if user_id == "LASF_Projection" and record_id == 2112:
            wkt = data[payload_start:payload_end].decode("utf-8", errors="replace").rstrip("\x00")
        offset = payload_end

    return records, wkt, warnings


def parse_evlrs(data: bytes, evlr_count: int) -> tuple[list[dict], str | None, list[str]]:
    records = []
    wkt = None
    warnings = []
    offset = 0

    for index in range(evlr_count):
        if offset + 60 > len(data):
            warnings.append("EVLR {} header is outside the retrieved byte range.".format(index))
            break

        user_id = decode_text(data[offset + 2 : offset + 18])
        record_id = struct.unpack_from("<H", data, offset + 18)[0]
        record_length = struct.unpack_from("<Q", data, offset + 20)[0]
        description = decode_text(data[offset + 28 : offset + 60])
        payload_start = offset + 60
        payload_end = payload_start + record_length
        records.append(
            {
                "userId": user_id,
                "recordId": record_id,
                "recordLength": record_length,
                "description": description,
            }
        )

        if payload_end > len(data):
            warnings.append("EVLR {} payload exceeds the retrieved byte range.".format(index))
            break

        if user_id == "LASF_Projection" and record_id == 2112:
            wkt = data[payload_start:payload_end].decode("utf-8", errors="replace").rstrip("\x00")
        offset = payload_end

    return records, wkt, warnings


def parse_las_header(data: bytes) -> dict:
    if len(data) < 227:
        raise ValueError("Retrieved bytes are too short for a LAS public header.")
    if data[:4] != b"LASF":
        raise ValueError("File signature is not LASF; this is not a readable LAS/LAZ header.")

    version_major = data[24]
    version_minor = data[25]
    header_size = struct.unpack_from("<H", data, 94)[0]
    point_data_offset = struct.unpack_from("<I", data, 96)[0]
    vlr_count = struct.unpack_from("<I", data, 100)[0]
    point_format_byte = data[104]
    point_format = point_format_byte & 0x3F
    compressed = bool(point_format_byte & 0x80)
    record_length = struct.unpack_from("<H", data, 105)[0]
    legacy_point_count = struct.unpack_from("<I", data, 107)[0]
    global_encoding = struct.unpack_from("<H", data, 6)[0]

    scales = [
        struct.unpack_from("<d", data, offset)[0]
        for offset in (131, 139, 147)
    ]
    offsets = [
        struct.unpack_from("<d", data, offset)[0]
        for offset in (155, 163, 171)
    ]
    bounds = {
        "maxX": struct.unpack_from("<d", data, 179)[0],
        "minX": struct.unpack_from("<d", data, 187)[0],
        "maxY": struct.unpack_from("<d", data, 195)[0],
        "minY": struct.unpack_from("<d", data, 203)[0],
        "maxZ": struct.unpack_from("<d", data, 211)[0],
        "minZ": struct.unpack_from("<d", data, 219)[0],
    }

    start_evlr = 0
    evlr_count = 0
    extended_point_count = 0
    if version_major == 1 and version_minor >= 4 and len(data) >= 375:
        start_evlr = struct.unpack_from("<Q", data, 227)[0]
        evlr_count = struct.unpack_from("<I", data, 235)[0]
        extended_point_count = struct.unpack_from("<Q", data, 247)[0]

    point_count = extended_point_count or legacy_point_count
    vlrs, wkt, warnings = parse_vlrs(data, header_size, vlr_count)

    return {
        "fileSignature": "LASF",
        "version": "{}.{}".format(version_major, version_minor),
        "headerSize": header_size,
        "pointDataOffset": point_data_offset,
        "vlrCount": vlr_count,
        "vlrs": vlrs,
        "pointFormat": point_format,
        "compressed": compressed,
        "pointRecordLength": record_length,
        "legacyPointCount": legacy_point_count,
        "extendedPointCount": extended_point_count,
        "pointCount": point_count,
        "globalEncoding": global_encoding,
        "globalEncodingWktFlag": bool(global_encoding & 0x10),
        "scales": scales,
        "offsets": offsets,
        "bounds": bounds,
        "startOfFirstEvlr": start_evlr,
        "evlrCount": evlr_count,
        "wkt": wkt,
        "warnings": warnings,
    }


def select_arch_tile(resource_report: dict, aoi_path: Path) -> tuple[dict, dict]:
    aoi = json.loads(aoi_path.read_text(encoding="utf-8"))
    feature = aoi["features"][0]
    properties = feature.get("properties") or {}
    longitude = float(properties["center_lon"])
    latitude = float(properties["center_lat"])

    candidates = []
    for inspection in resource_report.get("candidateResourceInspections", []):
        vpc = inspection.get("vpcInventory") or {}
        for tile in vpc.get("intersectingTiles", []):
            bbox = tile.get("geographicBbox") or {}
            contains_center = (
                bbox.get("west", 999) <= longitude <= bbox.get("east", -999)
                and bbox.get("south", 999) <= latitude <= bbox.get("north", -999)
            )
            if tile.get("dataUrl"):
                candidates.append((contains_center, tile))

    if not candidates:
        raise ValueError("No VPC LAZ asset was available for header inspection.")
    candidates.sort(key=lambda item: (not item[0], str(item[1].get("id") or "")))
    selected = candidates[0][1]
    if not candidates[0][0]:
        raise ValueError("No intersecting tile contains the provisional Arch center coordinate.")
    return selected, {
        "longitude": longitude,
        "latitude": latitude,
        "source": "research/aois/arch-downtown-preflight.geojson properties",
    }


def inspect_tile(tile: dict) -> dict:
    url = tile["dataUrl"]
    first_range = fetch_range(url, 0, HEADER_RANGE_BYTES)
    header = parse_las_header(first_range["data"])
    range_metadata = {
        "headerRange": {
            "status": first_range["status"],
            "rangeHonored": first_range["rangeHonored"],
            "contentRange": first_range["contentRange"],
            "bytesRead": first_range["bytesRead"],
        }
    }

    evlr_records = []
    evlr_wkt = None
    evlr_warnings = []
    evlr_start = header["startOfFirstEvlr"]
    evlr_count = header["evlrCount"]
    expected_size = (tile.get("availability") or {}).get("contentLength")
    if evlr_start and evlr_count and not header.get("wkt"):
        evlr_length = EVLR_RANGE_BYTES
        if str(expected_size or "").isdigit():
            evlr_length = min(evlr_length, max(0, int(expected_size) - evlr_start))
        if evlr_length > 0:
            evlr_range = fetch_range(url, evlr_start, evlr_length)
            evlr_records, evlr_wkt, evlr_warnings = parse_evlrs(
                evlr_range["data"], evlr_count
            )
            range_metadata["evlrRange"] = {
                "status": evlr_range["status"],
                "rangeHonored": evlr_range["rangeHonored"],
                "contentRange": evlr_range["contentRange"],
                "bytesRead": evlr_range["bytesRead"],
            }

    wkt = header.get("wkt") or evlr_wkt
    epsg_codes = epsg_codes_from_wkt(wkt or "")
    vpc_bbox = tile.get("projectedBbox") or []
    header_bounds = header["bounds"]
    bounds_match = False
    if len(vpc_bbox) == 6:
        comparisons = [
            abs(header_bounds["minX"] - vpc_bbox[0]),
            abs(header_bounds["minY"] - vpc_bbox[1]),
            abs(header_bounds["minZ"] - vpc_bbox[2]),
            abs(header_bounds["maxX"] - vpc_bbox[3]),
            abs(header_bounds["maxY"] - vpc_bbox[4]),
            abs(header_bounds["maxZ"] - vpc_bbox[5]),
        ]
        bounds_match = all(delta <= 0.05 for delta in comparisons)

    point_count_match = header["pointCount"] == tile.get("pointCount")
    content_range = str(first_range.get("contentRange") or "")
    range_total = None
    if "/" in content_range and content_range.rsplit("/", 1)[1].isdigit():
        range_total = int(content_range.rsplit("/", 1)[1])
    file_size_match = (
        range_total == int(expected_size)
        if range_total is not None and str(expected_size or "").isdigit()
        else None
    )
    return {
        "tile": {
            "id": tile.get("id"),
            "dataUrl": url,
            "vpcPointCount": tile.get("pointCount"),
            "vpcProjectedBbox": vpc_bbox,
            "vpcWktEpsgCodes": tile.get("epsgCodesInWkt"),
            "expectedFileSizeBytes": int(expected_size) if str(expected_size or "").isdigit() else None,
        },
        "rangeRequests": range_metadata,
        "header": {
            key: value for key, value in header.items()
            if key not in ("wkt", "warnings")
        },
        "vlrWktFound": bool(header.get("wkt")),
        "evlrWktFound": bool(evlr_wkt),
        "wktEpsgCodes": epsg_codes,
        "wktPreview": (wkt or "")[:4000],
        "evlrs": evlr_records,
        "validation": {
            "lasSignatureValid": header["fileSignature"] == "LASF",
            "compressedLas": header["compressed"],
            "headerRangeHonored": first_range["rangeHonored"],
            "fileSizeMatchesVPC": file_size_match,
            "pointCountMatchesVPC": point_count_match,
            "projectedBoundsMatchVPCWithin5cm": bounds_match,
            "horizontalEPSG6344InHeaderWkt": "6344" in epsg_codes,
            "verticalEPSG5703InHeaderWkt": "5703" in epsg_codes,
        },
        "warnings": header.get("warnings", []) + evlr_warnings,
    }


def select_all_tiles(resource_report: dict) -> list[dict]:
    tiles_by_id = {}
    for inspection in resource_report.get("candidateResourceInspections", []):
        vpc = inspection.get("vpcInventory") or {}
        for tile in vpc.get("intersectingTiles", []):
            if tile.get("dataUrl") and tile.get("id"):
                tiles_by_id[tile["id"]] = tile
    if not tiles_by_id:
        raise ValueError("The VPC snapshot contains no intersecting LAZ assets.")
    return [tiles_by_id[key] for key in sorted(tiles_by_id)]


def tile_validation_passed(inspection: dict) -> bool:
    required = (
        "lasSignatureValid",
        "compressedLas",
        "headerRangeHonored",
        "fileSizeMatchesVPC",
        "pointCountMatchesVPC",
        "projectedBoundsMatchVPCWithin5cm",
        "horizontalEPSG6344InHeaderWkt",
        "verticalEPSG5703InHeaderWkt",
    )
    validation = inspection.get("validation") or {}
    return all(validation.get(key) is True for key in required)


def create_report(resource_report: dict, aoi_path: Path) -> dict:
    arch_tile, arch_reference = select_arch_tile(resource_report, aoi_path)
    tiles = select_all_tiles(resource_report)
    inspections = []
    for tile in tiles:
        try:
            inspections.append(inspect_tile(tile))
        except Exception as error:
            inspections.append(
                {
                    "tile": {"id": tile.get("id"), "dataUrl": tile.get("dataUrl")},
                    "error": str(error),
                    "validation": {},
                }
            )

    arch_inspection = next(
        (item for item in inspections if item.get("tile", {}).get("id") == arch_tile.get("id")),
        None,
    )
    validated_count = sum(1 for item in inspections if tile_validation_passed(item))
    total_points = sum(int(tile.get("pointCount") or 0) for tile in tiles)
    total_bytes = sum(
        int((tile.get("availability") or {}).get("contentLength") or 0)
        for tile in tiles
    )

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": "USGS 3DEP 2017 St. Louis LAZ point cloud",
        "inspectionMethod": "HTTP byte-range reads only; no point records downloaded or decompressed",
        "archReference": arch_reference,
        "archTileId": arch_tile.get("id"),
        "tileCount": len(tiles),
        "validatedTileCount": validated_count,
        "allTileHeadersValid": validated_count == len(tiles),
        "summary": {
            "totalVPCPointCount": total_points,
            "totalSourceFileBytes": total_bytes,
        },
        "inspection": arch_inspection,
        "tileInspections": inspections,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("research/results/usgs-2017-arch-aoi-vpc-inventory.json"),
        help="JSON report produced by inspect_usgs_lidar_resources.py.",
    )
    parser.add_argument(
        "--aoi",
        type=Path,
        default=Path("research/aois/arch-downtown-preflight.geojson"),
        help="AOI GeoJSON with the approximate Arch site coordinate.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/usgs-lidar-header-inspection.json"),
        help="Path for the LAS header inspection report.",
    )
    arguments = parser.parse_args()

    try:
        resource_report = json.loads(arguments.input.read_text(encoding="utf-8"))
        report = create_report(resource_report, arguments.aoi)
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except Exception as error:
        print("LAZ header inspection failed: {}".format(error), file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, sort_keys=True))
    print("Header inspection written to {}".format(arguments.output), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
