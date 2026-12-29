#!/usr/bin/env python3
"""Find low-overlap legacy NGA residential footprints missing from modern layers.

Only city GEOID 29510, NGA Unverified, Residential features are considered.
A centroid prefilter limits work; exact polygon overlap and nearest-distance
checks then remove duplicates, probable overlaps, and structures adjacent to
modern or ORNL Manual candidates. Output remains a low-confidence research layer.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

SOURCE_CRS = "EPSG:4326"
COMPARISON_CRS = "EPSG:26915"
CITY_GEOID = "29510"
MAX_CENTROID_DISTANCE_M = 10.0
MAX_RETAINED_NEAREST_DISTANCE_M = 10.0
MIN_RETAINED_NEAREST_DISTANCE_M = 5.0


class LegacyResidentialCandidateError(ValueError):
    """Raised when source data cannot produce a trustworthy candidate layer."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_geojsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                item = json.loads(line)
                if not isinstance(item, dict) or item.get("type") != "Feature":
                    raise LegacyResidentialCandidateError(f"{path}:{line_number} is not a GeoJSON feature")
                rows.append(item)
    except (OSError, EOFError, json.JSONDecodeError) as error:
        raise LegacyResidentialCandidateError(f"cannot read {path}: {error}") from error
    return rows


def polygon_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], np.ndarray, int]:
    valid_rows: list[dict[str, Any]] = []
    geometries = []
    invalid = 0
    for row in rows:
        geometry_data = row.get("geometry")
        if not isinstance(geometry_data, dict):
            continue
        try:
            geometry = shape(geometry_data)
            if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
                invalid += 1
                continue
            valid_rows.append(row)
            geometries.append(geometry)
        except Exception:
            invalid += 1
    return valid_rows, np.asarray(geometries, dtype=object), invalid


def project_geometries(geometries: np.ndarray, transformer: Transformer) -> np.ndarray:
    if len(geometries) == 0:
        return np.asarray([], dtype=object)
    projected = shapely.transform(geometries, transformer.transform, interleaved=False)
    return np.asarray(projected, dtype=object)


def refine_candidates(
    fema_rows: list[dict[str, Any]],
    microsoft_rows: list[dict[str, Any]],
    osm_rows: list[dict[str, Any]],
    ornl_candidate_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    transformer = Transformer.from_crs(SOURCE_CRS, COMPARISON_CRS, always_xy=True, allow_ballpark=False)
    ms_rows, ms_geometries, ms_invalid = polygon_rows(microsoft_rows)
    osm_building_rows = [
        row for row in osm_rows
        if "building" in ((row.get("properties") or {}).get("tags") or {})
    ]
    osm_rows, osm_geometries, osm_invalid = polygon_rows(osm_building_rows)
    ornl_rows, ornl_geometries, ornl_invalid = polygon_rows(ornl_candidate_rows)

    ms_projected = project_geometries(ms_geometries, transformer)
    osm_projected = project_geometries(osm_geometries, transformer)
    ornl_projected = project_geometries(ornl_geometries, transformer)
    existing = np.concatenate([ms_projected, osm_projected, ornl_projected])
    if len(existing) == 0:
        raise LegacyResidentialCandidateError("no valid modern/ORNL comparison polygons were found")

    existing_centroids = shapely.centroid(existing)
    centroid_tree = STRtree(existing_centroids)
    polygon_tree = STRtree(existing)

    eligible = []
    missing_centroid = 0
    for row in fema_rows:
        properties = row.get("properties") or {}
        if (not str(properties.get("CENSUSCODE", "")).startswith(CITY_GEOID)
                or properties.get("SOURCE") != "NGA"
                or properties.get("VAL_METHOD") != "Unverified"
                or properties.get("OCC_CLS") != "Residential"):
            continue
        longitude, latitude = properties.get("LONGITUDE"), properties.get("LATITUDE")
        if longitude is None or latitude is None:
            missing_centroid += 1
            continue
        try:
            east, north = transformer.transform(float(longitude), float(latitude), errcheck=True)
        except Exception:
            missing_centroid += 1
            continue
        point = Point(east, north)
        if len(centroid_tree.query(point, predicate="dwithin", distance=MAX_CENTROID_DISTANCE_M)) == 0:
            eligible.append(row)

    counts = Counter()
    retained = []
    invalid_candidate_count = 0
    nearest_distances = []
    image_dates = Counter()
    for row in eligible:
        properties = row.get("properties") or {}
        try:
            geometry = shape(row["geometry"])
            if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
                invalid_candidate_count += 1
                continue
            projected = shapely.transform(geometry, transformer.transform, interleaved=False)
            if projected.is_empty or not projected.is_valid:
                invalid_candidate_count += 1
                continue
            nearby_indices = polygon_tree.query(projected, predicate="dwithin", distance=MAX_CENTROID_DISTANCE_M)
            if len(nearby_indices):
                nearby = existing[nearby_indices]
                distances = shapely.distance(nearby, projected)
                nearest = float(np.min(distances))
                intersections = shapely.area(shapely.intersection(nearby, projected))
                unions = shapely.area(shapely.union(nearby, projected))
                iou = np.divide(intersections, unions, out=np.zeros_like(intersections, dtype=float), where=unions > 0)
                coverage = np.divide(intersections, projected.area, out=np.zeros_like(intersections, dtype=float), where=projected.area > 0)
                if np.any((iou >= 0.5) | (coverage >= 0.8)):
                    review_class = "strong_duplicate"
                elif np.any((iou >= 0.2) | (coverage >= 0.5)):
                    review_class = "possible_overlap_review"
                elif nearest <= 5.0:
                    review_class = "near_adjacent_under_1m" if nearest <= 1.0 else "near_adjacent_1_to_5m"
                else:
                    review_class = "gap_candidate_5_to_10m"
            else:
                nearest_index = int(polygon_tree.nearest(projected))
                nearest = float(projected.distance(existing[nearest_index]))
                review_class = "gap_candidate_over_10m" if nearest > MAX_RETAINED_NEAREST_DISTANCE_M else "gap_candidate_5_to_10m"

            counts[review_class] += 1
            if review_class not in {"gap_candidate_5_to_10m", "gap_candidate_over_10m"}:
                continue
            if nearest <= MIN_RETAINED_NEAREST_DISTANCE_M:
                continue
            feature = dict(row)
            feature["id"] = "fema-usa-structures:" + str(properties.get("UUID") or row.get("id"))
            output_properties = dict(properties)
            output_properties.update({
                "gap_review_class": review_class,
                "nearest_existing_footprint_distance_m": round(nearest, 2),
                "source_tier": "legacy_nga_unverified_2012",
                "source_license": "U.S. Government Works (Data.gov catalog)",
                "geometry_review_status": "research_candidate_only_low_confidence",
            })
            feature["properties"] = output_properties
            retained.append(feature)
            nearest_distances.append(nearest)
            image_dates[str(properties.get("IMAGE_DATE") or "unknown")] += 1
        except Exception:
            invalid_candidate_count += 1

    retained.sort(key=lambda feature: feature["id"])
    summary = {
        "eligible_city_nga_unverified_residential_count": sum(
            1 for row in fema_rows
            if str((row.get("properties") or {}).get("CENSUSCODE", "")).startswith(CITY_GEOID)
            and (row.get("properties") or {}).get("SOURCE") == "NGA"
            and (row.get("properties") or {}).get("VAL_METHOD") == "Unverified"
            and (row.get("properties") or {}).get("OCC_CLS") == "Residential"
        ),
        "centroid_prefilter_candidate_count": len(eligible),
        "retained_candidate_count": len(retained),
        "classification_counts": dict(sorted(counts.items())),
        "invalid_candidate_count": invalid_candidate_count,
        "missing_centroid_count": missing_centroid,
        "comparison_feature_counts": {
            "microsoft": len(ms_projected),
            "osm_explicit_building_polygons": len(osm_projected),
            "ornl_manual_gap_candidates": len(ornl_projected),
        },
        "comparison_invalid_geometry_counts": {
            "microsoft": ms_invalid,
            "osm": osm_invalid,
            "ornl": ornl_invalid,
        },
        "nearest_distance_m": {
            "minimum": round(min(nearest_distances), 2) if nearest_distances else None,
            "median": round(float(np.median(nearest_distances)), 2) if nearest_distances else None,
            "maximum": round(max(nearest_distances), 2) if nearest_distances else None,
        },
        "image_date_counts": dict(sorted(image_dates.items())),
    }
    return retained, summary


def run(
    fema_path: Path,
    microsoft_path: Path,
    osm_path: Path,
    ornl_candidates_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    fema_rows = read_geojsonl(fema_path)
    microsoft_rows = read_geojsonl(microsoft_path)
    osm_rows = read_geojsonl(osm_path)
    ornl_rows = read_geojsonl(ornl_candidates_path)
    retained, summary = refine_candidates(fema_rows, microsoft_rows, osm_rows, ornl_rows)

    output_dir.mkdir(parents=True, exist_ok=True)
    asset = output_dir / "nga-unverified-residential-gap-candidates.geojsonl.gz"
    with gzip.open(asset, "wt", encoding="utf-8", compresslevel=9) as stream:
        for feature in retained:
            stream.write(json.dumps(feature, sort_keys=True, separators=(",", ":")) + "\n")
    manifest = {
        "package_type": "STLLegacyNGAResidentialGapCandidateLayer",
        "schema_version": "1.0.0",
        "status": "research_only_low_confidence_not_runtime_approved",
        "source": {
            "provider": "National Geospatial-Intelligence Agency via FEMA USA Structures",
            "release": "2025-09-13",
            "source_imagery_vintage": "2012-11-09",
            "validation_method": "Unverified",
            "occupancy_class": "Residential",
            "license": "ODbL-1.0 (conservative share-alike for the conflated candidate database)",
            "attribution": "National Geospatial-Intelligence Agency; FEMA Geospatial Response Office",
        },
        "comparison_crs": COMPARISON_CRS,
        "comparison_sources": {
            "microsoft": {"license": "CDLA-Permissive-2.0", "release": "2026-11-12"},
            "osm": {"license": "ODbL-1.0", "filter": "explicit building tag on polygonal features"},
            "ornl": {"license": "U.S. Government Works (Data.gov catalog)", "filter": "Residential + Manual"},
        },
        "inputs": {
            "fema_sha256": sha256(fema_path),
            "microsoft_sha256": sha256(microsoft_path),
            "osm_sha256": sha256(osm_path),
            "ornl_candidates_sha256": sha256(ornl_candidates_path),
        },
        "candidate_asset": {
            "path": asset.name,
            "sha256": sha256(asset),
            "feature_count": len(retained),
            "license": "ODbL-1.0 (conservative share-alike; source attribution retained)",
        },
        "selection": {
            "source_filter": "CENSUSCODE prefix 29510 + NGA + Unverified + Residential",
            "retained_rule": "no nearby modern/ORNL centroid within 10m; exact polygon overlap below review thresholds; nearest existing polygon > 5m",
            "duplicate_rule": "IoU >= 0.5 or candidate polygon coverage >= 0.8",
            "possible_overlap_rule": "IoU >= 0.2 or candidate polygon coverage >= 0.5",
            "automatic_acceptance": False,
        },
        "limitations": [
            "Source imagery is from 2012 and validation method is Unverified.",
            "Footprints are candidate evidence only; demolition, rebuilding, additions, and roof changes since 2012 are possible.",
            "Distance is not proof of a missing building; adjacent homes and detached structures require visual review.",
            "All candidates remain low-confidence research geometry, not authoritative footprint data.",
        ],
        "summary": summary,
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fema", type=Path, required=True)
    parser.add_argument("--microsoft", type=Path, required=True)
    parser.add_argument("--osm", type=Path, required=True)
    parser.add_argument("--ornl-candidates", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    manifest = run(args.fema, args.microsoft, args.osm, args.ornl_candidates, args.output_dir)
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
