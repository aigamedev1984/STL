#!/usr/bin/env python3
"""Inspect project-specific USGS hydrographic breaklines for the terrain gap.

The Block 3 West St. Clair project geodatabase is a direct, project-specific
source for hydroflattening breaklines. This build-time inspector downloads the
public USGS package, inventories its feature classes, and extracts only
features intersecting the preview NoData region. It does not alter game data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import fiona
from pyproj.enums import TransformDirection
from shapely.affinity import translate
from shapely.geometry import box, mapping, shape
from shapely.ops import transform as transform_geometry, unary_union

from scripts.world.coordinate_transform import build_transform

SOURCE_URL = (
    "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/metadata/"
    "IL_HicksDome_FluorsparDistrict_2019_D19/IL_HicksDome_FluorsparDist_3_2019/"
    "breaklines.zip"
)
EXPECTED_ARCHIVE_BYTES = 10_836_856
MAX_ARCHIVE_BYTES = 30_000_000


class BreaklineInspectionError(ValueError):
    """Raised when the project breakline source cannot be safely inspected."""


def download_source(path: Path) -> dict[str, Any]:
    request = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "STL-world-data-research/1.0"})
    digest = hashlib.sha256()
    byte_count = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(request, timeout=120) as response, path.open("wb") as output:
            if response.status != 200:
                raise BreaklineInspectionError(f"USGS breakline source returned HTTP {response.status}")
            content_type = response.headers.get("Content-Type", "")
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                byte_count += len(chunk)
                if byte_count > MAX_ARCHIVE_BYTES:
                    raise BreaklineInspectionError("USGS breakline archive exceeds safety size limit")
                digest.update(chunk)
                output.write(chunk)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        path.unlink(missing_ok=True)
        raise BreaklineInspectionError(f"USGS breakline download failed: {error}") from error
    if byte_count != EXPECTED_ARCHIVE_BYTES:
        raise BreaklineInspectionError(
            f"USGS breakline archive size changed: {byte_count} != {EXPECTED_ARCHIVE_BYTES}"
        )
    with path.open("rb") as source:
        if source.read(4) != b"PK\x03\x04":
            raise BreaklineInspectionError("USGS breakline source is not a ZIP archive")
    return {
        "url": SOURCE_URL,
        "bytes": byte_count,
        "sha256": digest.hexdigest(),
        "content_type": content_type,
    }


def extract_archive(archive_path: Path, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        members = archive.infolist()
        if not members or len(members) > 100_000:
            raise BreaklineInspectionError("USGS breakline ZIP member count is invalid")
        total_uncompressed = sum(item.file_size for item in members)
        if total_uncompressed > 250_000_000:
            raise BreaklineInspectionError("USGS breakline ZIP expands beyond safety limit")
        for item in members:
            relative = PurePosixPath(item.filename)
            if relative.is_absolute() or ".." in relative.parts:
                raise BreaklineInspectionError("USGS breakline ZIP contains an unsafe path")
        archive.extractall(output_dir)
    geodatabases = sorted(output_dir.rglob("*.gdb"))
    if len(geodatabases) != 1 or not geodatabases[0].is_dir():
        raise BreaklineInspectionError(f"expected exactly one FileGDB, found {len(geodatabases)}")
    return geodatabases[0]


def _build_review_windows(region, audit_report_path: Path | None):
    windows = [{"id": "preview_nodata_region", "geometry": region, "kind": "nodata_region"}]
    outliers = []
    if audit_report_path is not None:
        report = json.loads(audit_report_path.read_text(encoding="utf-8"))
        outliers = (
            report.get("vertical_overlap_comparison_source_minus_preview", {})
            .get("largest_land_residual_outliers", [])
        )
    boxes = []
    for item in outliers[:20]:
        east = float(item["local_east_m"])
        north = float(item["local_north_m"])
        radius = 15.0
        boxes.append(box(east - radius, north - radius, east + radius, north + radius))
    if boxes:
        merged = unary_union(boxes)
        clusters = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
        for index, geometry in enumerate(sorted(clusters, key=lambda value: (value.bounds[0], value.bounds[1])), start=1):
            windows.append({
                "id": f"land_residual_cluster_{index}",
                "geometry": geometry,
                "kind": "vertical_residual_review",
            })
    inspection_region = unary_union([item["geometry"] for item in windows])
    report_windows = [
        {
            "id": item["id"],
            "kind": item["kind"],
            "local_bounds_m": list(item["geometry"].bounds),
        }
        for item in windows
    ]
    return inspection_region, windows, report_windows


def inspect_breaklines(
    geodatabase: Path,
    osm_snapshot_path: Path,
    grid_dir: Path,
    audit_report_path: Path | None = None,
) -> dict[str, Any]:
    snapshot = json.loads(osm_snapshot_path.read_text(encoding="utf-8"))
    frame = snapshot["coordinate_reference"]
    anchor_e = float(frame["anchor_easting"])
    anchor_n = float(frame["anchor_northing"])
    bounds = snapshot["no_data_region_local_m"]
    region = box(bounds["east_min"], bounds["north_min"], bounds["east_max"], bounds["north_max"])
    inspection_region, review_windows, report_windows = _build_review_windows(region, audit_report_path)
    layers = fiona.listlayers(str(geodatabase))
    if not layers:
        raise BreaklineInspectionError("USGS breakline FileGDB contains no feature classes")
    inventory = []
    intersecting_features = []
    for layer_name in layers:
        with fiona.open(str(geodatabase), layer=layer_name) as collection:
            source_crs = collection.crs_wkt or collection.crs
            if not source_crs:
                raise BreaklineInspectionError(f"breakline layer {layer_name} has no CRS")
            transformer, _source_crs = build_transform(str(source_crs), grid_dir=str(grid_dir))
            inverse = transformer.transform
            world_corners = [
                (anchor_e + bounds["east_min"], anchor_n + bounds["north_min"]),
                (anchor_e + bounds["east_min"], anchor_n + bounds["north_max"]),
                (anchor_e + bounds["east_max"], anchor_n + bounds["north_min"]),
                (anchor_e + bounds["east_max"], anchor_n + bounds["north_max"]),
            ]
            review_bounds = inspection_region.bounds
            world_corners = [\n                (anchor_e + review_bounds[0], anchor_n + review_bounds[1]),\n                (anchor_e + review_bounds[0], anchor_n + review_bounds[3]),\n                (anchor_e + review_bounds[2], anchor_n + review_bounds[1]),\n                (anchor_e + review_bounds[2], anchor_n + review_bounds[3]),\n            ]
            source_x, source_y = inverse(
                [point[0] for point in world_corners],
                [point[1] for point in world_corners],
                direction=TransformDirection.INVERSE,
                errcheck=True,
            )
            query_bbox = (min(source_x), min(source_y), max(source_x), max(source_y))
            feature_count = 0
            intersect_count = 0
            sample_properties = None
            for feature in collection.filter(bbox=query_bbox):
                feature_count += 1
                geometry_data = feature.get("geometry")
                if not geometry_data:
                    continue
                geometry = shape(geometry_data)
                if geometry.is_empty or not geometry.is_valid:
                    continue
                projected = transform_geometry(transformer.transform, geometry)
                local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
                clipped = local.intersection(inspection_region)
                if clipped.is_empty:
                    continue
                intersect_count += 1
                review_window_ids = [
                    item["id"] for item in review_windows
                    if clipped.intersects(item["geometry"])
                ]
                properties = dict(feature.get("properties") or {})
                if sample_properties is None:
                    sample_properties = sorted(properties.keys())
                intersecting_features.append({
                    "layer": layer_name,
                    "source_fid": feature.get("id"),
                    "geometry_type": clipped.geom_type,
                    "review_window_ids": review_window_ids,
                    "properties": properties,
                    "geometry_local_m": mapping(clipped),
                    "intersection_area_m2": float(clipped.area) if hasattr(clipped, "area") else 0.0,
                    "intersection_length_m": float(clipped.length) if hasattr(clipped, "length") else 0.0,
                })
            inventory.append({
                "layer": layer_name,
                "geometry_type": collection.schema.get("geometry"),
                "property_fields": sorted(collection.schema.get("properties", {}).keys()),
                "source_crs": str(source_crs),
                "source_feature_count_in_bbox": feature_count,
                "intersecting_feature_count": intersect_count,
                "sample_property_names": sample_properties,
                "transform_operation": transformer.description,
                "transform_accuracy_m": transformer.accuracy if transformer.accuracy is not None and transformer.accuracy >= 0 else None,
            })
    intersecting_features.sort(key=lambda item: (item["layer"], str(item["source_fid"])))
    return {
        "schema_version": "1.0.0",
        "status": "completed",
        "research_only": True,
        "source": {
            "agency": "U.S. Geological Survey",
            "project": "IL_HicksDome_FluorsparDistrict_2019_D19",
            "work_unit": "IL_HicksDome_FluorsparDist_3_2019",
            "work_unit_id": "222509",
            "block": "Block_2_West; includes St. Clair County, Illinois",
            "product": "Project-specific hydrographic breakline FileGDB",
            "url": SOURCE_URL,
            "archive_sha256": None,
            "license": "USGS public domain",
        },
        "coordinate_reference": frame,
        "region_local_m": bounds,
        "review_windows": report_windows,
        "review_window_source_report": str(audit_report_path) if audit_report_path is not None else None,
        "layer_count": len(inventory),
        "layer_inventory": inventory,
        "intersecting_feature_count": len(intersecting_features),
        "intersecting_features": intersecting_features,
        "safety": [
            "Feature class names and attributes are preserved verbatim; no unverified class is assumed to be a water polygon.",
            "The project breaklines are more specific to this DEM than a national generalized hydrography layer.",
            "No terrain candidate is accepted and no runtime or production asset is modified.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm-snapshot", type=Path, required=True)
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/usgs-hydro-breaklines"))
    parser.add_argument("--report", type=Path, default=Path("artifacts/terrain-usgs-hydro-breakline-audit.json"))
    parser.add_argument("--audit-report", type=Path, default=Path("artifacts/terrain-water-grade-audit.json"))
    args = parser.parse_args()
    archive = args.output_dir / "breaklines.zip"
    archive_info = download_source(archive)
    geodatabase = extract_archive(archive, args.output_dir / "extracted")
    report = inspect_breaklines(geodatabase, args.osm_snapshot, args.grid_dir, args.audit_report)
    report["source"].update(archive_info)
    report["source"]["archive_sha256"] = archive_info["sha256"]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
