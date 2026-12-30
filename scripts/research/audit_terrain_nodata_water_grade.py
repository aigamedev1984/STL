#!/usr/bin/env python3
"""Build a research-only terrain candidate using OSM water and grade masks.

The script samples USGS 2019 St. Clair OPR DEM tiles at the existing preview
grid centres, excludes OSM-mapped water from ground fill, and audits OSM road
grade classes intersecting the NoData strip. It never modifies runtime assets.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pyproj
import rasterio
from affine import Affine
from pyproj.enums import TransformDirection
from rasterio.features import rasterize
from shapely.affinity import translate
from shapely.geometry import LineString, box, mapping, shape
from shapely.ops import transform as transform_geometry, unary_union

from scripts.research.audit_preview_terrain_nodata import (
    DEFAULT_BINARY,
    DEFAULT_HEADER,
    DEFAULT_ROADS,
    audit as audit_preview,
)
from scripts.world.coordinate_transform import build_transform

WATER_POLYGON_TAGS = {
    "natural": {"water"},
    "waterway": {"riverbank"},
    "landuse": {"reservoir", "basin"},
}


def is_water_polygon(tags: dict[str, Any]) -> bool:
    for key, values in WATER_POLYGON_TAGS.items():
        if tags.get(key) in values:
            return True
    return bool(tags.get("water"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_osm_export(osm_dir: Path) -> tuple[dict[str, Any], dict[str, Path]]:
    manifest_path = osm_dir / "manifest.json"
    corridor_manifest_path = osm_dir / "road-corridor-ir" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    corridor_manifest = json.loads(corridor_manifest_path.read_text(encoding="utf-8"))
    paths = {
        "features": osm_dir / "features.geojsonl.gz",
        "relations": osm_dir / "relations.geojsonl.gz",
        "corridors": osm_dir / "road-corridor-ir" / "corridors.jsonl.gz",
    }
    for key, path in paths.items():
        expected = (
            manifest["assets"][key]["compressed_sha256"]
            if key != "corridors"
            else corridor_manifest["assets"]["corridors"]["sha256"]
        )
        if _sha256(path) != expected:
            raise ValueError(f"OSM artifact checksum mismatch for {key}")
    return {
        "geometry_manifest": manifest,
        "corridor_manifest": corridor_manifest,
        "geometry_manifest_sha256": _sha256(manifest_path),
        "corridor_manifest_sha256": _sha256(corridor_manifest_path),
    }, paths


def _load_water_polygons(
    paths: dict[str, Path],
    transformer: Any,
    region_local: Any,
    anchor_easting: float,
    anchor_northing: float,
) -> tuple[Any, list[dict[str, Any]], int]:
    seen: set[str] = set()
    polygons = []
    details: list[dict[str, Any]] = []
    invalid_count = 0
    for key in ("features", "relations"):
        with gzip.open(paths[key], "rt", encoding="utf-8") as source:
            for line in source:
                feature = json.loads(line)
                feature_id = str(feature.get("id", ""))
                if feature_id in seen:
                    continue
                seen.add(feature_id)
                geometry = feature.get("geometry") or {}
                if geometry.get("type") not in ("Polygon", "MultiPolygon"):
                    continue
                tags = (feature.get("properties") or {}).get("tags") or {}
                if not is_water_polygon(tags):
                    continue
                projected = transform_geometry(transformer.transform, shape(geometry))
                local = translate(projected, xoff=-anchor_easting, yoff=-anchor_northing)
                if local.is_empty or not local.intersects(region_local):
                    continue
                if not local.is_valid:
                    invalid_count += 1
                    continue
                clipped = local.intersection(region_local)
                if clipped.is_empty or clipped.area <= 0:
                    continue
                polygons.append(local)
                details.append({
                    "feature_id": feature_id,
                    "source_object_id": (feature.get("properties") or {}).get("source_object_id"),
                    "tags": tags,
                    "intersection_area_m2": float(clipped.area),
                    "geometry": mapping(clipped),
                })
    return (unary_union(polygons) if polygons else None), details, invalid_count


def _residual_summary(values: np.ndarray) -> dict[str, Any]:
    if values.size == 0:
        return {"count": 0}
    absolute = np.abs(values)
    return {
        "count": int(values.size),
        "mean_m": float(np.mean(values, dtype=np.float64)),
        "median_m": float(np.median(values)),
        "rmse_m": float(np.sqrt(np.mean(np.square(values), dtype=np.float64))),
        "p95_absolute_m": float(np.percentile(absolute, 95)),
        "p99_absolute_m": float(np.percentile(absolute, 99)),
        "maximum_absolute_m": float(np.max(absolute)),
        "minimum_m": float(np.min(values)),
        "maximum_m": float(np.max(values)),
    }


def _audit_road_grades(corridors_path: Path, region_local: Any) -> dict[str, Any]:
    grade_counts: dict[str, int] = {}
    grade_lengths: dict[str, float] = {}
    intersecting: list[dict[str, Any]] = []
    invalid = 0
    with gzip.open(corridors_path, "rt", encoding="utf-8") as source:
        for line in source:
            corridor = json.loads(line)
            geometry = corridor.get("geometry") or {}
            if geometry.get("type") != "LineString":
                continue
            line_geometry = LineString(geometry.get("coordinates") or [])
            if line_geometry.is_empty or not line_geometry.is_valid:
                invalid += 1
                continue
            if not line_geometry.intersects(region_local):
                continue
            clipped = line_geometry.intersection(region_local)
            if clipped.is_empty or clipped.length <= 0:
                continue
            grade = str((corridor.get("grade") or {}).get("classification", "unknown"))
            grade_counts[grade] = grade_counts.get(grade, 0) + 1
            grade_lengths[grade] = grade_lengths.get(grade, 0.0) + float(clipped.length)
            intersecting.append({
                "osm_way_id": str((corridor.get("source") or {}).get("object_id", "")),
                "name": (corridor.get("semantics") or {}).get("name"),
                "road_class": corridor.get("road_class"),
                "grade_classification": grade,
                "grade_signature": (corridor.get("grade") or {}).get("signature"),
                "intersection_length_m": float(clipped.length),
                "geometry": mapping(clipped),
            })
    intersecting.sort(key=lambda item: (item["grade_classification"], item["name"] or "", item["osm_way_id"]))
    return {
        "corridor_count": len(intersecting),
        "invalid_corridor_geometry_count": invalid,
        "counts_by_grade": dict(sorted(grade_counts.items())),
        "intersection_length_m_by_grade": dict(sorted(grade_lengths.items())),
        "corridors": intersecting,
    }


def audit_and_build_candidate(
    osm_export_dir: Path,
    opr_tile_dir: Path,
    grid_dir: Path,
    candidate_output: Path,
    water_mask_output: Path,
    osm_mask_output: Path,
    osm_artifact_run_id: int,
) -> dict[str, Any]:
    header = json.loads(DEFAULT_HEADER.read_text(encoding="utf-8"))
    compressed = DEFAULT_BINARY.read_bytes()
    if hashlib.sha256(compressed).hexdigest() != header["data_gzip_sha256"]:
        raise ValueError("preview terrain compressed checksum mismatch")
    raw = gzip.decompress(compressed)
    if hashlib.sha256(raw).hexdigest() != header["data_sha256"]:
        raise ValueError("preview terrain uncompressed checksum mismatch")
    width, height = int(header["width"]), int(header["height"])
    preview = np.frombuffer(raw, dtype="<f4").reshape((height, width)).copy()
    no_data = ~np.isfinite(preview)
    if int(np.count_nonzero(no_data)) != int(header["no_data_count"]):
        raise ValueError("preview terrain NoData count mismatch")

    frame = header["preview_frame"]
    anchor_e = float(frame["anchor_easting"])
    anchor_n = float(frame["anchor_northing"])
    origin_e = float(header["origin_east"])
    origin_n = float(header["origin_north"])
    dx, dy = float(header["spacing_east"]), float(header["spacing_north"])
    columns, rows = np.meshgrid(np.arange(width), np.arange(height))
    grid_e = anchor_e + origin_e + columns * dx
    grid_n = anchor_n + origin_n - rows * dy
    region_bounds = {
        "east_min": float(origin_e + (int(np.where(no_data)[1].min()) - 0.5) * dx),
        "east_max": float(origin_e + (int(np.where(no_data)[1].max()) + 0.5) * dx),
        "north_max": float(origin_n - (int(np.where(no_data)[0].min()) - 0.5) * dy),
        "north_min": float(origin_n - (int(np.where(no_data)[0].max()) + 0.5) * dy),
    }
    region = box(
        region_bounds["east_min"], region_bounds["north_min"],
        region_bounds["east_max"], region_bounds["north_max"],
    )

    osm_info, osm_paths = _verify_osm_export(osm_export_dir)
    osm_transformer, _ = build_transform("OGC:CRS84", grid_dir=str(grid_dir))
    water_union, water_features, invalid_water = _load_water_polygons(
        osm_paths, osm_transformer, region, anchor_e, anchor_n
    )
    if invalid_water:
        raise ValueError(f"invalid OSM water geometries intersect the NoData region: {invalid_water}")
    if water_union is None:
        water_mask = np.zeros((height, width), dtype=bool)
        water_intersection_area = 0.0
    else:
        affine = Affine(dx, 0.0, origin_e - dx / 2.0, 0.0, -dy, origin_n + dy / 2.0)
        water_mask = rasterize(
            [(water_union, 1)],
            out_shape=(height, width),
            transform=affine,
            fill=0,
            all_touched=False,
            dtype="uint8",
        ).astype(bool)
        water_intersection_area = float(water_union.intersection(region).area)
    water_nodata = no_data & water_mask
    land_nodata = no_data & ~water_mask

    tile_paths = sorted(opr_tile_dir.glob("*.tif"))
    if not tile_paths:
        raise ValueError("no OPR tiles found")
    source_elevation_m = np.full((height, width), np.nan, dtype=np.float64)
    assigned = np.zeros(width * height, dtype=bool)
    tile_reports = []
    residual_land: list[np.ndarray] = []
    residual_water: list[np.ndarray] = []
    land_residual_outliers: list[dict[str, Any]] = []
    expected_vertical = pyproj.CRS.from_user_input(header["coordinate_reference"]["vertical"])

    for tile_path in tile_paths:
        with rasterio.open(tile_path) as dataset:
            compound = pyproj.CRS.from_wkt(dataset.crs.to_wkt())
            if not compound.is_compound or len(compound.sub_crs_list) != 2:
                raise ValueError(f"unexpected compound CRS in {tile_path.name}")
            horizontal, vertical = compound.sub_crs_list
            if vertical.to_epsg() != 6360 or vertical.datum.name != expected_vertical.datum.name:
                raise ValueError(f"vertical CRS mismatch in {tile_path.name}")
            if "GEOID12B" not in compound.name.upper():
                raise ValueError(f"GEOID12B provenance missing in {tile_path.name}")
            unit_factor = float(vertical.axis_info[0].unit_conversion_factor)
            if not math.isclose(unit_factor, 0.30480060960121924, rel_tol=0.0, abs_tol=1e-12):
                raise ValueError(f"unexpected vertical unit factor in {tile_path.name}")
            transformer, _ = build_transform(horizontal.to_string(), grid_dir=str(grid_dir))
            source_x, source_y = transformer.transform(
                grid_e.ravel(), grid_n.ravel(), direction=TransformDirection.INVERSE
            )
            inverse = ~dataset.transform
            source_cols = np.floor(inverse.a * source_x + inverse.b * source_y + inverse.c).astype(np.int32)
            source_rows = np.floor(inverse.d * source_x + inverse.e * source_y + inverse.f).astype(np.int32)
            inside = (
                (source_rows >= 0) & (source_rows < dataset.height)
                & (source_cols >= 0) & (source_cols < dataset.width)
                & ~assigned
            )
            assigned[inside] = True
            indices = np.flatnonzero(inside)
            band = dataset.read(1, masked=False)
            mask = dataset.read_masks(1) > 0
            sampled = band[source_rows[inside], source_cols[inside]]
            valid = mask[source_rows[inside], source_cols[inside]] & np.isfinite(sampled)
            if dataset.nodata is not None:
                valid &= sampled != dataset.nodata
            source_elevation_m.ravel()[indices[valid]] = sampled[valid].astype(np.float64) * unit_factor

            inside_preview = np.isfinite(preview.ravel()[indices])
            valid_overlap = valid & inside_preview
            if np.any(valid_overlap):
                preview_indices = indices[valid_overlap]
                residual = (
                    sampled[valid_overlap].astype(np.float64) * unit_factor
                    - (preview.ravel()[preview_indices].astype(np.float64) + float(header["anchor_elevation_metres"]))
                )
                water_flags = water_mask.ravel()[preview_indices]
                if np.any(~water_flags):
                    land_residuals_here = residual[~water_flags]
                    land_indices_here = preview_indices[~water_flags]
                    residual_land.append(land_residuals_here)
                    if land_residuals_here.size:
                        top_indices = np.argsort(np.abs(land_residuals_here))[-20:]
                        for local_index in top_indices:
                            flat_index = int(land_indices_here[local_index])
                            grid_row, grid_col = np.unravel_index(flat_index, (height, width))
                            preview_absolute = float(
                                preview.ravel()[flat_index] + float(header["anchor_elevation_metres"])
                            )
                            source_absolute = float(
                                sampled[valid_overlap][~water_flags][local_index] * unit_factor
                            )
                            land_residual_outliers.append({
                                "tile": tile_path.name,
                                "grid_row": int(grid_row),
                                "grid_col": int(grid_col),
                                "local_east_m": float(origin_e + grid_col * dx),
                                "local_north_m": float(origin_n - grid_row * dy),
                                "preview_elevation_m": preview_absolute,
                                "opr_elevation_m": source_absolute,
                                "residual_source_minus_preview_m": float(land_residuals_here[local_index]),
                            })
                if np.any(water_flags):
                    residual_water.append(residual[water_flags])
            nodata_here = no_data.ravel()[indices]
            tile_reports.append({
                "filename": tile_path.name,
                "horizontal_crs": horizontal.to_string(),
                "horizontal_crs_epsg": horizontal.to_epsg(),
                "vertical_crs_epsg": vertical.to_epsg(),
                "vertical_datum": vertical.datum.name,
                "vertical_unit": vertical.axis_info[0].unit_name,
                "vertical_unit_to_metres": unit_factor,
                "grid_nodes_in_tile": int(indices.size),
                "valid_source_grid_nodes": int(np.count_nonzero(valid)),
                "preview_nodata_grid_nodes": int(np.count_nonzero(nodata_here)),
                "valid_source_preview_nodata_nodes": int(np.count_nonzero(nodata_here & valid)),
            })

    source_valid = np.isfinite(source_elevation_m)
    if not np.any(no_data & source_valid):
        raise ValueError("no preview NoData grid nodes received valid OPR elevations")
    valid_nodata = no_data & source_valid
    land_fill = land_nodata & source_valid
    candidate = preview.copy()
    candidate[land_fill] = (
        source_elevation_m[land_fill] - float(header["anchor_elevation_metres"])
    ).astype(np.float32)

    candidate_output.parent.mkdir(parents=True, exist_ok=True)
    candidate_bytes = gzip.compress(candidate.astype("<f4", copy=False).tobytes(), mtime=0)
    candidate_output.write_bytes(candidate_bytes)
    water_mask_output.parent.mkdir(parents=True, exist_ok=True)
    water_bytes = gzip.compress(water_mask.astype("uint8", copy=False).tobytes(), mtime=0)
    water_mask_output.write_bytes(water_bytes)

    corridor_report = _audit_road_grades(
        osm_paths["corridors"], region
    )
    extract_timestamp = osm_info["geometry_manifest"].get("extract", {}).get("input_fileinfo", "").split("timestamp=")[-1].splitlines()[0]
    osm_mask_snapshot = {
        "schema_version": "1.0.0",
        "license": "ODbL-1.0",
        "attribution": "© OpenStreetMap contributors",
        "source": {
            "provider": "OpenStreetMap",
            "extract": "Geofabrik Missouri PBF",
            "extract_timestamp": extract_timestamp,
            "geometry_manifest_sha256": osm_info["geometry_manifest_sha256"],
            "corridor_manifest_sha256": osm_info["corridor_manifest_sha256"],
            "github_artifact_run_id": osm_artifact_run_id,
        },
        "coordinate_reference": {
            "crs": "EPSG:6344-local-preview-frame",
            "units": "metres",
            "anchor_easting": anchor_e,
            "anchor_northing": anchor_n,
        },
        "no_data_region_local_m": region_bounds,
        "water_features": water_features,
        "road_corridors": corridor_report["corridors"],
    }
    osm_mask_output.parent.mkdir(parents=True, exist_ok=True)
    osm_mask_payload = json.dumps(
        osm_mask_snapshot, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False
    ) + "\\n"
    osm_mask_output.write_text(osm_mask_payload, encoding="utf-8")
    osm_mask_sha256 = hashlib.sha256(osm_mask_output.read_bytes()).hexdigest()
    audit_report = audit_preview(DEFAULT_HEADER, DEFAULT_BINARY, DEFAULT_ROADS)
    land_residuals = np.concatenate(residual_land) if residual_land else np.array([], dtype=np.float64)
    water_residuals = np.concatenate(residual_water) if residual_water else np.array([], dtype=np.float64)
    water_area_fraction = water_intersection_area / region.area if region.area else 0.0
    return {
        "schema_version": "1.0.0",
        "status": "completed",
        "research_candidate_only": True,
        "preview_terrain_sha256": header["data_sha256"],
        "osm_artifact_run_id": osm_artifact_run_id,
        "osm_geometry_manifest_sha256": osm_info["geometry_manifest_sha256"],
        "osm_corridor_manifest_sha256": osm_info["corridor_manifest_sha256"],
        "osm_extract_timestamp": extract_timestamp,
        "osm_mask_snapshot": {
            "file": str(osm_mask_output),
            "sha256": osm_mask_sha256,
            "water_feature_count": len(water_features),
            "road_corridor_count": len(corridor_report["corridors"]),
            "license": "ODbL-1.0",
        },
        "no_data_region_local_m": region_bounds,
        "no_data_grid_nodes": int(np.count_nonzero(no_data)),
        "osm_water_mask": {
            "feature_count_intersecting_region": len(water_features),
            "invalid_water_geometry_count": invalid_water,
            "features": water_features,
            "intersection_area_m2": water_intersection_area,
            "intersection_area_fraction": water_area_fraction,
            "no_data_grid_nodes_classified_as_water": int(np.count_nonzero(water_nodata)),
            "no_data_grid_nodes_classified_as_land_or_unmapped_water": int(np.count_nonzero(land_nodata)),
            "classification_note": "OSM water polygons are a first-pass mask, not authoritative hydrography; unmapped water may remain.",
        },
        "usgs_opr_source_coverage": {
            "valid_source_coverage_fraction_of_all_preview_nodata": float(np.count_nonzero(valid_nodata) / np.count_nonzero(no_data)),
            "preview_nodata_nodes_with_valid_source": int(np.count_nonzero(valid_nodata)),
            "preview_nodata_nodes_without_valid_source": int(np.count_nonzero(no_data & ~source_valid)),
            "land_or_unmapped_water_nodes_filled_in_candidate": int(np.count_nonzero(land_fill)),
            "water_nodes_left_unfilled": int(np.count_nonzero(water_nodata)),
            "source_elevation_min_m": float(np.nanmin(source_elevation_m[no_data & source_valid])),
            "source_elevation_max_m": float(np.nanmax(source_elevation_m[no_data & source_valid])),
            "source_elevation_mean_m": float(np.nanmean(source_elevation_m[no_data & source_valid])),
            "tiles": tile_reports,
        },
        "vertical_overlap_comparison_source_minus_preview": {
            "land_or_unmapped_water": _residual_summary(land_residuals),
            "osm_mapped_water": _residual_summary(water_residuals),
            "largest_land_residual_outliers": sorted(
                land_residual_outliers,
                key=lambda item: abs(item["residual_source_minus_preview_m"]),
                reverse=True,
            )[:20],
        },
        "osm_road_grade_intersections": corridor_report,
        "preview_road_centerline_audit": {
            "affected_feature_count": audit_report["road_centerline_intersection"]["features_with_centerline_samples_on_nodata"],
            "centerline_samples_on_nodata": audit_report["road_centerline_intersection"]["sampled_centerline_points_on_nodata"],
            "note": audit_report["road_centerline_intersection"]["limitation"],
        },
        "candidate_grid": {
            "file": str(candidate_output),
            "grid_shape": [height, width],
            "dtype": "float32 little-endian",
            "compressed_bytes": len(candidate_bytes),
            "sha256": hashlib.sha256(candidate_bytes).hexdigest(),
            "filled_land_grid_nodes": int(np.count_nonzero(land_fill)),
            "remaining_nodata_grid_nodes": int(np.count_nonzero(~np.isfinite(candidate))),
            "relative_vertical_base": "relative_to_provisional_preview_anchor",
        },
        "water_mask_grid": {
            "file": str(water_mask_output),
            "grid_shape": [height, width],
            "dtype": "uint8",
            "compressed_bytes": len(water_bytes),
            "sha256": hashlib.sha256(water_bytes).hexdigest(),
            "grid_nodes_marked_water": int(np.count_nonzero(water_mask)),
        },
        "safety": [
            "This is a research-only candidate, not a production terrain asset.",
            "Only OSM-mapped water is excluded; the water mask may be incomplete and requires authoritative hydrography review.",
            "Bridge and tunnel corridors are reported separately and must never be draped onto ground terrain.",
            "No vertical bias correction is applied; the measured land/water overlap residuals must be reviewed before accepting the candidate.",
            "No runtime renderer, production terrain asset, road asset, or deployment is modified.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm-export-dir", type=Path, required=True)
    parser.add_argument("--opr-tile-dir", type=Path, default=Path("artifacts/terrain-opr-tiles"))
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--osm-artifact-run-id", type=int, required=True)
    parser.add_argument("--candidate-output", type=Path, default=Path("artifacts/candidate-terrain-preview.bin.gz"))
    parser.add_argument("--water-mask-output", type=Path, default=Path("artifacts/terrain-water-mask.bin.gz"))
    parser.add_argument("--osm-mask-output", type=Path, default=Path("artifacts/terrain-nodata-osm-mask.json"))
    parser.add_argument("--report", type=Path, default=Path("artifacts/terrain-water-grade-audit.json"))
    args = parser.parse_args()
    report = audit_and_build_candidate(
        args.osm_export_dir,
        args.opr_tile_dir,
        args.grid_dir,
        args.candidate_output,
        args.water_mask_output,
        args.osm_mask_output,
        args.osm_artifact_run_id,
    )
    payload = json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
