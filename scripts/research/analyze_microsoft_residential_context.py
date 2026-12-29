#!/usr/bin/env python3
"""Attach conservative OSM residential/building semantics to Microsoft footprints.

The output is a lightweight semantic sidecar. It never alters or merges source
geometry. OSM building tags transfer only across mutual, unambiguous spatial
matches with IoU >= 0.8. Residential landuse is recorded as neighborhood
context, never as proof of a building's occupancy.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely.strtree import STRtree

from scripts.research.compare_microsoft_overture_buildings import (
    _best_spatial_matches,
    _project_features,
)

COMPARISON_CRS = "EPSG:26915"
MIN_SEMANTIC_MATCH_IOU = 0.8

RESIDENTIAL_BUILDING_VALUES = {
    "house",
    "detached",
    "residential",
    "apartments",
    "terrace",
    "semidetached_house",
    "dormitory",
    "bungalow",
    "cabin",
    "houseboat",
    "static_caravan",
    "ger",
}
ANCILLARY_BUILDING_VALUES = {
    "garage",
    "garages",
    "shed",
    "roof",
    "farm_auxiliary",
    "barn",
    "hangar",
}
NON_RESIDENTIAL_BUILDING_VALUES = {
    "commercial",
    "industrial",
    "retail",
    "office",
    "warehouse",
    "school",
    "university",
    "college",
    "hospital",
    "church",
    "cathedral",
    "government",
    "civic",
    "public",
    "service",
    "hotel",
    "restaurant",
    "parking",
}


class ResidentialContextError(ValueError):
    """Raised when source snapshots violate the residential-context contract."""


def read_jsonl_gzip(path: Path) -> list[dict[str, Any]]:
    records = []
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ResidentialContextError(f"{path.name}:{line_number} is invalid JSON") from error
            if not isinstance(record, dict):
                raise ResidentialContextError(f"{path.name}:{line_number} is not a JSON object")
            records.append(record)
    return records


def classify_osm_building(tags: dict[str, Any]) -> str:
    """Classify only explicit OSM building/building:use values."""
    building_use = str(tags.get("building:use") or "").strip().casefold()
    building = str(tags.get("building") or "").strip().casefold()
    if building_use in RESIDENTIAL_BUILDING_VALUES:
        return "residential"
    if building_use in NON_RESIDENTIAL_BUILDING_VALUES:
        return "non_residential"
    if building_use in ANCILLARY_BUILDING_VALUES:
        return "ancillary"
    if building in RESIDENTIAL_BUILDING_VALUES:
        return "residential"
    if building in NON_RESIDENTIAL_BUILDING_VALUES:
        return "non_residential"
    if building in ANCILLARY_BUILDING_VALUES:
        return "ancillary"
    return "unclassified"


def _write_gzip_jsonl(path: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    uncompressed_digest = hashlib.sha256()
    count = 0
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as stream:
            for record in records:
                line = (
                    json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
                    + "\n"
                ).encode("utf-8")
                stream.write(line)
                uncompressed_digest.update(line)
                count += 1
    return {
        "path": path.name,
        "feature_count": count,
        "compressed_bytes": path.stat().st_size,
        "compressed_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "uncompressed_sha256": uncompressed_digest.hexdigest(),
    }


def _is_osm_building(feature: dict[str, Any]) -> bool:
    properties = feature.get("properties") or {}
    return (
        properties.get("geometry_role") == "area"
        and "buildings" in (properties.get("layers") or [])
    )


def _is_residential_landuse(feature: dict[str, Any]) -> bool:
    properties = feature.get("properties") or {}
    tags = properties.get("tags") or {}
    return (
        properties.get("geometry_role") == "area"
        and "landuse" in (properties.get("layers") or [])
        and str(tags.get("landuse") or "").casefold() == "residential"
    )


def _residential_landuse_matches(
    microsoft_features: list[dict[str, Any]],
    microsoft_geometries: list[Any],
    landuse_features: list[dict[str, Any]],
    landuse_geometries: list[Any],
) -> tuple[list[list[str]], int]:
    if not landuse_geometries:
        return [[] for _ in microsoft_features], 0
    tree = STRtree(landuse_geometries)
    matches: list[list[str]] = []
    matched_count = 0
    for geometry in microsoft_geometries:
        point = geometry.representative_point()
        candidate_indices = tree.query(point)
        source_ids = []
        for candidate in candidate_indices:
            index = int(candidate)
            if landuse_geometries[index].covers(point):
                properties = landuse_features[index].get("properties") or {}
                source_ids.append(str(properties.get("source_feature_id") or landuse_features[index].get("id")))
        source_ids = sorted(set(source_ids))
        if source_ids:
            matched_count += 1
        matches.append(source_ids)
    return matches, matched_count


def _mutual_semantic_matches(
    microsoft_features: list[dict[str, Any]],
    microsoft_geometries: list[Any],
    osm_buildings: list[dict[str, Any]],
    osm_geometries: list[Any],
) -> tuple[list[dict[str, Any] | None], dict[str, Any]]:
    if not osm_geometries:
        return [None for _ in microsoft_features], {
            "candidate_intersection_pairs": 0,
            "microsoft_best_matches_iou_at_least_threshold": 0,
            "mutual_unique_matches_iou_at_least_threshold": 0,
            "microsoft_ambiguous_best_matches": 0,
            "osm_ambiguous_best_matches": 0,
        }

    microsoft_to_osm = _best_spatial_matches(
        microsoft_features, microsoft_geometries, osm_buildings, osm_geometries
    )
    osm_to_microsoft = _best_spatial_matches(
        osm_buildings, osm_geometries, microsoft_features, microsoft_geometries
    )
    forward = microsoft_to_osm["best_matches"]
    reverse = osm_to_microsoft["best_matches"]
    accepted: list[dict[str, Any] | None] = []
    mutual_count = 0

    for microsoft_index, match in enumerate(forward):
        if match is None or match["iou"] < MIN_SEMANTIC_MATCH_IOU:
            accepted.append(None)
            continue
        if match["ambiguous_best_match"]:
            accepted.append(None)
            continue
        osm_index = match["right_index"]
        reverse_match = reverse[osm_index]
        if (
            reverse_match is None
            or reverse_match["right_index"] != microsoft_index
            or reverse_match["ambiguous_best_match"]
            or reverse_match["iou"] < MIN_SEMANTIC_MATCH_IOU
        ):
            accepted.append(None)
            continue
        osm_properties = osm_buildings[osm_index].get("properties") or {}
        tags = osm_properties.get("tags") or {}
        accepted.append({
            "osm_source_feature_id": str(
                osm_properties.get("source_feature_id") or osm_buildings[osm_index].get("id")
            ),
            "osm_source_object_type": osm_properties.get("source_object_type"),
            "osm_source_object_id": osm_properties.get("source_object_id"),
            "iou": float(match["iou"]),
            "building": tags.get("building"),
            "building_use": tags.get("building:use"),
            "semantic_class": classify_osm_building(tags),
        })
        mutual_count += 1

    return accepted, {
        "candidate_intersection_pairs": microsoft_to_osm["candidate_intersection_pairs"],
        "microsoft_best_matches_iou_at_least_threshold": microsoft_to_osm["left_features_with_iou_at_least_0_8"],
        "mutual_unique_matches_iou_at_least_threshold": mutual_count,
        "microsoft_ambiguous_best_matches": microsoft_to_osm["left_features_with_ambiguous_equal_best_matches"],
        "osm_ambiguous_best_matches": osm_to_microsoft["left_features_with_ambiguous_equal_best_matches"],
    }


def build_semantic_sidecar(
    microsoft_features: list[dict[str, Any]],
    microsoft_geometries: list[Any],
    osm_features: list[dict[str, Any]],
    osm_geometries: list[Any],
    residential_landuse_features: list[dict[str, Any]],
    residential_landuse_geometries: list[Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    osm_matches, match_summary = _mutual_semantic_matches(
        microsoft_features, microsoft_geometries, osm_features, osm_geometries
    )
    landuse_matches, landuse_count = _residential_landuse_matches(
        microsoft_features,
        microsoft_geometries,
        residential_landuse_features,
        residential_landuse_geometries,
    )

    sidecar = []
    semantic_counts = Counter()
    semantic_counts_by_relation: dict[str, Counter] = {}
    feature_counts_by_relation = Counter()
    landuse_counts_by_relation = Counter()
    matched_count = 0
    for index, feature in enumerate(microsoft_features):
        properties = feature.get("properties") or {}
        osm_match = osm_matches[index]
        semantic_class = osm_match["semantic_class"] if osm_match else "unknown"
        relation = str(properties.get("boundary_relation") or "unknown")
        semantic_counts[semantic_class] += 1
        feature_counts_by_relation[relation] += 1
        semantic_counts_by_relation.setdefault(relation, Counter())[semantic_class] += 1
        if landuse_matches[index]:
            landuse_counts_by_relation[relation] += 1
        if osm_match:
            matched_count += 1
        sidecar.append({
            "microsoft_feature_id": feature.get("id"),
            "microsoft_source_feature_id": properties.get("source_feature_id"),
            "boundary_relation": properties.get("boundary_relation"),
            "residential_landuse_context": bool(landuse_matches[index]),
            "residential_landuse_source_feature_ids": landuse_matches[index],
            "osm_building_semantic_match": osm_match,
            "semantic_class": semantic_class,
            "semantic_class_source": (
                "explicit_osm_building_tags_via_mutual_spatial_match"
                if osm_match else None
            ),
        })

    summary = {
        "microsoft_feature_count": len(microsoft_features),
        "osm_building_feature_count": len(osm_features),
        "osm_residential_landuse_polygon_count": len(residential_landuse_features),
        "microsoft_features_in_residential_landuse_context": landuse_count,
        "residential_landuse_context_percent": round(
            100 * landuse_count / len(microsoft_features), 3
        ) if microsoft_features else 0.0,
        "microsoft_feature_count_by_boundary_relation": dict(feature_counts_by_relation),
        "residential_landuse_context_count_by_boundary_relation": dict(landuse_counts_by_relation),
        "city_features_in_residential_landuse_context": landuse_counts_by_relation.get("inside", 0),
        "city_residential_landuse_context_percent": round(
            100 * landuse_counts_by_relation.get("inside", 0) / feature_counts_by_relation.get("inside", 1), 3
        ) if feature_counts_by_relation.get("inside", 0) else 0.0,
        "microsoft_features_with_mutual_unique_osm_semantic_match": matched_count,
        "semantic_class_counts": dict(semantic_counts),
        "semantic_class_counts_by_boundary_relation": {
            relation: dict(counts) for relation, counts in sorted(semantic_counts_by_relation.items())
        },
        "match_quality": match_summary,
    }
    return sidecar, summary


def analyze_snapshots(
    microsoft_dir: Path,
    osm_dir: Path,
    output_dir: Path,
) -> dict[str, Any]:
    microsoft_manifest = json.loads((microsoft_dir / "manifest.json").read_text(encoding="utf-8"))
    osm_manifest = json.loads((osm_dir / "manifest.json").read_text(encoding="utf-8"))
    if microsoft_manifest.get("coordinate_reference_system") != "EPSG:4326":
        raise ResidentialContextError("Microsoft snapshot must use EPSG:4326")
    if osm_manifest.get("coordinate_reference_system") != "OGC:CRS84 (longitude, latitude)":
        raise ResidentialContextError("OSM snapshot must use OGC:CRS84")
    if microsoft_manifest.get("aoi", {}).get("census_geoid") != osm_manifest.get("boundary", {}).get("geoid"):
        raise ResidentialContextError("Microsoft and OSM snapshots use different Census boundaries")

    microsoft = read_jsonl_gzip(microsoft_dir / microsoft_manifest["assets"]["buildings"]["path"])
    osm = read_jsonl_gzip(osm_dir / osm_manifest["assets"]["features"]["path"])
    osm_buildings = [feature for feature in osm if _is_osm_building(feature)]
    residential_landuse = [feature for feature in osm if _is_residential_landuse(feature)]
    if not microsoft:
        raise ResidentialContextError("Microsoft footprint snapshot is empty")

    transformer = Transformer.from_crs(
        "EPSG:4326", COMPARISON_CRS, always_xy=True,
        allow_ballpark=True, only_best=False,
    )
    microsoft_geometries = _project_features(microsoft, transformer)
    osm_building_geometries = _project_features(osm_buildings, transformer)
    landuse_geometries = _project_features(residential_landuse, transformer)

    sidecar, summary = build_semantic_sidecar(
        microsoft,
        microsoft_geometries,
        osm_buildings,
        osm_building_geometries,
        residential_landuse,
        landuse_geometries,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    asset = _write_gzip_jsonl(output_dir / "semantic-context.jsonl.gz", sidecar)
    manifest = {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "license": "ODbL-1.0",
        "license_url": "https://opendatacommons.org/licenses/odbl/1-0/",
        "attribution": "Contains OpenStreetMap-derived semantic data; © OpenStreetMap contributors.",
        "coordinate_reference_system": None,
        "geometry_included": False,
        "comparison_crs": COMPARISON_CRS,
        "comparison_transform_accuracy_m": transformer.accuracy,
        "sources": {
            "microsoft": {
                "release": microsoft_manifest.get("dataset_index_release"),
                "license": microsoft_manifest.get("license"),
                "feature_count": len(microsoft),
                "manifest_sha256": hashlib.sha256(
                    (microsoft_dir / "manifest.json").read_bytes()
                ).hexdigest(),
            },
            "osm": {
                "downloaded_at_utc": (osm_manifest.get("source") or {}).get("downloaded_at_utc"),
                "source_last_modified": (osm_manifest.get("source") or {}).get("last_modified"),
                "source_pbf_sha256": (osm_manifest.get("source") or {}).get("sha256"),
                "license": osm_manifest.get("license"),
                "feature_count": len(osm),
                "manifest_sha256": hashlib.sha256(
                    (osm_dir / "manifest.json").read_bytes()
                ).hexdigest(),
            },
        },
        "policy": {
            "residential_landuse": "neighborhood context only; never treated as building occupancy",
            "osm_building_semantic_transfer": "mutual unique best spatial match with IoU >= 0.8",
            "geometry_merge": False,
            "identity_merge": False,
            "missing_or_generic_osm_building_tags": "unclassified",
            "sidecar_license": "ODbL-1.0 because the sidecar contains derived OSM semantic relationships; Microsoft geometry remains in its separate CDLA-Permissive-2.0 asset.",
        },
        "summary": summary,
        "assets": {"semantic_context": asset},
        "limitations": [
            "OSM is community-mapped and is not a surveyed occupancy register.",
            "Residential landuse context does not prove that each building inside the polygon is residential.",
            "Spatial overlap is not a persistent identity key; only explicit OSM tags are transferred through a mutual, unambiguous high-overlap match.",
            "Microsoft footprints and heights remain model-derived estimates and are not independently positionally or vertically validated by this analysis.",
            "Microsoft and OSM geometries remain separate; this sidecar contains references and semantics only.",
            "The shared comparison transform is used for relative spatial matching and does not validate absolute source position.",
        ],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--microsoft-dir", type=Path, required=True)
    parser.add_argument("--osm-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/residential-context"))
    args = parser.parse_args()
    manifest = analyze_snapshots(args.microsoft_dir, args.osm_dir, args.output_dir)
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
