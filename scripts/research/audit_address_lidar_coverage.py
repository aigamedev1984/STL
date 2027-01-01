#!/usr/bin/env python3
"""Audit 2017 USGS LiDAR tile coverage near a residential QA address.

The address point is used only to discover source tiles. Coordinates and
address text are deliberately omitted from the retained report. LAZ files are
downloaded temporarily, validated, summarized, and deleted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import quote, urlparse


def build_aoi_feature(longitude: float, latitude: float, radius_m: float = 150.0) -> dict:
    """Create a WGS84 square for source-index discovery only, not measurement."""
    if not (-180.0 <= longitude <= 180.0 and -90.0 <= latitude <= 90.0):
        raise ValueError("Address point must be valid WGS84 longitude/latitude.")
    if not (25.0 <= radius_m <= 1000.0):
        raise ValueError("LiDAR discovery radius must be between 25m and 1000m.")
    lat_delta = radius_m / 111_320.0
    lon_delta = radius_m / (111_320.0 * math.cos(math.radians(latitude)))
    ring = [
        [longitude - lon_delta, latitude - lat_delta],
        [longitude + lon_delta, latitude - lat_delta],
        [longitude + lon_delta, latitude + lat_delta],
        [longitude - lon_delta, latitude + lat_delta],
        [longitude - lon_delta, latitude - lat_delta],
    ]
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {
                "purpose": "USGS LiDAR source-index tile discovery only",
                "radiusMeters": radius_m,
                "addressCoordinatesOmittedFromRetainedReport": True,
            },
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }],
    }


def select_2017_candidate_resources(resource_report: dict) -> dict | None:
    """Combine all matching St. Louis 2017 work-unit tiles deterministically."""
    candidates = []
    for item in resource_report.get("candidateResourceInspections", []):
        project = "".join(
            character for character in str(item.get("project", "")).lower()
            if character.isalnum()
        )
        if ("stlouis" in project or "saintlouis" in project) and "2017" in project:
            candidates.append(item)
    if not candidates:
        return None
    first = candidates[0]
    tiles_by_id = {}
    for candidate in candidates:
        for tile in (candidate.get("vpcInventory") or {}).get("intersectingTiles", []):
            tile_id = tile.get("id")
            if tile_id:
                tiles_by_id[str(tile_id)] = tile
    if not tiles_by_id:
        return {
            **first,
            "vpcInventory": {
                **(first.get("vpcInventory") or {}),
                "intersectingTiles": [],
                "intersectingTileCount": 0,
            },
        }
    return {
        **first,
        "vpcInventory": {
            **(first.get("vpcInventory") or {}),
            "intersectingTiles": [
                tiles_by_id[key] for key in sorted(tiles_by_id)
            ],
            "intersectingTileCount": len(tiles_by_id),
        },
    }


def candidate_from_preflight(preflight: dict) -> dict:
    """Extract the small set of fields needed to locate the 2017 VPC catalog."""
    candidates = preflight.get("candidate2017StLouisFeatures") or []
    if not candidates:
        raise RuntimeError("No 2017 St. Louis work unit was found in the USGS work-unit catalog.")

    def completeness(feature: dict) -> tuple[int, str, str]:
        attributes = feature.get("attributes") or {}
        required = ("project", "workunit", "horiz_crs", "vert_crs", "geoid", "lpc_link")
        missing_count = sum(not attributes.get(key) for key in required)
        return (
            missing_count,
            str(attributes.get("project") or ""),
            str(attributes.get("workunit") or ""),
        )

    attributes = min(candidates, key=completeness).get("attributes") or {}
    candidate = {
        "project": attributes.get("project"),
        "workunit": attributes.get("workunit"),
        "horizontalCRS": attributes.get("horiz_crs"),
        "verticalCRS": attributes.get("vert_crs"),
        "geoid": attributes.get("geoid"),
        "pointCloudLink": attributes.get("lpc_link"),
        "warnings": [],
    }
    missing = [key for key, value in candidate.items() if key != "warnings" and not value]
    if missing:
        raise RuntimeError("The work-unit index omitted required fields: {}".format(", ".join(missing)))
    return candidate


def resolve_vpc_tiles_to_rockyweb(inventory: dict, candidate: dict) -> list[dict]:
    """Resolve VPC tile IDs to their official USGS LAZ delivery URLs."""
    from urllib.parse import urljoin
    from scripts.research.inspect_usgs_lidar_resources import head_file

    base = str(candidate.get("pointCloudLink") or "").rstrip("/") + "/"
    attempts = []
    for tile in (inventory.get("intersectingTiles") or []):
        url = urljoin(base, "LAZ/{}.laz".format(tile["id"]))
        availability = head_file(url)
        attempts.append({
            "tileId": tile.get("id"),
            "source": "usgs-rockyweb",
            "url": url,
            "availability": availability,
        })
        tile["dataUrl"] = url
        tile["availability"] = availability
        tile["sourceMirror"] = "usgs-rockyweb"
    return attempts


def probe_vpc_catalog(candidate: dict, aoi_bbox: dict, allow_rockyweb: bool = True) -> tuple[dict | None, list[dict]]:
    """Try deterministic VPC filename variants when directory browsing is blocked."""
    from urllib.parse import urljoin
    from scripts.research.inspect_usgs_lidar_resources import (
        S3_BUCKET_URL,
        head_file,
        inspect_vpc,
    )

    point_cloud_link = str(candidate.get("pointCloudLink") or "").rstrip("/")
    base = point_cloud_link + "/"
    workunit = str(candidate.get("workunit") or "")
    project = str(candidate.get("project") or "")
    attempts = []
    filenames = [
        workunit + ".vpc",
        project + ".vpc",
        "USGS_LPC_" + project + ".vpc",
    ]

    # Probe exact public National Map S3 object paths first. Avoid listing an
    # entire project directory (which can contain hundreds of LAZ objects).
    parsed_path = urlparse(point_cloud_link).path
    marker = "/Datasets/Staged/"
    if marker in parsed_path:
        relative_prefix = parsed_path.split(marker, 1)[1].strip("/")
        s3_prefix = "StagedProducts/" + relative_prefix + "/"
        for filename in filenames:
            vpc_url = S3_BUCKET_URL + quote(s3_prefix + filename, safe="/")
            availability = head_file(vpc_url)
            attempt = {
                "source": "public-national-map-s3",
                "url": vpc_url,
                "availability": availability,
            }
            attempts.append(attempt)
            if availability.get("status") != 200:
                continue
            try:
                inventory = inspect_vpc(vpc_url, aoi_bbox)
                attempt["vpcFeatureCount"] = inventory.get("featureCount")
                attempt["intersectingTileCount"] = inventory.get("intersectingTileCount")
                if inventory.get("intersectingTileCount", 0) > 0:
                    return {"url": vpc_url, "vpcInventory": inventory}, attempts
            except (OSError, ValueError, TimeoutError) as error:
                attempt["inspectionError"] = str(error)

    if not allow_rockyweb:
        return None, attempts

    seen = set()
    for filename in filenames:
        url = urljoin(base, filename)
        if url in seen:
            continue
        seen.add(url)
        availability = head_file(url)
        attempt = {"source": "rockyweb-fallback", "url": url, "availability": availability}
        attempts.append(attempt)
        if availability.get("status") != 200:
            continue
        try:
            inventory = inspect_vpc(url, aoi_bbox)
            attempt["vpcFeatureCount"] = inventory.get("featureCount")
            attempt["intersectingTileCount"] = inventory.get("intersectingTileCount")
            if inventory.get("intersectingTileCount", 0) > 0:
                return {
                    "url": url,
                    "vpcInventory": inventory,
                }, attempts
        except (OSError, ValueError, TimeoutError) as error:
            attempt["inspectionError"] = str(error)
    return None, attempts


def download_tile_without_content_length(url: str, destination: Path) -> dict:
    """Stream and hash a LAZ tile when the server omits HEAD Content-Length."""
    from scripts.research.inspect_usgs_lidar_points import (
        DOWNLOAD_CHUNK_BYTES,
        RETRYABLE_HTTP,
        USER_AGENT,
    )

    request = Request(
        url,
        headers={"Accept-Encoding": "identity", "User-Agent": USER_AGENT},
        method="GET",
    )
    for attempt in range(4):
        digest = hashlib.sha256()
        received = 0
        try:
            with urlopen(request, timeout=120) as response, destination.open("wb") as output:
                status = response.status
                while True:
                    block = response.read(DOWNLOAD_CHUNK_BYTES)
                    if not block:
                        break
                    output.write(block)
                    digest.update(block)
                    received += len(block)
            if received <= 0:
                raise ValueError("Downloaded LAZ tile is empty.")
            return {
                "httpStatus": status,
                "bytes": received,
                "sha256": digest.hexdigest(),
                "sizeVerified": False,
                "sizeVerification": "server omitted Content-Length; verified by LAS header and VPC point count",
            }
        except HTTPError as error:
            destination.unlink(missing_ok=True)
            if error.code not in RETRYABLE_HTTP or attempt == 3:
                raise
            retry_after = error.headers.get("Retry-After")
            try:
                delay = int(retry_after)
            except (TypeError, ValueError):
                delay = min(60 * (2 ** attempt), 300) if error.code == 429 else min(2 ** (attempt + 1), 20)
            time.sleep(min(max(delay, 1), 300))
        except (URLError, TimeoutError):
            destination.unlink(missing_ok=True)
            if attempt == 3:
                raise
            time.sleep(min(2 ** (attempt + 1), 20))
        except Exception:
            destination.unlink(missing_ok=True)
            raise
    raise RuntimeError("LAZ download retry budget exhausted.")


def inspect_selected_tiles(candidate: dict, chunk_size: int, temporary_path: Path, retain_laz_dir: Path | None = None) -> dict:
    """Validate and summarize the selected VPC tiles without requiring HEAD sizes."""
    from collections import Counter
    from datetime import datetime, timezone
    from scripts.research.inspect_usgs_lidar_points import (
        CLASSIFICATION_NAMES,
        _counter_dict,
        download_tile,
        inspect_tile,
        package_version,
    )

    tiles = (candidate.get("vpcInventory") or {}).get("intersectingTiles", [])
    tile_results = []
    local_dir = retain_laz_dir or temporary_path
    local_dir.mkdir(parents=True, exist_ok=True)
    for tile in tiles:
        availability = tile.get("availability") or {}
        content_length = availability.get("contentLength")
        local_path = local_dir / "{}.laz".format(tile["id"])
        if content_length is not None and str(content_length).isdigit():
            download = download_tile(tile["dataUrl"], local_path, int(content_length))
            download["sizeVerified"] = True
            download["sizeVerification"] = "download byte count matched HTTP Content-Length"
        else:
            download = download_tile_without_content_length(tile["dataUrl"], local_path)
        result = inspect_tile(tile, local_path, download, chunk_size)
        result["availabilityStatus"] = availability.get("status")
        result["sourceMirror"] = tile.get("sourceMirror") or urlparse(tile.get("dataUrl", "")).netloc
        tile_results.append(result)
        if retain_laz_dir is None:
            local_path.unlink(missing_ok=True)

    total_points = sum(tile["las"]["pointCount"] for tile in tile_results)
    total_bytes = sum(tile["download"]["bytes"] for tile in tile_results)
    combined_classes = Counter()
    for tile in tile_results:
        for code, count in tile["classificationCounts"].items():
            combined_classes[int(code)] += int(count)

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "U.S. Geological Survey 3D Elevation Program",
        "project": candidate["project"],
        "workunit": candidate["workunit"],
        "horizontalCRS": candidate["horizontalCRS"],
        "verticalCRS": candidate["verticalCRS"],
        "geoid": candidate["geoid"],
        "tileCount": len(tile_results),
        "totalPointCount": total_points,
        "totalDownloadedBytes": total_bytes,
        "totalDownloadedMiB": round(total_bytes / (1024 * 1024), 3),
        "combinedClassificationCounts": _counter_dict(combined_classes),
        "classificationNames": {
            code: CLASSIFICATION_NAMES.get(int(code), "User-defined or reserved")
            for code in _counter_dict(combined_classes)
        },
        "tiles": tile_results,
        "method": {
            "reader": "laspy {} with lazrs {}".format(package_version("laspy"), package_version("lazrs")),
            "versions": {
                "laspy": package_version("laspy"),
                "lazrs": package_version("lazrs"),
                "pyproj": package_version("pyproj"),
            },
            "chunkSize": chunk_size,
            "sourceData": "Intersecting LAZ tiles downloaded to a temporary directory and deleted after inspection.",
            "output": "Aggregate metadata only; no source point records or LAZ files are retained.",
            "sizeVerification": "HTTP Content-Length is checked when available; otherwise streamed SHA-256, LAS header, VPC point count, CRS, and bounds are validated.",
        },
    }


def sanitize_point_inventory(point_inventory: dict, radius_m: float) -> dict:
    """Retain useful QA aggregates without address coordinates or raw point data."""
    candidate = {
        "project": point_inventory.get("project"),
        "workunit": point_inventory.get("workunit"),
        "horizontalCRS": point_inventory.get("horizontalCRS"),
        "verticalCRS": point_inventory.get("verticalCRS"),
        "geoid": point_inventory.get("geoid"),
    }
    tiles = []
    for tile in point_inventory.get("tiles", []):
        download = tile.get("download") or {}
        las = tile.get("las") or {}
        tiles.append({
            "id": tile.get("id"),
            "pointCount": las.get("pointCount"),
            "downloadBytes": download.get("bytes"),
            "downloadSha256": download.get("sha256"),
            "downloadSizeVerified": download.get("sizeVerified"),
            "availabilityStatus": tile.get("availabilityStatus"),
            "sourceMirror": tile.get("sourceMirror"),
            "classificationCounts": tile.get("classificationCounts"),
            "returnNumberCounts": tile.get("returnNumberCounts"),
            "numberOfReturnsCounts": tile.get("numberOfReturnsCounts"),
            "classReturnNumberCounts": tile.get("classReturnNumberCounts"),
            "classZRangesMeters": tile.get("classZRangesMeters"),
            "pointDensityPerSquareMeterOfHeaderBounds": tile.get("pointDensityPerSquareMeterOfHeaderBounds"),
            "intensity": tile.get("intensity"),
            "maxBoundDifferenceFromVPCm": las.get("maxBoundDifferenceFromVPCm"),
        })
    return {
        "schemaVersion": "1.0.0",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "status": "source-coverage-and-tile-inventory-only",
        "source": {
            "provider": "U.S. Geological Survey 3D Elevation Program",
            "project": candidate.get("project"),
            "workunit": candidate.get("workunit"),
            "horizontalCRS": candidate.get("horizontalCRS"),
            "verticalCRS": candidate.get("verticalCRS"),
            "geoid": candidate.get("geoid"),
        },
        "query": {
            "purpose": "Address-area source tile discovery only",
            "radiusMeters": radius_m,
            "coordinatesOmitted": True,
        },
        "coverage": {
            "tileCount": point_inventory.get("tileCount"),
            "totalPointCount": point_inventory.get("totalPointCount"),
            "totalDownloadedBytes": point_inventory.get("totalDownloadedBytes"),
            "totalDownloadedMiB": point_inventory.get("totalDownloadedMiB"),
            "combinedClassificationCounts": point_inventory.get("combinedClassificationCounts"),
            "classificationNames": point_inventory.get("classificationNames"),
            "tiles": tiles,
        },
        "processing": point_inventory.get("method"),
        "interpretation": [
            "The AOI is used only to discover intersecting source tiles; tile-wide point counts are not local AOI counts.",
            "LAS class 1 remains unclassified and must not be treated as buildings.",
            "A lack of class-6 points in the previously inspected downtown tiles does not imply that the residential tile has the same classification distribution.",
            "The 2017 St. Louis acquisition is leaf-off season; its point returns may provide complementary roof evidence beneath deciduous canopy.",
            "No raw LAZ files or point records are retained in this report or artifact.",
        ],
    }


def run_audit(audit_json: Path, output_dir: Path, radius_m: float = 150.0, chunk_size: int = 1_000_000, retain_laz_dir: Path | None = None) -> dict[str, Any]:
    from scripts.research.query_usgs_lidar import create_report as query_lidar
    from scripts.research.inspect_usgs_lidar_resources import aoi_bbox_from_report
    address_audit = json.loads(audit_json.read_text(encoding="utf-8"))
    query = address_audit.get("query") or {}
    longitude = float(query["longitude"])
    latitude = float(query["latitude"])
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="stl-address-lidar-") as temporary:
        temporary_path = Path(temporary)
        aoi_path = temporary_path / "source-index-aoi.geojson"
        aoi_path.write_text(
            json.dumps(build_aoi_feature(longitude, latitude, radius_m)),
            encoding="utf-8",
        )
        preflight = query_lidar(aoi_path)
        if not preflight.get("candidate2017StLouisFeatures"):
            report = {
                "schemaVersion": "1.0.0",
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "status": "no-2017-st-louis-workunit-catalog-match",
                "query": {"radiusMeters": radius_m, "coordinatesOmitted": True},
                "preflightFeatureCount": preflight.get("featureCount"),
                "candidate2017StLouisWorkUnitCount": preflight.get("candidate2017StLouisWorkUnitCount"),
                "projectSummaries": preflight.get("projectSummaries", []),
                "warnings": preflight.get("warnings", []),
                "interpretation": "No 2017 St. Louis work-unit record was found in the full USGS catalog inventory. This is not a geographic coverage conclusion; the TNM product search and downstream tile-footprint inspection provide separate evidence.",
            }
            (output_dir / "summary.json").write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            print(json.dumps(report, indent=2, sort_keys=True))
            return report

        candidate = candidate_from_preflight(preflight)
        aoi_bbox = aoi_bbox_from_report(preflight)
        recovered, vpc_probe_attempts = probe_vpc_catalog(candidate, aoi_bbox)
        if recovered is not None:
            candidate["vpcInventory"] = recovered["vpcInventory"]
            candidate["vpcUrl"] = recovered["url"]
        tiles = (candidate.get("vpcInventory") or {}).get("intersectingTiles", [])

        resource_inspection = {}
        metadata_matches = []
        tile_grid_objects = []
        resource_warnings = []
        rate_limited = any(
            int((attempt.get("availability") or {}).get("status") or 0) == 429
            or "429" in str(attempt.get("inspectionError", ""))
            for attempt in vpc_probe_attempts
        )
        if not tiles and not rate_limited:
            # Only pay for the full metadata inventory if direct VPC lookup fails.
            from scripts.research.inspect_usgs_lidar_resources import (
                create_report as inspect_resources,
            )
            resources = inspect_resources(preflight)
            inspected_candidate = select_2017_candidate_resources(resources)
            if inspected_candidate is not None:
                resource_inspection = {
                    "pointCloudDirectoryError": inspected_candidate.get("pointCloudDirectoryError"),
                    "vpcFileError": inspected_candidate.get("vpcFileError"),
                    "vpcUrlSource": inspected_candidate.get("vpcUrlSource"),
                    "metadataListingError": inspected_candidate.get("metadataListingError"),
                    "metadataObjectCount": inspected_candidate.get("metadataObjectCount"),
                }
                metadata_matches = inspected_candidate.get("aoiIntersectingMetadataXml", [])
                tile_grid_objects = inspected_candidate.get("tileGridObjects", [])
                resource_warnings = inspected_candidate.get("warnings", [])
                fallback_tiles = (inspected_candidate.get("vpcInventory") or {}).get("intersectingTiles", [])
                if fallback_tiles:
                    candidate["vpcInventory"] = inspected_candidate["vpcInventory"]
                    tiles = fallback_tiles

        if not tiles:
            report = {
                "schemaVersion": "1.0.0",
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "status": (
                    "2017-workunit-found-vpc-rate-limited"
                    if rate_limited
                    else "2017-workunit-found-no-intersecting-laz-tiles"
                ),
                "query": {"radiusMeters": radius_m, "coordinatesOmitted": True},
                "source": {
                    "project": candidate.get("project"),
                    "workunit": candidate.get("workunit"),
                    "horizontalCRS": candidate.get("horizontalCRS"),
                    "verticalCRS": candidate.get("verticalCRS"),
                    "geoid": candidate.get("geoid"),
                },
                "warnings": resource_warnings,
                "resourceInspection": resource_inspection,
                "vpcProbeAttempts": vpc_probe_attempts,
                "metadataAoiMatches": [
                    {
                        "key": item.get("key"),
                        "sizeBytes": item.get("sizeBytes"),
                        "url": item.get("url"),
                        "geographicBbox": item.get("geographicBbox"),
                        "metadataDetails": item.get("metadataDetails"),
                        "error": item.get("error"),
                    }
                    for item in metadata_matches
                ],
                "tileGridObjects": [
                    {
                        "key": item.get("key"),
                        "sizeBytes": item.get("sizeBytes"),
                        "lastModified": item.get("lastModified"),
                        "url": item.get("url"),
                    }
                    for item in tile_grid_objects
                ],
                "interpretation": (
                    "The 2017 work unit was found, but its VPC endpoint is currently rate-limited. "
                    "No repeated requests were made; metadata and tile-grid fallback were deferred."
                    if rate_limited
                    else "The work unit was found, but no intersecting LAZ tile could be resolved from the VPC or metadata inventory."
                ),
            }
            (output_dir / "summary.json").write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            print(json.dumps(report, indent=2, sort_keys=True))
            return report

        tile_url_resolution_attempts = resolve_vpc_tiles_to_rockyweb(candidate["vpcInventory"], candidate)
        try:
            point_inventory = inspect_selected_tiles(
                candidate,
                chunk_size,
                temporary_path,
                retain_laz_dir,
            )
        except HTTPError as error:
            failed_url = urlparse(error.url or "")
            report = {
                "schemaVersion": "1.0.0",
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "status": "2017-lidar-tile-download-failed",
                "query": {"radiusMeters": radius_m, "coordinatesOmitted": True},
                "source": {
                    "project": candidate.get("project"),
                    "workunit": candidate.get("workunit"),
                    "horizontalCRS": candidate.get("horizontalCRS"),
                    "verticalCRS": candidate.get("verticalCRS"),
                    "geoid": candidate.get("geoid"),
                    "tileIds": [tile.get("id") for tile in tiles],
                    "tileCount": len(tiles),
                    "tileSourceHosts": sorted({
                        urlparse(tile.get("dataUrl", "")).netloc for tile in tiles
                    }),
                    "tileAvailability": [
                        {
                            "tileId": tile.get("id"),
                            "status": (tile.get("availability") or {}).get("status"),
                            "contentLength": (tile.get("availability") or {}).get("contentLength"),
                            "sourceMirror": tile.get("sourceMirror"),
                        }
                        for tile in tiles
                    ],
                    "tileUrlResolutionAttempts": tile_url_resolution_attempts,
                },
                "downloadError": {
                    "httpStatus": error.code,
                    "reason": str(error.reason),
                    "host": failed_url.netloc,
                    "path": failed_url.path,
                },
                "interpretation": "The 2017 VPC identifies an intersecting tile, but the advertised file URL returned an HTTP error. No point data or derived geometry was retained.",
            }
            (output_dir / "summary.json").write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            print(json.dumps(report, indent=2, sort_keys=True))
            return report
        report = sanitize_point_inventory(point_inventory, radius_m)
        if retain_laz_dir is not None:
            report["processing"]["sourceData"] = "LAZ files were temporarily retained only for the immediately following roof-surface candidate extraction and must be deleted before artifact upload."
            report["processing"]["output"] = "Aggregate metadata and separate research-only roof-surface candidates; raw LAZ files and point records are not retained."
        report["status"] = "2017-lidar-tiles-found-and-validated"
        report["source"]["tileIds"] = [tile.get("id") for tile in tiles]
        report["source"]["vpcCatalogUrl"] = candidate.get("vpcUrl")
        report["source"]["tileUrlResolutionAttempts"] = tile_url_resolution_attempts
        report["source"]["tileSourceHosts"] = sorted({
            str(tile.get("sourceMirror") or urlparse(tile.get("dataUrl", "")).netloc)
            for tile in tiles
        })
        report["source"]["tilePointCount"] = sum(
            int(tile.get("pointCount") or 0) for tile in tiles
        )
        report["source"]["tileCount"] = len(tiles)
        report["source"]["vpcCatalogTileCount"] = (
            candidate.get("vpcInventory") or {}
        ).get("featureCount")
        report["warnings"] = candidate.get("warnings", [])
        (output_dir / "summary.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(report, indent=2, sort_keys=True))
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-json", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--radius-m", type=float, default=150.0)
    parser.add_argument("--chunk-size", type=int, default=1_000_000)
    parser.add_argument("--retain-laz-dir", type=Path, default=None, help="Temporary directory for immediate derived analysis; delete before uploading artifacts.")
    args = parser.parse_args()
    run_audit(args.audit_json, args.output_dir, args.radius_m, args.chunk_size, args.retain_laz_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
