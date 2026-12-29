#!/usr/bin/env python3
"""Create a research-only citywide residential gap candidate layer.

ORNL manually validated residential footprints are compared to Microsoft and
explicit OSM building polygons using exact projected geometry. The output is
a review queue, never automatically accepted runtime geometry.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from pyproj import Transformer
from shapely import STRtree

from scripts.research.conflate_fema_usa_structures import (
    project_geometries,
    read_geojsonl_gzip,
    sha256,
    source_building_features,
)

CITY_GEOID_PREFIX = "29510"
TARGET_CRS = "EPSG:26915"
SEARCH_DISTANCE_M = 10.0


def classify_candidate_geometry(
    candidate,
    source_geometries,
    source_tree,
    source_ids: list[str],
    source_kinds: list[str],
    search_distance_m: float = SEARCH_DISTANCE_M,
) -> dict[str, Any]:
    if candidate.is_empty or not candidate.is_valid or candidate.area <= 0:
        raise ValueError("Candidate must be a valid, non-empty polygon.")
    if search_distance_m <= 0:
        raise ValueError("Search distance must be positive.")

    nearby = source_tree.query(candidate.buffer(search_distance_m))
    nearest_distance = math.inf
    nearest_index = None
    best_iou = 0.0
    best_coverage = 0.0
    best_overlap_index = None

    for raw_index in nearby:
        index = int(raw_index)
        source = source_geometries[index]
        distance = float(candidate.distance(source))
        if distance < nearest_distance:
            nearest_distance = distance
            nearest_index = index
        intersection_area = float(candidate.intersection(source).area)
        if intersection_area <= 0:
            continue
        coverage = intersection_area / float(candidate.area)
        union_area = float(candidate.union(source).area)
        iou = intersection_area / union_area if union_area > 0 else 0.0
        if iou > best_iou or coverage > best_coverage:
            best_overlap_index = index
        best_iou = max(best_iou, iou)
        best_coverage = max(best_coverage, coverage)

    if best_iou >= 0.5 or best_coverage >= 0.8:
        category = "strong_duplicate"
    elif best_iou >= 0.2 or best_coverage >= 0.5:
        category = "possible_overlap_review"
    elif nearest_distance <= 1.0:
        category = "near_adjacent_under_1m"
    elif nearest_distance <= 5.0:
        category = "near_adjacent_1_to_5m"
    elif nearest_distance <= search_distance_m:
        category = "gap_candidate_5_to_10m"
    else:
        category = "gap_candidate_over_10m"

    return {
        "gap_review_class": category,
        "nearest_existing_footprint_distance_m": (
            round(nearest_distance, 3) if math.isfinite(nearest_distance) else None
        ),
        "best_existing_footprint_iou": round(best_iou, 4),
        "best_existing_candidate_coverage": round(best_coverage, 4),
        "nearest_existing_source": source_kinds[nearest_index] if nearest_index is not None else None,
        "nearest_existing_source_id": source_ids[nearest_index] if nearest_index is not None else None,
        "best_overlap_source": source_kinds[best_overlap_index] if best_overlap_index is not None else None,
        "best_overlap_source_id": source_ids[best_overlap_index] if best_overlap_index is not None else None,
    }


def write_gzip_jsonl(path: Path, features: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=9) as output:
            for feature in features:
                line = json.dumps(feature, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                output.write((line + "\n").encode("utf-8"))


def refine_candidates(
    candidate_path: Path,
    microsoft_path: Path,
    osm_path: Path,
    output_dir: Path,
    search_distance_m: float = SEARCH_DISTANCE_M,
) -> dict[str, Any]:
    candidates = read_geojsonl_gzip(candidate_path)
    microsoft = source_building_features(microsoft_path, "microsoft")
    osm = source_building_features(osm_path, "osm")
    transformer = Transformer.from_crs(4326, TARGET_CRS, always_xy=True, allow_ballpark=False)

    ms_geometry, ms_valid, _ = project_geometries(microsoft, transformer)
    osm_geometry, osm_valid, _ = project_geometries(osm, transformer)
    source_geometries = np.concatenate((ms_geometry, osm_geometry))
    if len(source_geometries) == 0:
        raise RuntimeError("No valid Microsoft/OSM building polygons were found.")
    source_ids = [str(feature.get("id")) for feature in ms_valid + osm_valid]
    source_kinds = ["microsoft"] * len(ms_valid) + ["osm"] * len(osm_valid)
    source_tree = STRtree(source_geometries)

    city_candidates = [
        feature for feature in candidates
        if str((feature.get("properties") or {}).get("CENSUSCODE", "")).startswith(CITY_GEOID_PREFIX)
    ]
    candidate_geometry, valid_candidates, invalid_ids = project_geometries(
        city_candidates, transformer, skip_invalid=True
    )

    counts: Counter[str] = Counter()
    image_dates: Counter[str] = Counter()
    retained = []
    for feature, geometry in zip(valid_candidates, candidate_geometry):
        comparison = classify_candidate_geometry(
            geometry, source_geometries, source_tree, source_ids, source_kinds, search_distance_m
        )
        category = comparison["gap_review_class"]
        counts[category] += 1
        if category not in {"gap_candidate_5_to_10m", "gap_candidate_over_10m"}:
            continue

        properties = dict(feature.get("properties") or {})
        properties.update(comparison)
        properties.update({
            "geometry_review_status": "research_candidate_only_not_accepted",
            "geometry_source": "FEMA_ORNL_USA_Structures_2025-09-13",
            "comparison_crs": TARGET_CRS,
            "comparison_method": "exact_polygon_intersection_iou_and_candidate_coverage",
            "source_lineage": "ORNL_manual_residential_conflated_against_Microsoft_2026-11-12_and_explicit_OSM_building_polygons",
        })
        image_dates[str(properties.get("IMAGE_DATE") or "Unknown")] += 1
        retained.append({
            "type": "Feature",
            "id": feature.get("id"),
            "geometry": feature["geometry"],
            "properties": properties,
        })

    retained.sort(key=lambda feature: str(feature.get("id", "")))
    output_dir.mkdir(parents=True, exist_ok=True)
    asset_path = output_dir / "ornl-manual-residential-gap-candidates.geojsonl.gz"
    write_gzip_jsonl(asset_path, retained)
    areas = [float((feature.get("properties") or {}).get("SQMETERS") or 0.0) for feature in retained]

    manifest = {
        "schema_version": "1.0.0",
        "package_type": "STLResidentialGapCandidateLayer",
        "status": "research-only-not-approved-runtime-geometry",
        "coordinate_reference_system": "EPSG:4326",
        "comparison_crs": TARGET_CRS,
        "source": {
            "provider": "FEMA / Oak Ridge National Laboratory USA Structures",
            "release": "2025-09-13",
            "license": "U.S. Government Works (Data.gov catalog)",
            "attribution": "Oak Ridge National Laboratory; FEMA Geospatial Response Office",
            "imagery_vintages": ["2024-04-15", "2024-10-09"],
        },
        "comparison_sources": {
            "microsoft": {"release": "2026-11-12", "license": "CDLA-Permissive-2.0"},
            "osm": {"license": "ODbL-1.0", "feature_filter": "explicit building tag on polygonal features"},
        },
        "inputs": {
            "candidate_package_sha256": sha256(candidate_path),
            "microsoft_geojsonl_sha256": sha256(microsoft_path),
            "osm_geojsonl_sha256": sha256(osm_path),
        },
        "candidate_asset": {
            "path": asset_path.name,
            "feature_count": len(retained),
            "sha256": sha256(asset_path),
            "license": "ODbL-1.0 (conservative share-alike for the conflated candidate database); FEMA/ORNL source attribution retained",
        },
        "selection": {
            "municipality_geoid_prefix": CITY_GEOID_PREFIX,
            "eligible_source_filter": "ORNL + Residential + Manual",
            "search_distance_m": search_distance_m,
            "duplicate_rule": "IoU >= 0.5 or candidate polygon coverage >= 0.8",
            "possible_overlap_rule": "IoU >= 0.2 or candidate polygon coverage >= 0.5",
            "retained_rule": "low overlap and nearest existing polygon > 5m",
            "automatic_acceptance": False,
        },
        "summary": {
            "candidate_input_count": len(candidates),
            "city_candidate_count": len(city_candidates),
            "valid_city_candidate_count": len(valid_candidates),
            "invalid_city_candidate_ids": invalid_ids,
            "comparison_source_counts": {"microsoft": len(ms_valid), "osm": len(osm_valid)},
            "classification_counts": dict(sorted(counts.items())),
            "retained_gap_candidate_count": len(retained),
            "retained_image_date_counts": dict(sorted(image_dates.items())),
            "retained_area_square_meters": {
                "minimum": min(areas, default=0.0),
                "median": float(np.median(areas)) if areas else 0.0,
                "maximum": max(areas, default=0.0),
            },
        },
        "limitations": [
            "Distance is not proof of a missing building; adjacent homes, rowhouses, additions, and detached structures require review.",
            "FEMA/ORNL Manual footprints are image-derived and not cadastral or survey geometry.",
            "The ORNL source provides no usable building height in this release; height recovery is separate.",
            "All retained features are research candidates, not accepted production geometry.",
            "Do not use this layer as a runtime source until imagery, LiDAR, identity, and topology QA are complete.",
        ],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--microsoft", type=Path, required=True)
    parser.add_argument("--osm", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--search-distance-m", type=float, default=SEARCH_DISTANCE_M)
    args = parser.parse_args()
    manifest = refine_candidates(
        args.candidates, args.microsoft, args.osm, args.output_dir, args.search_distance_m
    )
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
