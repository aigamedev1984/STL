#!/usr/bin/env python3
"""Conflate FEMA/ORNL USA Structures with current STL building sources.

Only ORNL-manually-validated residential polygons are eligible as gap candidates.
A candidate is retained only when no Microsoft or explicit OSM building centroid
is within the configured projected-metre distance. This conservative rule avoids
blindly adding overlapping duplicates; it is a candidate QA layer, not a runtime
source and not a claim that every retained polygon is correct.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from pyproj import Transformer
from shapely.strtree import STRtree

TARGET_CRS = 26915
SOURCE_RELEASE = "2025-09-13"
SOURCE_LICENSE = "U.S. Government Works (Data.gov catalog)"
SOURCE_PROVIDER = "FEMA / Oak Ridge National Laboratory USA Structures"


class ConflationError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_geojsonl_gzip(path: Path) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                feature = json.loads(line)
                if feature.get("type") != "Feature" or not isinstance(feature.get("geometry"), dict):
                    raise ConflationError(f"{path}:{line_number}: expected a GeoJSON Feature with geometry")
                features.append(feature)
    except OSError as error:
        raise ConflationError(f"Could not read gzip GeoJSONL {path}: {error}") from error
    return features


def project_geometries(
    features: list[dict[str, Any]],
    transformer: Transformer,
    *,
    skip_invalid: bool = False,
) -> tuple[np.ndarray, list[dict[str, Any]], list[str]]:
    geometries = []
    valid_features = []
    invalid_ids = []
    for index, feature in enumerate(features):
        geometry = shapely.from_geojson(json.dumps(feature["geometry"], separators=(",", ":")))
        if shapely.is_empty(geometry) or not shapely.is_valid(geometry):
            if skip_invalid:
                invalid_ids.append(str(feature.get("id", index)))
                continue
            raise ConflationError(f"Feature {feature.get('id', index)} has empty or invalid geometry")
        geometries.append(geometry)
        valid_features.append(feature)
    if not geometries:
        return np.asarray([], dtype=object), valid_features, invalid_ids
    projected = shapely.transform(
        np.asarray(geometries, dtype=object),
        lambda coordinates: np.column_stack(
            transformer.transform(coordinates[:, 0], coordinates[:, 1])
        ),
    )
    return projected, valid_features, invalid_ids


def is_polygonal(geometry: Any) -> bool:
    return shapely.get_type_id(geometry) in (3, 6)


def source_building_features(path: Path, source: str) -> list[dict[str, Any]]:
    features = read_geojsonl_gzip(path)
    if source == "osm":
        features = [
            feature for feature in features
            if feature.get("properties", {}).get("tags", {}).get("building")
            and shapely.get_type_id(shapely.from_geojson(json.dumps(feature["geometry"]))) in (3, 6)
        ]
    elif source == "microsoft":
        features = [
            feature for feature in features
            if shapely.get_type_id(shapely.from_geojson(json.dumps(feature["geometry"]))) in (3, 6)
        ]
    return features


def centroid_match_counts(
    target_geometries: np.ndarray,
    source_geometries: np.ndarray,
    distance_m: float,
) -> np.ndarray:
    if len(target_geometries) == 0:
        return np.zeros(0, dtype=np.int64)
    if len(source_geometries) == 0:
        return np.zeros(len(target_geometries), dtype=np.int64)
    tree = STRtree(shapely.centroid(source_geometries))
    pairs = tree.query(
        shapely.centroid(target_geometries),
        predicate="dwithin",
        distance=distance_m,
    )
    return np.bincount(pairs[0], minlength=len(target_geometries))


def build_candidates(
    fema_features: list[dict[str, Any]],
    microsoft_features: list[dict[str, Any]],
    osm_features: list[dict[str, Any]],
    centroid_match_distance_m: float = 3.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not 0.25 <= centroid_match_distance_m <= 15:
        raise ValueError("centroid match distance must be between 0.25 and 15 metres")

    eligible_indices = [
        index for index, feature in enumerate(fema_features)
        if feature.get("properties", {}).get("SOURCE") == "ORNL"
        and feature.get("properties", {}).get("OCC_CLS") == "Residential"
        and feature.get("properties", {}).get("VAL_METHOD") == "Manual"
    ]
    eligible = [fema_features[index] for index in eligible_indices]
    transformer = Transformer.from_crs(4326, TARGET_CRS, always_xy=True, allow_ballpark=False)
    fema_geometry, valid_eligible, invalid_geometry_ids = project_geometries(
        eligible, transformer, skip_invalid=True
    )
    microsoft_geometry, _, _ = project_geometries(microsoft_features, transformer)
    osm_geometry, _, _ = project_geometries(osm_features, transformer)

    microsoft_nearby = centroid_match_counts(fema_geometry, microsoft_geometry, centroid_match_distance_m)
    osm_nearby = centroid_match_counts(fema_geometry, osm_geometry, centroid_match_distance_m)

    candidates: list[dict[str, Any]] = []
    excluded_microsoft = excluded_osm = excluded_both = 0
    for index, feature in enumerate(valid_eligible):
        has_microsoft = int(microsoft_nearby[index]) > 0
        has_osm = int(osm_nearby[index]) > 0
        if has_microsoft or has_osm:
            excluded_microsoft += int(has_microsoft)
            excluded_osm += int(has_osm)
            excluded_both += int(has_microsoft and has_osm)
            continue

        properties = dict(feature.get("properties") or {})
        uuid = properties.get("UUID") or feature.get("id")
        if not uuid:
            raise ConflationError("Eligible FEMA/ORNL feature is missing its stable UUID")
        candidates.append({
            "type": "Feature",
            "id": "fema-usa-structures:" + str(uuid),
            "geometry": feature["geometry"],
            "properties": {
                **properties,
                "source_provider": SOURCE_PROVIDER,
                "source_release": SOURCE_RELEASE,
                "source_license": SOURCE_LICENSE,
                "source_feature_id": str(uuid),
                "source_validation_method": "Manual",
                "source_occupancy_class": "Residential",
                "candidate_policy": "ORNL_manual_residential_no_Microsoft_or_OSM_building_centroid_within_threshold",
                "candidate_match_distance_m": centroid_match_distance_m,
            },
        })

    summary = {
        "fema_feature_count": len(fema_features),
        "microsoft_building_feature_count": len(microsoft_features),
        "osm_explicit_building_feature_count": len(osm_features),
        "eligible_ornl_manual_residential_count": len(eligible),
        "valid_eligible_geometry_count": len(valid_eligible),
        "invalid_eligible_geometry_count": len(invalid_geometry_ids),
        "invalid_eligible_geometry_ids": invalid_geometry_ids,
        "candidate_feature_count": len(candidates),
        "excluded_with_nearby_microsoft_centroid_count": excluded_microsoft,
        "excluded_with_nearby_osm_centroid_count": excluded_osm,
        "excluded_with_both_source_centroids_count": excluded_both,
        "candidate_image_date_counts": dict(sorted(Counter(
            str(feature["properties"].get("IMAGE_DATE") or "Unknown") for feature in candidates
        ).items())),
        "candidate_area_sqft": {
            "min": min((float(feature["properties"].get("SQFEET") or 0) for feature in candidates), default=0),
            "median": float(np.median([
                float(feature["properties"].get("SQFEET") or 0) for feature in candidates
            ])) if candidates else 0,
            "max": max((float(feature["properties"].get("SQFEET") or 0) for feature in candidates), default=0),
        },
        "selection_rule": "ORNL + Residential + Manual + no Microsoft/OSM building centroid within configured distance",
    }
    return candidates, summary


def write_candidate_package(
    fema_path: Path,
    microsoft_path: Path,
    osm_path: Path,
    output_dir: Path,
    centroid_match_distance_m: float = 3.0,
) -> dict[str, Any]:
    fema = read_geojsonl_gzip(fema_path)
    microsoft = source_building_features(microsoft_path, "microsoft")
    osm = source_building_features(osm_path, "osm")
    candidates, summary = build_candidates(fema, microsoft, osm, centroid_match_distance_m)

    output_dir.mkdir(parents=True, exist_ok=True)
    asset_path = output_dir / "ornl-manual-residential-candidates.geojsonl.gz"
    with gzip.open(asset_path, "wt", encoding="utf-8", newline="\n") as stream:
        for feature in candidates:
            stream.write(json.dumps(feature, sort_keys=True, separators=(",", ":")) + "\n")

    manifest = {
        "schema_version": "1.0.0",
        "package_type": "STLFemaResidentialGapCandidates",
        "status": "research-candidates-not-approved-runtime-source",
        "coordinate_reference_system": "EPSG:4326",
        "source": {
            "provider": SOURCE_PROVIDER,
            "release": SOURCE_RELEASE,
            "license": SOURCE_LICENSE,
            "attribution": "Oak Ridge National Laboratory; FEMA Geospatial Response Office",
        },
        "inputs": {
            "fema_geojsonl_sha256": sha256(fema_path),
            "microsoft_geojsonl_sha256": sha256(microsoft_path),
            "osm_geojsonl_sha256": sha256(osm_path),
        },
        "candidate_asset": {
            "path": asset_path.name,
            "sha256": sha256(asset_path),
            "feature_count": len(candidates),
        },
        "conflation": {
            "centroid_match_distance_m": centroid_match_distance_m,
            "microsoft_and_osm_geometry_are_not_modified": True,
            "automatic_candidate_acceptance": False,
        },
        "summary": summary,
        "limitations": [
            "A 3m centroid exclusion is a conservative first-pass conflation rule, not a proof of unique physical building identity.",
            "Candidates require city-boundary, current-imagery, geometry, and topology validation before production use.",
            "The source documentation describes an approximate 450 sq ft inclusion threshold; some returned polygons have smaller recorded areas, and small structures/accessories may be underrepresented.",
            "No building height is inferred from this footprint-only candidate package.",
        ],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fema", type=Path, required=True)
    parser.add_argument("--microsoft", type=Path, required=True)
    parser.add_argument("--osm", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--centroid-match-distance-m", type=float, default=3.0)
    args = parser.parse_args()
    manifest = write_candidate_package(
        args.fema, args.microsoft, args.osm, args.output_dir, args.centroid_match_distance_m
    )
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
