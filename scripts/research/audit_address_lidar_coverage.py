#!/usr/bin/env python3
"""Audit 2017 USGS LiDAR tile coverage near a residential QA address.

The address point is used only to discover source tiles. Coordinates and
address text are deliberately omitted from the retained report. LAZ files are
downloaded temporarily, validated, summarized, and deleted.
"""
from __future__ import annotations

import argparse
import json
import math
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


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


def probe_vpc_catalog(candidate: dict, aoi_bbox: dict) -> tuple[dict | None, list[dict]]:
    """Try deterministic VPC filename variants when directory browsing is blocked."""
    from urllib.parse import urljoin
    from scripts.research.inspect_usgs_lidar_resources import head_file, inspect_vpc

    base = str(candidate.get("pointCloudLink") or "").rstrip("/") + "/"
    workunit = str(candidate.get("workunit") or "")
    project = str(candidate.get("project") or "")
    filenames = [
        workunit + ".vpc",
        project + ".vpc",
        "USGS_LPC_" + project + ".vpc",
    ]
    attempts = []
    seen = set()
    for subdirectory in ("", "VPC/", "LAZ/"):
        for filename in filenames:
            url = urljoin(base, subdirectory + filename)
            if url in seen:
                continue
            seen.add(url)
            availability = head_file(url)
            attempt = {"url": url, "availability": availability}
            attempts.append(attempt)
            if availability.get("status") != 200:
                continue
            try:
                inventory = inspect_vpc(url, aoi_bbox)
                attempt["vpcFeatureCount"] = inventory.get("featureCount")
                attempt["intersectingTileCount"] = inventory.get("intersectingTileCount")
                if inventory.get("featureCount", 0) > 0:
                    return {
                        "url": url,
                        "vpcInventory": inventory,
                    }, attempts
            except (OSError, ValueError, TimeoutError) as error:
                attempt["inspectionError"] = str(error)
    return None, attempts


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


def run_audit(audit_json: Path, output_dir: Path, radius_m: float = 150.0, chunk_size: int = 1_000_000) -> dict[str, Any]:
    from scripts.research.query_usgs_lidar import create_report as query_lidar
    from scripts.research.inspect_usgs_lidar_resources import create_report as inspect_resources
    from scripts.research.inspect_usgs_lidar_points import inspect_inventory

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
                "status": "no-2017-st-louis-workunit-intersection-found",
                "query": {"radiusMeters": radius_m, "coordinatesOmitted": True},
                "preflightFeatureCount": preflight.get("featureCount"),
                "candidate2017StLouisFeatureCount": preflight.get("candidate2017StLouisFeatureCount"),
                "projectSummaries": preflight.get("projectSummaries", []),
                "warnings": preflight.get("warnings", []),
                "interpretation": "No candidate 2017 St. Louis work unit intersected this discovery AOI. Other intersecting projects, if any, must be evaluated before concluding that no useful LiDAR coverage exists.",
            }
            (output_dir / "summary.json").write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            print(json.dumps(report, indent=2, sort_keys=True))
            return report

        resources = inspect_resources(preflight)
        candidate = select_2017_candidate_resources(resources)
        if candidate is None:
            raise RuntimeError("The 2017 work-unit resources could not be resolved.")
        tiles = (candidate.get("vpcInventory") or {}).get("intersectingTiles", [])
        vpc_probe_attempts = []
        if not tiles:
            recovered, vpc_probe_attempts = probe_vpc_catalog(
                candidate, resources.get("aoiBbox") or {}
            )
            if recovered is not None:
                candidate["vpcInventory"] = recovered["vpcInventory"]
                candidate["vpcUrl"] = recovered["url"]
                tiles = candidate["vpcInventory"].get("intersectingTiles", [])
        if not tiles:
            report = {
                "schemaVersion": "1.0.0",
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "status": "2017-workunit-found-no-intersecting-laz-tiles",
                "query": {"radiusMeters": radius_m, "coordinatesOmitted": True},
                "source": {
                    "project": candidate.get("project"),
                    "workunit": candidate.get("workunit"),
                    "horizontalCRS": candidate.get("horizontalCRS"),
                    "verticalCRS": candidate.get("verticalCRS"),
                    "geoid": candidate.get("geoid"),
                },
                "warnings": candidate.get("warnings", []),
                "resourceInspection": {
                    "pointCloudDirectoryError": candidate.get("pointCloudDirectoryError"),
                    "vpcFileError": candidate.get("vpcFileError"),
                    "vpcUrlSource": candidate.get("vpcUrlSource"),
                    "metadataListingError": candidate.get("metadataListingError"),
                    "metadataObjectCount": candidate.get("metadataObjectCount"),
                },
                "vpcProbeAttempts": vpc_probe_attempts,
                "interpretation": "The work unit was found, but the VPC catalog could not be resolved or had no tile intersecting the discovery AOI.",
            }
            (output_dir / "summary.json").write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            return report

        inventory_path = temporary_path / "resource-inventory.json"
        inventory_path.write_text(
            json.dumps({"candidateResourceInspections": [candidate]}),
            encoding="utf-8",
        )
        point_inventory = inspect_inventory(
            inventory_path,
            temporary_path / "point-inventory.json",
            chunk_size,
        )
        report = sanitize_point_inventory(point_inventory, radius_m)
        report["status"] = "2017-lidar-tiles-found-and-validated"
        report["source"]["tileIds"] = [tile.get("id") for tile in tiles]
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
    args = parser.parse_args()
    run_audit(args.audit_json, args.output_dir, args.radius_m, args.chunk_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
