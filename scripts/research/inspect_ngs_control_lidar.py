#!/usr/bin/env python3
"""Inspect 2017 LiDAR returns around NOAA NGS control candidates.

Only aggregate statistics are written. Raw LAZ files and point records remain
temporary. This tool is a feature-identification aid, not an accuracy claim.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from scripts.research.inspect_usgs_lidar_points import download_tile

DEFAULT_MAX_RADIUS_METERS = 20.0
RADII_METERS = (1.0, 2.0, 3.0, 5.0, 10.0, 20.0)
HEIGHT_TOLERANCES_METERS = (0.10, 0.25, 0.50, 1.00)
CHUNK_SIZE = 1_000_000


def tile_id_from_vpc_id(value: str) -> str:
    match = re.search(r"_(\d{4}_\d{4})$", value)
    if not match:
        raise ValueError("Unrecognized VPC tile identifier: {}".format(value))
    return match.group(1)


def tile_intersects_control(projected_bbox: list[float], x: float, y: float, radius: float) -> bool:
    if len(projected_bbox) != 6:
        raise ValueError("VPC projectedBbox must contain six values.")
    min_x, min_y, _min_z, max_x, max_y, _max_z = map(float, projected_bbox)
    return not (
        x + radius < min_x or x - radius > max_x
        or y + radius < min_y or y - radius > max_y
    )


def build_controls(ncat_summary: dict, datasheet_summary: dict) -> list[dict]:
    details = {item["pid"]: item for item in datasheet_summary["records"]}
    controls = []
    for transform in ncat_summary["transformations"]:
        pid = transform["pid"]
        if transform.get("targetDatum") != "NAD83(2011)" or transform.get("utmZone") != 15:
            continue
        detail = details.get(pid, {})
        controls.append({
            "pid": pid,
            "designation": detail.get("designation", pid),
            "eastingMeters": float(transform["eastingMeters"]),
            "northingMeters": float(transform["northingMeters"]),
            "horizontalPositionAccuracy": detail.get("horizontalEstimatedAccuracyMeters"),
            "horizontalOrder": detail.get("horizontalOrder"),
            "horizontalClass": detail.get("horizontalClass"),
            "verticalDatum": detail.get("verticalDatum"),
            "orthometricHeightMeters": detail.get("orthometricHeightMeters"),
            "monument": detail.get("monument"),
            "setting": detail.get("setting"),
            "relativeLocation": detail.get("relativeLocation"),
            "sourceDatum": transform.get("sourceDatum"),
            "targetDatum": transform.get("targetDatum"),
        })
    return controls


def select_tiles_for_controls(vpc_tiles: list[dict], inventory_tiles: list[dict], controls: list[dict], radius: float):
    inventory_by_id = {item["id"]: item for item in inventory_tiles}
    selected = {}
    control_tiles = {control["pid"]: [] for control in controls}
    for vpc_tile in vpc_tiles:
        tile_id = tile_id_from_vpc_id(vpc_tile["id"])
        inventory = inventory_by_id.get(tile_id)
        if inventory is None:
            continue
        intersects = []
        for control in controls:
            if tile_intersects_control(
                vpc_tile["projectedBbox"],
                control["eastingMeters"],
                control["northingMeters"],
                radius,
            ):
                intersects.append(control["pid"])
                control_tiles[control["pid"]].append(tile_id)
        if intersects:
            selected[tile_id] = {
                "id": tile_id,
                "url": vpc_tile["dataUrl"],
                "expectedBytes": int(inventory["downloadBytes"]),
                "expectedPointCount": int(inventory["pointCount"]),
                "expectedSha256": inventory["sha256"],
                "projectedBbox": list(map(float, vpc_tile["projectedBbox"])),
                "controlPids": sorted(intersects),
            }
    return list(selected.values()), control_tiles


def _percentile(values, percentile: float):
    import numpy as np

    if len(values) == 0:
        return None
    return round(float(np.percentile(values, percentile)), 3)


def _z_stats(values) -> dict:
    import numpy as np

    if len(values) == 0:
        return {"count": 0}
    return {
        "count": int(len(values)),
        "minimum": round(float(np.min(values)), 3),
        "p50": _percentile(values, 50),
        "p90": _percentile(values, 90),
        "p95": _percentile(values, 95),
        "maximum": round(float(np.max(values)), 3),
    }


def summarize_control_samples(control: dict, samples: dict[str, list]) -> dict:
    import numpy as np

    if not samples["x"]:
        return {
            "pid": control["pid"],
            "designation": control["designation"],
            "eastingMeters": control["eastingMeters"],
            "northingMeters": control["northingMeters"],
            "status": "no_point_returns_in_selected_tiles",
            "selectedTiles": samples["tileIds"],
        }
    x = np.concatenate(samples["x"])
    y = np.concatenate(samples["y"])
    z = np.concatenate(samples["z"])
    classification = np.concatenate(samples["classification"])
    return_number = np.concatenate(samples["returnNumber"])
    dx = x - control["eastingMeters"]
    dy = y - control["northingMeters"]
    distance = np.hypot(dx, dy)
    results = []
    for radius in RADII_METERS:
        mask = distance <= radius
        if not np.any(mask):
            results.append({"radiusMeters": radius, "pointCount": 0})
            continue
        cls = classification[mask]
        zs = z[mask]
        first = return_number[mask] == 1
        class_counts = {str(int(code)): int(count) for code, count in zip(*np.unique(cls, return_counts=True))}
        nearest_index = int(np.argmin(distance[mask]))
        local_indices = np.flatnonzero(mask)
        nearest_global = int(local_indices[nearest_index])
        highest_local = int(np.argmax(zs))
        highest_global = int(local_indices[highest_local])
        first_global = None
        if np.any(first):
            first_indices = local_indices[first]
            first_global = int(first_indices[int(np.argmax(z[first_indices]))])
        entry = {
            "radiusMeters": radius,
            "pointCount": int(np.count_nonzero(mask)),
            "firstReturnCount": int(np.count_nonzero(first)),
            "classificationCounts": class_counts,
            "allReturnZMeters": _z_stats(zs),
            "firstReturnZMeters": _z_stats(zs[first]),
            "class1ZMeters": _z_stats(zs[cls == 1]),
            "class2ZMeters": _z_stats(zs[cls == 2]),
            "nearestPoint": {
                "distanceMeters": round(float(distance[nearest_global]), 3),
                "dxMeters": round(float(dx[nearest_global]), 3),
                "dyMeters": round(float(dy[nearest_global]), 3),
                "zMeters": round(float(z[nearest_global]), 3),
                "classification": int(classification[nearest_global]),
                "returnNumber": int(return_number[nearest_global]),
            },
            "highestPoint": {
                "distanceMeters": round(float(distance[highest_global]), 3),
                "dxMeters": round(float(dx[highest_global]), 3),
                "dyMeters": round(float(dy[highest_global]), 3),
                "zMeters": round(float(z[highest_global]), 3),
                "classification": int(classification[highest_global]),
                "returnNumber": int(return_number[highest_global]),
            },
            "highestFirstReturnPoint": (
                {
                    "distanceMeters": round(float(distance[first_global]), 3),
                    "dxMeters": round(float(dx[first_global]), 3),
                    "dyMeters": round(float(dy[first_global]), 3),
                    "zMeters": round(float(z[first_global]), 3),
                    "classification": int(classification[first_global]),
                }
                if first_global is not None else None
            ),
        }
        height = control.get("orthometricHeightMeters")
        if height is not None:
            residual = zs - float(height)
            entry["verticalBenchmarkComparison"] = {
                "benchmarkHeightMeters": float(height),
                "allReturnMedianResidualMeters": _percentile(residual, 50),
                "class2MedianResidualMeters": _percentile(residual[cls == 2], 50),
                "countsWithinTolerance": {
                    str(tolerance): {
                        "allReturns": int(np.count_nonzero(np.abs(residual) <= tolerance)),
                        "class1": int(np.count_nonzero(np.abs(residual[cls == 1]) <= tolerance)),
                        "class2": int(np.count_nonzero(np.abs(residual[cls == 2]) <= tolerance)),
                    }
                    for tolerance in HEIGHT_TOLERANCES_METERS
                },
            }
        results.append(entry)
    return {
        "pid": control["pid"],
        "designation": control["designation"],
        "eastingMeters": control["eastingMeters"],
        "northingMeters": control["northingMeters"],
        "sourceDatum": control.get("sourceDatum"),
        "targetDatum": control.get("targetDatum"),
        "status": "point_returns_found",
        "horizontalPositionAccuracy": control.get("horizontalPositionAccuracy"),
        "horizontalOrder": control.get("horizontalOrder"),
        "horizontalClass": control.get("horizontalClass"),
        "verticalDatum": control.get("verticalDatum"),
        "orthometricHeightMeters": control.get("orthometricHeightMeters"),
        "monument": control.get("monument"),
        "setting": control.get("setting"),
        "relativeLocation": control.get("relativeLocation"),
        "selectedTiles": samples["tileIds"],
        "searchRadii": results,
        "interpretation": (
            "Vertical comparison is a candidate check only; confirm that the returns represent the exact monument/headwall surface."
            if control.get("orthometricHeightMeters") is not None
            else "Highest nearby returns may indicate the spire/dome feature, but point identity and source survey accuracy require independent confirmation."
        ),
    }


def inspect_controls(
    vpc_inventory_path: Path,
    point_inventory_path: Path,
    ncat_summary_path: Path,
    datasheet_summary_path: Path,
    output_path: Path,
    max_radius: float = DEFAULT_MAX_RADIUS_METERS,
) -> dict:
    import laspy
    import numpy as np

    vpc = json.loads(vpc_inventory_path.read_text(encoding="utf-8"))
    point_inventory = json.loads(point_inventory_path.read_text(encoding="utf-8"))
    ncat = json.loads(ncat_summary_path.read_text(encoding="utf-8"))
    datasheets = json.loads(datasheet_summary_path.read_text(encoding="utf-8"))
    controls = build_controls(ncat, datasheets)
    matching_resource = next(
        item for item in vpc["candidateResourceInspections"]
        if item.get("project") == point_inventory["source"]["project"]
        and item.get("workunit") == point_inventory["source"]["workUnit"]
    )
    vpc_tiles = matching_resource["vpcInventory"]["intersectingTiles"]
    selected_tiles, control_tiles = select_tiles_for_controls(
        vpc_tiles, point_inventory["tiles"], controls, max_radius
    )
    samples = {
        control["pid"]: {
            "x": [], "y": [], "z": [], "classification": [], "returnNumber": [], "tileIds": [],
        }
        for control in controls
    }
    downloads = []
    with tempfile.TemporaryDirectory(prefix="stl-ngs-control-") as temporary:
        temp_dir = Path(temporary)
        for tile in selected_tiles:
            local_path = temp_dir / (tile["id"] + ".laz")
            download = download_tile(tile["url"], local_path, tile["expectedBytes"])
            if download["sha256"] != tile["expectedSha256"]:
                raise ValueError("SHA-256 mismatch for tile {}".format(tile["id"]))
            downloads.append({
                "tile": tile["id"],
                "bytes": download["bytes"],
                "sha256": download["sha256"],
                "httpStatus": download["httpStatus"],
                "pointCount": tile["expectedPointCount"],
                "controlPids": tile["controlPids"],
            })
            with laspy.open(local_path) as reader:
                if str(reader.header.version) != "1.4" or int(reader.header.point_format.id) != 6:
                    raise ValueError("Tile {} is not LAS 1.4 point format 6".format(tile["id"]))
                if int(reader.header.point_count) != tile["expectedPointCount"]:
                    raise ValueError("Tile {} point count differs from the validated inventory".format(tile["id"]))
                header_bounds = [
                    float(reader.header.mins[0]), float(reader.header.mins[1]), float(reader.header.mins[2]),
                    float(reader.header.maxs[0]), float(reader.header.maxs[1]), float(reader.header.maxs[2]),
                ]
                if max(abs(actual - expected) for actual, expected in zip(header_bounds, tile["projectedBbox"])) > 0.02:
                    raise ValueError("Tile {} header bounds differ from VPC by more than 2 cm".format(tile["id"]))
                header_crs = reader.header.parse_crs()
                if header_crs is None:
                    raise ValueError("Tile {} has no parseable CRS".format(tile["id"]))
                crs_wkt = header_crs.to_wkt()
                if "6344" not in crs_wkt or "5703" not in crs_wkt:
                    raise ValueError("Tile {} does not use expected EPSG:6344 + EPSG:5703".format(tile["id"]))
                for points in reader.chunk_iterator(CHUNK_SIZE):
                    x = np.asarray(points.x, dtype=np.float64)
                    y = np.asarray(points.y, dtype=np.float64)
                    z = np.asarray(points.z, dtype=np.float64)
                    classification = np.asarray(points.classification, dtype=np.uint8)
                    return_number = np.asarray(points.return_number, dtype=np.uint8)
                    for control in controls:
                        if tile["id"] not in control_tiles[control["pid"]]:
                            continue
                        dx = x - control["eastingMeters"]
                        dy = y - control["northingMeters"]
                        mask = (dx * dx + dy * dy) <= max_radius * max_radius
                        if not np.any(mask):
                            continue
                        target = samples[control["pid"]]
                        target["x"].append(x[mask])
                        target["y"].append(y[mask])
                        target["z"].append(z[mask])
                        target["classification"].append(classification[mask])
                        target["returnNumber"].append(return_number[mask])
                        if tile["id"] not in target["tileIds"]:
                            target["tileIds"].append(tile["id"])
    results = []
    for control in controls:
        if not control_tiles[control["pid"]]:
            results.append({
                "pid": control["pid"],
                "designation": control["designation"],
                "eastingMeters": control["eastingMeters"],
                "northingMeters": control["northingMeters"],
                "sourceDatum": control.get("sourceDatum"),
                "targetDatum": control.get("targetDatum"),
                "status": "no_intersecting_tile_in_current_approved_inventory",
                "searchRadiusMeters": max_radius,
                "note": "The mark is outside the current four-tile Arch/downtown AOI inventory; query the adjacent USGS tile before attempting point-cloud identification.",
            })
            continue
        results.append(summarize_control_samples(control, samples[control["pid"]]))
    report = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "USGS 3DEP 2017 LiDAR and NOAA NGS control marks",
        "horizontalCRS": "EPSG:6344",
        "verticalCRS": "EPSG:5703 / NAVD88 height using GEOID12B",
        "maxSearchRadiusMeters": max_radius,
        "sourceTileCount": len(downloads),
        "sourceTiles": downloads,
        "controlCount": len(controls),
        "controlTileCoverage": control_tiles,
        "controls": results,
        "limitations": [
            "The search only inspects returns within the selected source tile bounds and the stated horizontal radius.",
            "The JC0188 source horizontal position is estimated +/- 3 m; NCAT transformation error is much smaller but does not reduce source-position uncertainty.",
            "The JC1598 and JC1590 datasheets state third-order horizontal control but do not give a numeric class or network/local accuracy.",
            "The highest nearby point is not automatically the monument point. The physical descriptions must be reconciled with the point-cloud geometry.",
            "This is a research-only point-identification and vertical-check experiment, not a published horizontal accuracy assessment.",
        ],
        "rawSourceRetention": "LAZ files are temporary and deleted after processing; no raw point records are committed or uploaded.",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "controls"}, indent=2))
    print("NGS control LiDAR inspection written to {}".format(output_path))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vpc-inventory", type=Path, default=Path("research/results/usgs-2017-arch-aoi-vpc-inventory.json"))
    parser.add_argument("--point-inventory", type=Path, default=Path("research/results/usgs-2017-lidar-point-inventory-summary.json"))
    parser.add_argument("--ncat-summary", type=Path, default=Path("research/results/ngs-control-ncat-summary.json"))
    parser.add_argument("--datasheet-summary", type=Path, default=Path("research/results/ngs-control-datasheet-summary.json"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/ngs-control-lidar-inspection.json"))
    parser.add_argument("--max-radius-meters", type=float, default=DEFAULT_MAX_RADIUS_METERS)
    args = parser.parse_args()
    if args.max_radius_meters <= 0 or args.max_radius_meters > max(RADII_METERS):
        parser.error("--max-radius-meters must be positive and no greater than 20 m")
    inspect_controls(
        args.vpc_inventory, args.point_inventory, args.ncat_summary,
        args.datasheet_summary, args.output, args.max_radius_meters,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
