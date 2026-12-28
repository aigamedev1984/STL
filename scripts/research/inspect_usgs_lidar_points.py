#!/usr/bin/env python3
"""Download and inspect the four approved 2017 St. Louis LAZ tiles.

The tool is research-only. It streams source downloads to a temporary directory,
reads LAZ in bounded chunks, writes only aggregate QA metadata, and never
commits or uploads source point-cloud files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib.metadata import version as package_version
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USER_AGENT = "STL-3D-Explorer-Research/1.0"
DOWNLOAD_CHUNK_BYTES = 1024 * 1024
POINT_CHUNK_SIZE = 1_000_000
RETRYABLE_HTTP = {429, 500, 502, 503, 504}
CLASSIFICATION_NAMES = {
    1: "Unclassified",
    2: "Ground",
    6: "Building",
    7: "Low point (noise)",
    9: "Water",
    10: "Rail",
    17: "Bridge deck",
}


def download_tile(url: str, destination: Path, expected_bytes: int) -> dict:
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
            if received != expected_bytes:
                raise ValueError(
                    "Downloaded byte count mismatch: expected {}, received {}".format(
                        expected_bytes, received
                    )
                )
            return {
                "httpStatus": status,
                "bytes": received,
                "sha256": digest.hexdigest(),
            }
        except HTTPError as error:
            destination.unlink(missing_ok=True)
            if error.code not in RETRYABLE_HTTP or attempt == 3:
                raise
            retry_after = error.headers.get("Retry-After")
            try:
                delay = int(retry_after)
            except (TypeError, ValueError):
                delay = min(2 ** (attempt + 1), 20)
            time.sleep(min(max(delay, 1), 30))
        except (URLError, TimeoutError):
            destination.unlink(missing_ok=True)
            if attempt == 3:
                raise
            time.sleep(min(2 ** (attempt + 1), 20))
        except Exception:
            destination.unlink(missing_ok=True)
            raise
    raise RuntimeError("Download retry budget exhausted.")


def _update_range(target: dict, value: float) -> None:
    value = float(value)
    target["minimum"] = min(target.get("minimum", value), value)
    target["maximum"] = max(target.get("maximum", value), value)


def _merge_counts(target: Counter, values) -> None:
    # Keep this helper independent of NumPy so it can be unit-tested directly.
    for value in values:
        target[int(value)] += 1


def _counter_dict(counter: Counter) -> dict:
    return {str(key): int(value) for key, value in sorted(counter.items())}


def inspect_tile(tile: dict, local_path: Path, download: dict, chunk_size: int) -> dict:
    try:
        import laspy
        import numpy as np
        from pyproj import CRS
    except ImportError as error:
        raise RuntimeError(
            "Install the pinned research dependencies from requirements-research-lidar.txt"
        ) from error

    classification_counts = Counter()
    return_number_counts = Counter()
    number_of_returns_counts = Counter()
    class_return_counts = defaultdict(Counter)
    class_z_ranges = {}
    flag_counts = Counter()
    intensity_total = 0
    intensity_min = None
    intensity_max = None
    points_read = 0
    z_histogram_1m = Counter()

    with laspy.open(local_path) as reader:
        header = reader.header
        if str(header.version) != "1.4":
            raise ValueError("{} is not LAS 1.4".format(tile["id"]))
        if int(header.point_format.id) != 6:
            raise ValueError("{} is not point format 6".format(tile["id"]))
        if int(header.point_count) != int(tile["pointCount"]):
            raise ValueError("{} header point count differs from VPC".format(tile["id"]))

        header_crs = header.parse_crs()
        if header_crs is None:
            raise ValueError("{} has no parseable CRS".format(tile["id"]))
        crs_text = header_crs.to_wkt()
        if "6344" not in crs_text or "5703" not in crs_text:
            raise ValueError("{} CRS does not include EPSG:6344 + EPSG:5703".format(tile["id"]))

        for points in reader.chunk_iterator(chunk_size):
            count = len(points)
            points_read += count
            classes = np.asarray(points.classification, dtype=np.uint8)
            returns = np.asarray(points.return_number, dtype=np.uint8)
            total_returns = np.asarray(points.number_of_returns, dtype=np.uint8)
            intensities = np.asarray(points.intensity, dtype=np.uint16)
            z_values = np.asarray(points.z, dtype=np.float64)

            class_values, class_counts = np.unique(classes, return_counts=True)
            for class_code, class_count in zip(class_values, class_counts):
                class_code = int(class_code)
                classification_counts[class_code] += int(class_count)
                mask = classes == class_code
                class_z = z_values[mask]
                if class_code not in class_z_ranges:
                    class_z_ranges[class_code] = {
                        "minimum": float(np.min(class_z)),
                        "maximum": float(np.max(class_z)),
                    }
                else:
                    class_z_ranges[class_code]["minimum"] = min(
                        class_z_ranges[class_code]["minimum"], float(np.min(class_z))
                    )
                    class_z_ranges[class_code]["maximum"] = max(
                        class_z_ranges[class_code]["maximum"], float(np.max(class_z))
                    )
                class_return_values, class_return_value_counts = np.unique(returns[mask], return_counts=True)
                for return_number, return_count in zip(class_return_values, class_return_value_counts):
                    class_return_counts[class_code][int(return_number)] += int(return_count)

            _merge_counts(return_number_counts, returns)
            _merge_counts(number_of_returns_counts, total_returns)
            intensity_total += int(np.sum(intensities, dtype=np.uint64))
            current_min = int(np.min(intensities))
            current_max = int(np.max(intensities))
            intensity_min = current_min if intensity_min is None else min(intensity_min, current_min)
            intensity_max = current_max if intensity_max is None else max(intensity_max, current_max)

            flag_counts["withheld"] += int(np.count_nonzero(points.withheld))
            flag_counts["overlap"] += int(np.count_nonzero(points.overlap))
            flag_counts["synthetic"] += int(np.count_nonzero(points.synthetic))
            flag_counts["keyPoint"] += int(np.count_nonzero(points.key_point))

            # One-metre vertical bins provide a compact, deterministic z profile.
            ground_or_building = (classes == 2) | (classes == 6)
            if np.any(ground_or_building):
                bins = np.floor(z_values[ground_or_building]).astype(np.int32)
                bin_values, bin_counts = np.unique(bins, return_counts=True)
                for bin_value, bin_count in zip(bin_values, bin_counts):
                    z_histogram_1m[int(bin_value)] += int(bin_count)

    if points_read != int(tile["pointCount"]):
        raise ValueError(
            "{} decoded point count mismatch: expected {}, read {}".format(
                tile["id"], tile["pointCount"], points_read
            )
        )

    bounds = {
        "minX": float(header.mins[0]),
        "minY": float(header.mins[1]),
        "minZ": float(header.mins[2]),
        "maxX": float(header.maxs[0]),
        "maxY": float(header.maxs[1]),
        "maxZ": float(header.maxs[2]),
    }
    vpc_bounds = tile["projectedBbox"]
    comparisons = {
        "minX": (bounds["minX"], float(vpc_bounds[0])),
        "minY": (bounds["minY"], float(vpc_bounds[1])),
        "minZ": (bounds["minZ"], float(vpc_bounds[2])),
        "maxX": (bounds["maxX"], float(vpc_bounds[3])),
        "maxY": (bounds["maxY"], float(vpc_bounds[4])),
        "maxZ": (bounds["maxZ"], float(vpc_bounds[5])),
    }
    max_bound_difference = max(abs(actual - expected) for actual, expected in comparisons.values())
    if max_bound_difference > 0.05:
        raise ValueError("{} decoded bounds differ from VPC by >5 cm".format(tile["id"]))

    area = max(0.0, (bounds["maxX"] - bounds["minX"]) * (bounds["maxY"] - bounds["minY"]))
    class_counts = _counter_dict(classification_counts)
    return {
        "id": tile["id"],
        "dataUrl": tile["dataUrl"],
        "datetime": tile.get("datetime"),
        "download": download,
        "las": {
            "version": str(header.version),
            "pointFormat": int(header.point_format.id),
            "pointRecordLength": int(header.point_format.size),
            "pointCount": points_read,
            "crs": {
                "horizontal": "EPSG:6344",
                "vertical": "EPSG:5703",
                "wktContainsGeoid12b": "GEOID12B" in crs_text.upper(),
                "name": header_crs.name,
            },
            "bounds": bounds,
            "maxBoundDifferenceFromVPCm": max_bound_difference,
        },
        "classificationCounts": class_counts,
        "groundClass2Count": classification_counts.get(2, 0),
        "buildingClass6Count": classification_counts.get(6, 0),
        "returnNumberCounts": _counter_dict(return_number_counts),
        "numberOfReturnsCounts": _counter_dict(number_of_returns_counts),
        "classReturnNumberCounts": {
            str(code): _counter_dict(counter)
            for code, counter in sorted(class_return_counts.items())
        },
        "classZRangesMeters": {
            str(code): values for code, values in sorted(class_z_ranges.items())
        },
        "groundAndBuildingZHistogram1m": _counter_dict(z_histogram_1m),
        "pointFlags": _counter_dict(flag_counts),
        "intensity": {
            "minimum": intensity_min,
            "maximum": intensity_max,
            "mean": intensity_total / points_read if points_read else None,
        },
        "pointDensityPerSquareMeterOfHeaderBounds": points_read / area if area else None,
    }


def inspect_inventory(inventory_path: Path, output_path: Path, chunk_size: int) -> dict:
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    candidate = inventory["candidateResourceInspections"][0]
    tiles = candidate["vpcInventory"]["intersectingTiles"]
    tile_results = []
    with tempfile.TemporaryDirectory(prefix="stl-lidar-") as temporary:
        temporary_path = Path(temporary)
        for index, tile in enumerate(tiles):
            expected_bytes = int(tile["availability"]["contentLength"])
            local_path = temporary_path / "{}.laz".format(tile["id"])
            download = download_tile(tile["dataUrl"], local_path, expected_bytes)
            tile_results.append(inspect_tile(tile, local_path, download, chunk_size))
            local_path.unlink(missing_ok=True)

    total_points = sum(tile["las"]["pointCount"] for tile in tile_results)
    total_bytes = sum(tile["download"]["bytes"] for tile in tile_results)
    combined_classes = Counter()
    for tile in tile_results:
        for code, count in tile["classificationCounts"].items():
            combined_classes[int(code)] += int(count)

    report = {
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
            "sourceData": "Four LAZ tiles downloaded to a temporary directory and deleted after inspection.",
            "output": "Aggregate metadata only; no source point records or LAZ files are retained.",
            "zHistogram": "One-metre bins for LAS classes 2 (ground) and 6 (building); z values retain NAVD88/GEOID12B vertical datum.",
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inventory",
        default="research/results/usgs-2017-arch-aoi-vpc-inventory.json",
    )
    parser.add_argument("--output", default="artifacts/usgs-2017-lidar-point-inventory.json")
    parser.add_argument("--chunk-size", type=int, default=POINT_CHUNK_SIZE)
    args = parser.parse_args()
    if args.chunk_size < 10_000:
        parser.error("--chunk-size must be at least 10,000 points")
    inspect_inventory(Path(args.inventory), Path(args.output), args.chunk_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
