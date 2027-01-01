#!/usr/bin/env python3
"""Compile Overture Places and explicit OSM building tags into per-building game semantics.

The output is a separate, versioned 500 m semantic layer. It never changes
building geometry. Place points are automatically assigned only when exactly
one city building footprint contains the point; near misses are review
candidates, not guessed assignments.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import CRS, Transformer
from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

from scripts.world.address_matching import parse_site_address


SCHEMA_VERSION = "1.0.0"
PROJECT_CRS = "EPSG:6344"
SOURCE_CRS = "OGC:CRS84"
REVIEW_RADIUS_M = 15.0

ROOT_CATEGORY_MAP = {
    "services_and_business": "professional_services",
    "food_and_drink": "food_and_drink",
    "shopping": "retail",
    "health_care": "healthcare",
    "lifestyle_services": "personal_services",
    "travel_and_transportation": "transportation",
    "education": "education",
    "community_and_government": "civic_government",
    "arts_and_entertainment": "entertainment_culture",
    "sports_and_recreation": "recreation",
    "lodging": "lodging",
}
RELIGIOUS_CATEGORIES = {
    "christian_place_of_worship", "muslim_place_of_worship", "hindu_place_of_worship",
    "jewish_place_of_worship", "buddhist_place_of_worship", "place_of_worship",
    "religious_organization",
}
CULTURAL_CATEGORIES = {
    "historic_site", "monument", "museum", "art_gallery", "cultural_center",
    "arts_and_entertainment", "music_venue", "theatre_venue", "movie_theater",
    "performing_arts_venue", "event_venue", "stadium_arena", "zoo",
}
INDUSTRIAL_CATEGORIES = {
    "manufacturer", "storage_facility", "warehouse", "supplier_or_distributor",
    "b2b_industrial_and_machine_service", "b2b_transportation_and_storage_service",
    "distribution_center", "factory", "industrial_service",
}
AUTOMOTIVE_CATEGORIES = {
    "automotive_service", "gas_station", "fueling_station", "auto_dealer",
    "vehicle_dealer", "vehicle_parts_store", "vehicle_service", "car_wash",
}
PARKING_CATEGORIES = {"parking", "parking_garage", "parking_lot"}
RESIDENTIAL_CATEGORIES = {
    "apartment", "condominium", "private_lodging", "senior_living_facility",
    "assisted_living_facility", "retirement_community",
}
NON_BUILDING_CATEGORIES = {
    "park", "dog_park", "beach", "garden", "river", "lake", "bridge", "pier",
    "nature_reserve", "mountain", "recreational_trail_or_path", "public_plaza",
    "public_fountain", "playground", "sport_field", "sport_court", "sport_league",
    "sport_team", "national_park", "golf_course",
}
OSM_AMENITY_MAP = {
    "restaurant": "food_and_drink", "fast_food": "food_and_drink",
    "cafe": "food_and_drink", "bar": "food_and_drink", "pub": "food_and_drink",
    "biergarten": "food_and_drink", "bank": "professional_services", "atm": "professional_services",
    "clinic": "healthcare", "doctors": "healthcare", "dentist": "healthcare",
    "hospital": "healthcare", "pharmacy": "healthcare", "veterinary": "healthcare",
    "school": "education", "university": "education", "college": "education",
    "kindergarten": "education", "childcare": "education", "library": "education",
    "place_of_worship": "religious", "fire_station": "civic_government",
    "police": "civic_government", "townhall": "civic_government",
    "courthouse": "civic_government", "post_office": "civic_government",
    "community_centre": "civic_government", "social_facility": "civic_government",
    "fuel": "automotive", "car_wash": "automotive", "vehicle_inspection": "automotive",
    "parking": "parking", "theatre": "entertainment_culture",
    "cinema": "entertainment_culture", "music_venue": "entertainment_culture",
    "events_venue": "entertainment_culture", "museum": "entertainment_culture",
}
OSM_SHOP_MAP = {
    "car_repair": "automotive", "car_parts": "automotive", "car": "automotive",
    "tyres": "automotive", "fuel": "automotive",
    "chemist": "healthcare", "medical_supply": "healthcare",
    "beauty": "personal_services", "hairdresser": "personal_services",
    "laundry": "personal_services", "repair": "personal_services",
}
OSM_TOURISM_MAP = {
    "hotel": "lodging", "motel": "lodging", "guest_house": "lodging",
    "hostel": "lodging", "museum": "entertainment_culture",
    "attraction": "entertainment_culture",
}
OSM_BUILDING_MAP = {
    "commercial": "generic_commercial", "retail": "retail",
    "office": "professional_services", "industrial": "industrial_logistics",
    "warehouse": "industrial_logistics", "school": "education",
    "university": "education", "college": "education", "hospital": "healthcare",
    "church": "religious", "cathedral": "religious", "mosque": "religious",
    "synagogue": "religious", "temple": "religious", "hotel": "lodging",
    "restaurant": "food_and_drink", "fire_station": "civic_government",
    "government": "civic_government", "public": "civic_government",
    "parking": "parking", "house": "residential", "detached": "residential",
    "semidetached_house": "residential", "residential": "residential",
    "apartments": "residential", "terrace": "residential",
}
OSM_RELEVANT_TAGS = (
    "building", "building:use", "amenity", "shop", "tourism", "historic",
    "name", "brand", "operator", "office", "craft",
)


class BusinessSemanticError(ValueError):
    """Raised when a source package or semantic association is invalid."""


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_gzip_json(path: Path, value: dict[str, Any]) -> dict[str, Any]:
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        with gzip.GzipFile(fileobj=handle, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            stream.write(raw)
    compressed = path.read_bytes()
    return {
        "file": path.name,
        "compression": "gzip",
        "bytes": len(compressed),
        "uncompressed_bytes": len(raw),
        "sha256": sha256_bytes(compressed),
        "uncompressed_sha256": sha256_bytes(raw),
    }


def _write_gzip_jsonl(path: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    raw = b"".join(
        (json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        for row in rows
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        with gzip.GzipFile(fileobj=handle, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            stream.write(raw)
    compressed = path.read_bytes()
    return {
        "file": path.name,
        "compression": "gzip",
        "feature_count": len(rows),
        "bytes": len(compressed),
        "uncompressed_bytes": len(raw),
        "sha256": sha256_bytes(compressed),
        "uncompressed_sha256": sha256_bytes(raw),
    }


def game_category_for_place(place: dict[str, Any]) -> str | None:
    basic = str(place.get("basic_category") or "").strip().casefold()
    taxonomy = place.get("taxonomy") if isinstance(place.get("taxonomy"), dict) else {}
    hierarchy = taxonomy.get("hierarchy") if isinstance(taxonomy.get("hierarchy"), list) else []
    root = str(hierarchy[0]).casefold() if hierarchy else ""
    if basic in NON_BUILDING_CATEGORIES:
        return None
    if basic in RESIDENTIAL_CATEGORIES:
        return "residential"
    if basic in RELIGIOUS_CATEGORIES:
        return "religious"
    if basic in CULTURAL_CATEGORIES:
        return "entertainment_culture"
    if basic in INDUSTRIAL_CATEGORIES:
        return "industrial_logistics"
    if basic in AUTOMOTIVE_CATEGORIES:
        return "automotive"
    if basic in PARKING_CATEGORIES:
        return "parking"
    if root == "cultural_and_historic":
        return "entertainment_culture"
    if root == "travel_and_transportation":
        return "automotive" if basic in AUTOMOTIVE_CATEGORIES else "transportation"
    return ROOT_CATEGORY_MAP.get(root)


def classify_osm_tags(tags: dict[str, str] | None) -> str | None:
    if not isinstance(tags, dict):
        return None
    shop = str(tags.get("shop") or "").casefold()
    if shop:
        return OSM_SHOP_MAP.get(shop, "retail")
    amenity = str(tags.get("amenity") or "").casefold()
    if amenity in OSM_AMENITY_MAP:
        return OSM_AMENITY_MAP[amenity]
    tourism = str(tags.get("tourism") or "").casefold()
    if tourism in OSM_TOURISM_MAP:
        return OSM_TOURISM_MAP[tourism]
    historic = str(tags.get("historic") or "").casefold()
    if historic:
        return "entertainment_culture"
    building_use = str(tags.get("building:use") or "").casefold()
    building = str(tags.get("building") or "").casefold()
    if building_use in OSM_BUILDING_MAP:
        return OSM_BUILDING_MAP[building_use]
    return OSM_BUILDING_MAP.get(building)


def register_osm_place_building_assignment(
    assignments: dict[str, int],
    source_feature_id: str,
    building_index: int,
) -> None:
    """Require one OSM place source identity to resolve to at most one building."""
    previous = assignments.get(source_feature_id)
    if previous is not None and previous != building_index:
        raise BusinessSemanticError(
            f"OSM POI source feature {source_feature_id} resolves to multiple building footprints"
        )
    assignments[source_feature_id] = building_index


def append_osm_place_if_unique(
    building: dict[str, Any],
    address_feature: dict[str, Any],
    category: str,
) -> bool:
    """Append one categorized OSM POI unless the exact OSM source identity already exists.

    Similar names or categories are not sufficient evidence that two POIs are the
    same real-world place. Distinct OSM source IDs must remain distinct identities.
    """
    tags = address_feature.get("tags", {})
    name = tags.get("name") or tags.get("brand")
    basic_category = next((
        tags.get(key) for key in ("shop", "amenity", "office", "craft", "tourism", "leisure", "historic")
        if tags.get(key)
    ), None)
    source_feature_id = address_feature.get("source_feature_id")
    if not isinstance(source_feature_id, str) or not source_feature_id.startswith("osm:"):
        raise BusinessSemanticError("OSM POI is missing a valid persistent source feature ID")
    duplicate = any(
        existing.get("place_id") == source_feature_id
        or any(
            source.get("source_feature_id") == source_feature_id
            for source in existing.get("sources", [])
        )
        for existing in building.get("places", [])
    )
    if duplicate:
        return False
    building.setdefault("places", []).append({
        "place_id": source_feature_id,
        "name": name,
        "brand": tags.get("brand"),
        "basic_category": basic_category,
        "taxonomy": None,
        "game_category": category,
        "operating_status": "unknown",
        "confidence": "explicit_osm_tag",
        "sources": [{
            "source": "OpenStreetMap",
            "source_feature_id": source_feature_id,
            "license": "ODbL-1.0",
        }],
        "source_type": "osm",
        "association_method": "osm_point_inside_footprint",
        "association_confidence": "high",
    })
    return True


def summarize_parcel_use(records: list[dict[str, Any]]) -> dict[str, Any] | None:
    unique: dict[str, dict[str, Any]] = {}
    for record in records:
        codes = ",".join(sorted(str(item.get("code") or "") for item in record.get("landuse_codes", [])))
        identity = str(
            record.get("handle")
            or record.get("parcel_id")
            or f"{record.get('address_base_key_sha256')}:{record.get('address_unit_key_sha256')}:{codes}"
        )
        method = str(record.get("_match_method") or "address_hash_base")
        source = str(record.get("_match_source") or "address_hash")
        confidence = str(record.get("_match_confidence") or ("high" if method == "address_hash_unit" else "medium"))
        if identity in unique:
            existing = unique[identity]
            existing["_match_sources"] = sorted(set(existing.get("_match_sources", [])) | {source})
            existing["_match_methods"] = sorted(set(existing.get("_match_methods", [])) | {method})
            existing["_match_confidences"] = sorted(set(existing.get("_match_confidences", [])) | {confidence})
        else:
            unique[identity] = {
                **record,
                "_match_sources": [source],
                "_match_methods": [method],
                "_match_confidences": [confidence],
            }
    rows = list(unique.values())
    if not rows:
        return None
    landuse: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        for item in row.get("landuse_codes", []):
            key = (str(item.get("code") or ""), str(item.get("description") or ""))
            if key[0]:
                landuse[key] = item
    categories = sorted({
        str(item["game_category"])
        for item in landuse.values()
        if item.get("game_category")
    })
    zoning_by_identity: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        for item in row.get("zoning_codes", []):
            key = (str(item.get("field") or ""), str(item.get("code") or ""))
            if key[1]:
                zoning_by_identity[key] = item
    zoning_districts = [
        {
            "field": field,
            "code": code,
            "district_name": zoning_by_identity[(field, code)].get("district_name"),
            "zoning_category": zoning_by_identity[(field, code)].get("zoning_category"),
        }
        for field, code in sorted(zoning_by_identity)
    ]
    zoning_categories = sorted({
        str(item["zoning_category"])
        for item in zoning_districts
        if item.get("zoning_category")
    })
    zoning_primary_category = (
        "mixed_zoning" if len(zoning_categories) > 1
        else zoning_categories[0] if zoning_categories
        else None
    )
    if not categories and not zoning_districts:
        return None
    primary = "mixed_use" if len(categories) > 1 else categories[0] if categories else "unknown"
    methods = {method for row in rows for method in row.get("_match_methods", [str(row.get("_match_method") or "address_hash_base")])}
    confidences = {confidence for row in rows for confidence in row.get("_match_confidences", [])}
    confidence = "high" if len(rows) == 1 and confidences == {"high"} else "medium"
    sources = sorted({source for row in rows for source in row.get("_match_sources", [])})
    return {
        "primary_game_category": primary,
        "game_categories": categories,
        "parcel_count": len(rows),
        "landuse_codes": [
            {"code": code, "description": description, "game_category": landuse[(code, description)].get("game_category")}
            for code, description in sorted(landuse)
        ],
        "assessor_class_codes": sorted({
            str(row["assessor_class_code"])
            for row in rows if row.get("assessor_class_code")
        }),
        "zoning_districts": zoning_districts,
        "zoning_categories": zoning_categories,
        "zoning_primary_category": zoning_primary_category,
        "zoning_association_method": "parcel_handle_via_spatial_intersection" if "parcel_polygon_coverage" in methods else "parcel_handle_via_normalized_address_hash",
        "association_method": "parcel_polygon_intersection" if "parcel_polygon_coverage" in methods else "normalized_address_hash",
        "association_methods": sorted(methods),
        "association_sources": sources,
        "association_confidence": confidence,
    }


def summarize_building(
    semantic_class: str,
    places: list[dict[str, Any]],
    osm_tags: dict[str, str] | None,
    parcel_use: dict[str, Any] | None = None,
) -> dict[str, Any]:
    categorized = [place for place in places if place.get("game_category")]
    place_categories = sorted({str(place["game_category"]) for place in categorized})
    osm_category = classify_osm_tags(osm_tags)
    parcel_categories = sorted(set(parcel_use.get("game_categories", []))) if parcel_use else []
    all_categories = sorted(set(place_categories) | set(parcel_categories) | ({osm_category} if osm_category else set()))
    source_conflict = bool(
        (osm_category and place_categories and osm_category not in place_categories and osm_category != "generic_commercial")
        or (parcel_categories and place_categories and not set(parcel_categories).intersection(place_categories)
            and not set(parcel_categories).issubset({"generic_commercial"}))
        or (osm_category and parcel_categories and osm_category not in parcel_categories
            and osm_category != "generic_commercial")
    )
    if place_categories:
        if len(place_categories) > 1 or len(parcel_categories) > 1 or (
            semantic_class == "residential" and place_categories[0] != "residential"
        ) or ("residential" in parcel_categories and place_categories[0] != "residential") or (
            osm_category == "residential" and place_categories[0] != "residential"
        ):
            primary = "mixed_use"
        else:
            primary = place_categories[0]
    elif parcel_use and parcel_categories:
        if len(parcel_categories) > 1 or (
            osm_category == "residential" and any(category != "residential" for category in parcel_categories)
        ) or (
            "residential" in parcel_categories and osm_category and osm_category != "residential"
        ):
            primary = "mixed_use"
        else:
            primary = parcel_use["primary_game_category"]
    elif osm_category:
        primary = osm_category
    elif semantic_class == "non_residential":
        primary = "generic_non_residential"
    elif semantic_class == "residential":
        primary = "residential"
    elif semantic_class == "ancillary":
        primary = "ancillary"
    else:
        primary = "unknown"
    return {
        "primary_game_category": primary,
        "game_categories": all_categories,
        "place_count": len(places),
        "overture_place_count": sum(1 for place in places if place.get("source_type") == "overture"),
        "osm_poi_count": sum(1 for place in places if place.get("source_type") == "osm"),
        "occupant_count": len(categorized),
        "multi_place": len(places) > 1,
        "source_conflict": source_conflict,
        "osm_game_category": osm_category,
        "assessor_game_categories": parcel_categories,
        "zoning_districts": parcel_use.get("zoning_districts", []) if parcel_use else [],
        "zoning_categories": parcel_use.get("zoning_categories", []) if parcel_use else [],
        "assessor_association_method": parcel_use.get("association_method") if parcel_use else None,
        "assessor_association_methods": parcel_use.get("association_methods", []) if parcel_use else [],
        "zoning_primary_category": parcel_use.get("zoning_primary_category") if parcel_use else None,
    }


def _load_osm_building_tags(path: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    result: dict[str, dict[str, Any]] = {}
    address_points: list[dict[str, Any]] = []
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            feature = json.loads(line)
            properties = feature.get("properties") or {}
            role = properties.get("geometry_role")
            layers = properties.get("layers", [])
            raw_tags = properties.get("tags") if isinstance(properties.get("tags"), dict) else {}
            is_building_area = role == "area" and "buildings" in layers
            is_address_point = role == "point" and "address_points" in layers
            is_business_point = role == "point" and any(
                raw_tags.get(key) for key in ("shop", "amenity", "office", "craft", "tourism", "leisure", "historic")
            )
            if not is_building_area and not is_address_point and not is_business_point:
                continue
            if properties.get("source_license") != "ODbL-1.0":
                raise BusinessSemanticError("OSM semantic feature is missing ODbL provenance")
            source_id = properties.get("source_feature_id")
            if not isinstance(source_id, str):
                continue
            if is_building_area:
                relevant = {
                    key: str(raw_tags[key])
                    for key in OSM_RELEVANT_TAGS
                    if raw_tags.get(key) is not None and str(raw_tags[key]).strip()
                }
                result[source_id] = {
                    "tags": relevant,
                    "address_base_key_sha256": properties.get("address_base_key_sha256"),
                    "address_unit_key_sha256": properties.get("address_unit_key_sha256"),
                }
            elif role == "point" and isinstance(feature.get("geometry"), dict):
                relevant = {
                    key: str(raw_tags[key])
                    for key in OSM_RELEVANT_TAGS
                    if raw_tags.get(key) is not None and str(raw_tags[key]).strip()
                }
                category = classify_osm_tags(relevant)
                base_hash = properties.get("address_base_key_sha256")
                if base_hash or category:
                    address_points.append({
                        "source_feature_id": source_id,
                        "address_base_key_sha256": base_hash,
                        "address_unit_key_sha256": properties.get("address_unit_key_sha256"),
                        "geometry": feature["geometry"],
                        "tags": relevant,
                        "game_category": category,
                    })
    return result, address_points


def _load_parcel_uses(parcel_root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest_path = parcel_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("type") != "STLCityAssessorParcelUseSnapshot" or manifest.get("schema_version") != "1.0.0":
        raise BusinessSemanticError("Unsupported City Assessor parcel-use manifest")
    asset = manifest.get("assets", {}).get("parcel_uses", {})
    path = parcel_root / asset.get("file", "")
    if not path.is_file() or path.stat().st_size != asset.get("bytes") or sha256_file(path) != asset.get("sha256"):
        raise BusinessSemanticError("Assessor parcel-use asset failed integrity validation")
    rows = [json.loads(line) for line in gzip.open(path, "rt", encoding="utf-8")]
    if len(rows) != asset.get("feature_count"):
        raise BusinessSemanticError("Assessor parcel-use feature count mismatch")
    return rows, manifest


def _parcel_matches_for_address(
    parcel_by_base: dict[str, list[dict[str, Any]]],
    base_hash: str | None,
    unit_hash: str | None,
) -> list[dict[str, Any]]:
    if not base_hash:
        return []
    candidates = parcel_by_base.get(base_hash, [])
    if unit_hash:
        exact = [row for row in candidates if row.get("address_unit_key_sha256") == unit_hash]
        if exact:
            return [{**row, "_match_method": "address_hash_unit"} for row in exact]
        unit_specific = [row for row in candidates if row.get("address_unit_key_sha256")]
        if unit_specific:
            return []
    return [{**row, "_match_method": "address_hash_base"} for row in candidates]



def _load_parcel_polygons(parcel_root: Path, minimum_feature_count: int = 100_000) -> tuple[list[str], list[Any], dict[str, Any]]:
    manifest_path = parcel_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("type") != "STLCityAssessorParcelPolygonSnapshot" or manifest.get("schema_version") != "1.0.0":
        raise BusinessSemanticError("Unsupported City Assessor parcel polygon manifest")
    asset = manifest.get("assets", {}).get("parcel_polygons", {})
    path = parcel_root / asset.get("file", "")
    if not path.is_file() or path.stat().st_size != asset.get("bytes") or sha256_file(path) != asset.get("sha256"):
        raise BusinessSemanticError("Assessor parcel polygon asset failed compressed integrity validation")
    handles: list[str] = []
    geometries: list[Any] = []
    seen: set[str] = set()
    raw_digest = hashlib.sha256()
    raw_bytes = 0
    with gzip.open(path, "rb") as stream:
        for raw_line in stream:
            raw_digest.update(raw_line)
            raw_bytes += len(raw_line)
            row = json.loads(raw_line.decode("utf-8"))
            handle = str(row.get("handle") or "").strip()
            geometry = shape(row.get("geometry") or {})
            if not handle or handle in seen:
                raise BusinessSemanticError("Assessor parcel polygon has a missing or duplicate HANDLE")
            if geometry.is_empty or geometry.geom_type not in ("Polygon", "MultiPolygon") or not geometry.is_valid:
                raise BusinessSemanticError(f"Assessor parcel polygon geometry is invalid: {handle}")
            seen.add(handle)
            handles.append(handle)
            geometries.append(geometry)
    if raw_bytes != asset.get("uncompressed_bytes") or raw_digest.hexdigest() != asset.get("uncompressed_sha256"):
        raise BusinessSemanticError("Assessor parcel polygon asset failed decompressed integrity validation")
    if len(handles) != asset.get("feature_count"):
        raise BusinessSemanticError("Assessor parcel polygon feature count mismatch")
    if len(handles) < minimum_feature_count:
        raise BusinessSemanticError(f"Assessor parcel polygon coverage is unexpectedly small: {len(handles)}")
    if manifest.get("coordinate_reference", {}).get("target") != PROJECT_CRS:
        raise BusinessSemanticError("Assessor parcel polygons are not in EPSG:6344")
    if manifest.get("coordinate_reference", {}).get("axis_order") != ["east", "north"]:
        raise BusinessSemanticError("Assessor parcel polygon axis order is invalid")
    return handles, geometries, manifest

def _associate_building_to_parcels(
    building_geometry: Any,
    parcel_tree: STRtree,
    parcel_geometries: list[Any],
    *,
    single_parcel_coverage: float = 0.85,
    multi_parcel_coverage: float = 0.85,
    minimum_component_coverage: float = 0.15,
) -> dict[str, Any]:
    """Associate only parcels that geometrically cover a defensible share of a footprint."""
    area = float(building_geometry.area)
    if not math.isfinite(area) or area <= 0:
        return {"method": "invalid_building_area", "parcel_indices": [], "coverage": 0.0}
    candidate_indices = [int(index) for index in parcel_tree.query(building_geometry)]
    if not candidate_indices:
        return {"method": "no_parcel_intersection", "parcel_indices": [], "coverage": 0.0}
    intersections: list[tuple[int, Any, float]] = []
    for index in candidate_indices:
        parcel = parcel_geometries[index]
        if parcel.covers(building_geometry):
            intersections.append((index, building_geometry, 1.0))
            continue
        overlap = building_geometry.intersection(parcel)
        ratio = float(overlap.area / area)
        if ratio > 0.005:
            intersections.append((index, overlap, ratio))
    if not intersections:
        return {
            "method": "no_meaningful_parcel_intersection",
            "parcel_indices": [],
            "coverage": 0.0,
            "candidate_count": len(candidate_indices),
        }
    intersections.sort(key=lambda item: (-item[2], item[0]))
    significant = [item for item in intersections if item[2] >= minimum_component_coverage]
    coverage = float(unary_union([item[1] for item in intersections]).area / area)
    summed_coverage = sum(item[2] for item in intersections)
    overlap_excess = max(0.0, summed_coverage - coverage)
    if overlap_excess > 0.10:
        return {
            "method": "ambiguous_overlapping_parcel_polygons",
            "parcel_indices": [],
            "coverage": min(1.0, coverage),
            "candidate_count": len(candidate_indices),
        }
    if len(significant) >= 2 and coverage >= multi_parcel_coverage:
        return {
            "method": "parcel_polygon_intersection",
            "parcel_indices": [item[0] for item in significant],
            "coverage": min(1.0, coverage),
            "confidence": "medium",
            "candidate_count": len(candidate_indices),
        }
    top = intersections[0]
    if top[2] >= single_parcel_coverage:
        return {
            "method": "parcel_polygon_intersection",
            "parcel_indices": [top[0]],
            "coverage": min(1.0, coverage),
            "confidence": "high" if top[2] >= 0.95 else "medium",
            "candidate_count": len(candidate_indices),
        }
    return {
        "method": "partial_or_ambiguous_parcel_intersection",
        "parcel_indices": [],
        "coverage": min(1.0, coverage),
        "candidate_count": len(candidate_indices),
    }


def _load_places(places_root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest_path = places_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("type") != "STLCitywideOverturePlacesSnapshot" or manifest.get("schema_version") != "1.0.0":
        raise BusinessSemanticError("Unsupported Overture Places manifest")
    asset = manifest.get("assets", {}).get("places", {})
    path = places_root / asset.get("file", "")
    if not path.is_file() or path.stat().st_size != asset.get("bytes") or sha256_file(path) != asset.get("sha256"):
        raise BusinessSemanticError("Overture Places asset failed integrity validation")
    rows = [json.loads(line) for line in gzip.open(path, "rt", encoding="utf-8")]
    if len(rows) != manifest.get("summary", {}).get("accepted_place_count"):
        raise BusinessSemanticError("Overture Places manifest feature count mismatch")
    return rows, manifest


def _load_buildings(source_root: Path) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    root = source_root / "citywide-building-tiles"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    index_path = root / "building-tile-index.json"
    index_bytes = index_path.read_bytes()
    if sha256_bytes(index_bytes) != manifest.get("index_sha256"):
        raise BusinessSemanticError("Building tile index checksum mismatch")
    index = json.loads(index_bytes)
    if index.get("coordinate_reference", {}).get("projected") != PROJECT_CRS:
        raise BusinessSemanticError("Building tile CRS must be EPSG:6344")
    if index.get("source", {}).get("license") != "CDLA-Permissive-2.0":
        raise BusinessSemanticError("Unexpected building geometry license")
    anchor = index.get("preview_frame", {}).get("anchor_projected_m")
    anchor_info = index.get("preview_frame", {}).get("anchor")
    if not isinstance(anchor, list) or len(anchor) != 2 or not isinstance(anchor_info, dict):
        raise BusinessSemanticError("Building tile preview anchor is missing")
    transformer = Transformer.from_crs(
        CRS.from_user_input(SOURCE_CRS), CRS.from_epsg(6344),
        always_xy=True, allow_ballpark=False, only_best=True,
    )
    projected_anchor = transformer.transform(
        float(anchor_info["longitude"]), float(anchor_info["latitude"]), errcheck=True,
    )
    delta = math.hypot(projected_anchor[0] - anchor[0], projected_anchor[1] - anchor[1])
    if delta > 0.01:
        raise BusinessSemanticError(f"Place/building anchor mismatch is {delta:.4f} m")
    semantic_source_path = source_root / "residential-context" / "semantic-context.jsonl.gz"
    osm_source_path = source_root / "source" / "osm" / "manifest.json"
    if not semantic_source_path.is_file() or not osm_source_path.is_file():
        raise BusinessSemanticError("Source OSM semantic context is incomplete")
    osm_manifest = json.loads(osm_source_path.read_text(encoding="utf-8"))
    if osm_manifest.get("license") != "ODbL-1.0":
        raise BusinessSemanticError("OSM source manifest is not ODbL-1.0")
    return index["tiles"], index, {
        "transformer": transformer,
        "anchor": [float(anchor[0]), float(anchor[1])],
        "manifest_sha256": sha256_file(root / "manifest.json"),
        "index_sha256": sha256_bytes(index_bytes),
        "osm_manifest_sha256": sha256_file(osm_source_path),
    }


def _associate_point(point: Point, tree: STRtree, geometries: list[Any], review_radius_m: float) -> dict[str, Any]:
    candidate_indices = [int(index) for index in tree.query(point)]
    containing = sorted(index for index in candidate_indices if geometries[index].covers(point))
    if len(containing) == 1:
        return {"method": "point_inside_footprint", "building_index": containing[0], "confidence": "high"}
    if len(containing) > 1:
        return {"method": "ambiguous_multiple_footprints", "building_indices": containing, "confidence": "ambiguous"}
    nearby = [int(index) for index in tree.query(point.buffer(review_radius_m))]
    distances = sorted(
        ((float(geometries[index].distance(point)), index) for index in nearby),
        key=lambda item: (item[0], item[1]),
    )
    if distances and distances[0][0] <= review_radius_m:
        return {
            "method": "nearby_review_only",
            "nearest_building_index": distances[0][1],
            "distance_m": distances[0][0],
            "second_nearest_distance_m": distances[1][0] if len(distances) > 1 else None,
            "confidence": "review",
        }
    return {"method": "no_footprint_match", "confidence": "unassigned"}


def _resolve_address_building(
    candidates: list[dict[str, Any]],
    unit_hash: str | None,
) -> dict[str, Any]:
    if not candidates:
        return {"method": "no_address_building_match", "confidence": "unassigned"}
    selected = candidates
    method = "address_hash_base"
    confidence = "medium"
    if unit_hash:
        exact = [row for row in candidates if row.get("unit_hash") == unit_hash]
        if exact:
            selected = exact
            method = "address_hash_unit"
            confidence = "high"
        elif any(row.get("unit_hash") for row in candidates):
            return {
                "method": "ambiguous_address_unit_mismatch",
                "confidence": "ambiguous",
                "building_indices": sorted({int(row["building_index"]) for row in candidates}),
            }
    indices = sorted({int(row["building_index"]) for row in selected})
    if len(indices) == 1:
        return {
            "method": method,
            "confidence": confidence,
            "building_index": indices[0],
            "sources": sorted({str(row.get("source") or "osm_address") for row in selected}),
        }
    if len(indices) > 1:
        return {
            "method": "ambiguous_address_multiple_buildings",
            "confidence": "ambiguous",
            "building_indices": indices,
        }
    return {"method": "no_address_building_match", "confidence": "unassigned"}


def _resolve_place_address(
    place: dict[str, Any],
    address_candidates: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    matches: list[dict[str, Any]] = []
    ambiguous_indices: set[int] = set()
    for address in place.get("addresses", []):
        if not isinstance(address, dict):
            continue
        keys = parse_site_address(address.get("freeform"))
        if not keys:
            continue
        result = _resolve_address_building(
            address_candidates.get(keys["base"], []), keys.get("unit")
        )
        if result.get("building_index") is not None:
            matches.append(result)
        else:
            ambiguous_indices.update(int(index) for index in result.get("building_indices", []))
    building_indices = sorted({int(row["building_index"]) for row in matches})
    if len(building_indices) == 1 and not (ambiguous_indices - set(building_indices)):
        selected = [row for row in matches if int(row["building_index"]) == building_indices[0]]
        confidence = "high" if any(row.get("confidence") == "high" for row in selected) else "medium"
        return {
            "method": "address_match_osm_building_or_point",
            "confidence": confidence,
            "building_index": building_indices[0],
            "sources": sorted({source for row in selected for source in row.get("sources", [])}),
        }
    if len(building_indices) > 1 or ambiguous_indices:
        return {
            "method": "ambiguous_address_building_match",
            "confidence": "ambiguous",
            "building_indices": sorted(set(building_indices) | ambiguous_indices),
        }
    return {"method": "no_address_building_match", "confidence": "unassigned"}


def _place_parcel_use_records(
    place: dict[str, Any],
    parcel_by_base: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for address in place.get("addresses", []):
        if not isinstance(address, dict):
            continue
        keys = parse_site_address(address.get("freeform"))
        if not keys:
            continue
        for record in _parcel_matches_for_address(parcel_by_base, keys.get("base"), keys.get("unit")):
            record["_match_source"] = "overture_place_address_hash"
            records.append(record)
    return records


def _business_license_metadata(
    parcel_uses_included: bool,
    parcel_polygons_included: bool,
) -> dict[str, Any]:
    assessor_included = parcel_uses_included or parcel_polygons_included
    additional_terms = []
    source_licenses = ["ODbL-1.0", "CDLA-Permissive-2.0", "Apache-2.0", "CC0-1.0"]
    if parcel_uses_included:
        additional_terms.append(
            "City of St. Louis public-dataset terms; no separate SPDX license is declared for the Assessor tabular dataset."
        )
        source_licenses.append("City of St. Louis public-dataset terms (Assessor land-use and zoning)")
    if parcel_polygons_included:
        additional_terms.append(
            "City Assessor Mapping Division GIS terms; redistribution permission is unresolved."
        )
        source_licenses.append("City Assessor Mapping Division GIS terms")
    return {
        "database": (
            "ODbL-1.0 for OSM-derived database content; Overture Places records retain their "
            "per-record source licenses and required notices; Microsoft building geometry "
            "is CDLA-Permissive-2.0."
            if not assessor_included
            else "ODbL-1.0 for OSM-derived database content; the composite package also retains Overture per-source licenses and the applicable City of St. Louis dataset terms."
        ),
        "reason": (
            "This package links Overture Places records and explicit OSM building/POI tags to "
            "Microsoft building identities. No Assessor parcel-use, parcel geometry, or zoning "
            "records are ingested in this build."
            if not assessor_included
            else "This semantic association database also contains Assessor-derived parcel-use/zoning evidence; applicable City dataset terms are retained separately."
        ),
        "additional_terms": additional_terms,
        "source_licenses": source_licenses,
    }


def compile_business_semantics(
    source_root: Path,
    places_root: Path,
    output: Path,
    review_radius_m: float = REVIEW_RADIUS_M,
    parcel_uses_root: Path | None = None,
    parcel_polygons_root: Path | None = None,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    if not math.isfinite(review_radius_m) or not 0 <= review_radius_m <= 50:
        raise BusinessSemanticError("review radius must be between 0 and 50 metres")
    if generated_at_utc is not None:
        try:
            parsed_generated_at = datetime.fromisoformat(generated_at_utc.replace("Z", "+00:00"))
        except ValueError as error:
            raise BusinessSemanticError("generated_at_utc must be an ISO-8601 timestamp") from error
        if parsed_generated_at.tzinfo is None:
            raise BusinessSemanticError("generated_at_utc must include a timezone")
        generated_at_utc = parsed_generated_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    places, places_manifest = _load_places(places_root)
    tiles, index, source_info = _load_buildings(source_root)
    transformer: Transformer = source_info["transformer"]
    anchor = source_info["anchor"]
    osm_features_by_source, osm_address_points = _load_osm_building_tags(source_root / "source" / "osm" / "features.geojsonl.gz")
    parcel_manifest = None
    parcel_polygon_manifest = None
    parcel_by_base: dict[str, list[dict[str, Any]]] = defaultdict(list)
    parcel_by_handle: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if parcel_uses_root is not None:
        parcel_rows, parcel_manifest = _load_parcel_uses(parcel_uses_root)
        for row in parcel_rows:
            base_hash = row.get("address_base_key_sha256")
            if base_hash:
                parcel_by_base[base_hash].append(row)
            handle = str(row.get("handle") or "").strip()
            if handle:
                parcel_by_handle[handle].append(row)
    parcel_handles: list[str] = []
    parcel_geometries: list[Any] = []
    parcel_tree: STRtree | None = None
    if parcel_polygons_root is not None:
        parcel_handles, parcel_geometries, parcel_polygon_manifest = _load_parcel_polygons(parcel_polygons_root)
        parcel_tree = STRtree(parcel_geometries)

    buildings: list[dict[str, Any]] = []
    geometries: list[Any] = []
    tile_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    tile_meta: dict[str, dict[str, Any]] = {}
    invalid_geometry_count = 0
    for tile in tiles:
        tile_root = source_root / "citywide-building-tiles"
        geometry_path = tile_root / tile["geometry_asset"]["file"]
        semantic_path = tile_root / tile["semantic_asset"]["file"]
        for path, asset in ((geometry_path, tile["geometry_asset"]), (semantic_path, tile["semantic_asset"])):
            if not path.is_file() or path.stat().st_size != asset["bytes"] or sha256_file(path) != asset["sha256"]:
                raise BusinessSemanticError(f"Building tile asset failed integrity validation: {path}")
        geometry_payload = json.loads(gzip.decompress(geometry_path.read_bytes()))
        semantic_payload = json.loads(gzip.decompress(semantic_path.read_bytes()))
        semantic_by_id = {
            row["microsoft_feature_id"]: row
            for row in semantic_payload.get("features", [])
        }
        if geometry_payload.get("feature_count") != tile["feature_count"] or len(semantic_by_id) != tile["feature_count"]:
            raise BusinessSemanticError(f"Building tile feature count mismatch: {tile['tile_id']}")
        tile_meta[tile["tile_id"]] = {
            "tile_id": tile["tile_id"],
            "tile_x": tile["tile_x"],
            "tile_y": tile["tile_y"],
            "bounds_local_m": tile["bounds_local_m"],
        }
        for feature in geometry_payload["features"]:
            if feature.get("boundary_relation") not in ("inside", "crosses"):
                continue
            feature_id = feature.get("id")
            semantic = semantic_by_id.get(feature_id)
            if not semantic:
                raise BusinessSemanticError(f"Missing semantic row for building {feature_id}")
            geometry = shape(feature["geometry"])
            if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in ("Polygon", "MultiPolygon"):
                invalid_geometry_count += 1
                continue
            osm_match = semantic.get("osm_building_semantic_match") or {}
            osm_source_id = osm_match.get("osm_source_feature_id")
            osm_feature = osm_features_by_source.get(osm_source_id, {}) if osm_source_id else {}
            tags = osm_feature.get("tags", {})
            record = {
                "id": feature_id,
                "tile_id": tile["tile_id"],
                "boundary_relation": feature["boundary_relation"],
                "semantic_class": semantic.get("semantic_class", "unknown"),
                "residential_landuse_context": bool(semantic.get("residential_landuse_context")),
                "height_m": feature.get("height", {}).get("metres"),
                "osm_source_feature_id": osm_source_id,
                "osm_tags": tags,
                "_osm_address_base_key_sha256": osm_feature.get("address_base_key_sha256"),
                "_osm_address_unit_key_sha256": osm_feature.get("address_unit_key_sha256"),
                "places": [],
                "parcel_use_records": [],
            }
            buildings.append(record)
            geometries.append(geometry)
    if not buildings:
        raise BusinessSemanticError("No city building footprints were loaded")
    address_hash_buildings: dict[str, list[int]] = defaultdict(list)
    for building_index, building in enumerate(buildings):
        base_hash = building.get("_osm_address_base_key_sha256")
        if base_hash:
            address_hash_buildings[base_hash].append(building_index)
    ambiguous_building_address_hash_count = 0
    address_candidates: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for base_hash, building_indices in address_hash_buildings.items():
        if len(building_indices) != 1:
            ambiguous_building_address_hash_count += 1
        for building_index in building_indices:
            address_candidates[base_hash].append({
                "building_index": building_index,
                "unit_hash": buildings[building_index].get("_osm_address_unit_key_sha256"),
                "source": "osm_building_address_hash",
            })
        if parcel_by_base and len(building_indices) == 1:
            building = buildings[building_indices[0]]
            parcel_records = _parcel_matches_for_address(
                parcel_by_base, base_hash, building.get("_osm_address_unit_key_sha256")
            )
            for parcel_record in parcel_records:
                parcel_record["_match_source"] = "osm_building_address_hash"
            building["parcel_use_records"].extend(parcel_records)

    parcel_polygon_match_counts: Counter[str] = Counter()
    if parcel_tree is not None:
        for building_index, building in enumerate(buildings):
            association = _associate_building_to_parcels(
                geometries[building_index], parcel_tree, parcel_geometries,
            )
            if association["method"] == "parcel_polygon_intersection":
                selected_handles = [parcel_handles[index] for index in association["parcel_indices"]]
                building["parcel_polygon_association"] = {
                    "method": association["method"],
                    "confidence": association["confidence"],
                    "coverage": round(association["coverage"], 4),
                    "parcel_count": len(selected_handles),
                }
                parcel_polygon_match_counts["buildings_with_parcel_polygon"] += 1
                if len(selected_handles) > 1:
                    parcel_polygon_match_counts["buildings_with_multi_parcel_polygon"] += 1
                for handle in selected_handles:
                    for parcel_record in parcel_by_handle.get(handle, []):
                        building["parcel_use_records"].append({
                            **parcel_record,
                            "_match_method": "parcel_polygon_coverage",
                            "_match_source": "city_assessor_parcel_polygon",
                            "_match_confidence": association["confidence"],
                        })
                        parcel_polygon_match_counts["spatially_associated_parcel_use_records"] += 1
            elif association["method"].startswith("ambiguous") or association["method"].startswith("partial"):
                parcel_polygon_match_counts["ambiguous_or_partial_building_parcel_matches"] += 1
            else:
                parcel_polygon_match_counts["buildings_without_parcel_polygon_match"] += 1

    tree = STRtree(geometries)
    osm_point_counts: Counter[str] = Counter()
    osm_poi_point_counts: Counter[str] = Counter()
    osm_place_building_assignments: dict[str, int] = {}
    osm_address_point_count = sum(1 for row in osm_address_points if row.get("address_base_key_sha256"))
    for address_feature in osm_address_points:
        geometry = shape(address_feature["geometry"])
        points = list(geometry.geoms) if geometry.geom_type == "MultiPoint" else [geometry]
        for source_point in points:
            if source_point.geom_type != "Point":
                continue
            east, north = transformer.transform(source_point.x, source_point.y, errcheck=True)
            local_point = Point(east - anchor[0], north - anchor[1])
            association = _associate_point(local_point, tree, geometries, 0.0)
            if association["method"] == "point_inside_footprint":
                building_index = association["building_index"]
                base_hash = address_feature.get("address_base_key_sha256")
                unit_hash = address_feature.get("address_unit_key_sha256")
                if base_hash:
                    address_candidates[base_hash].append({
                        "building_index": building_index,
                        "unit_hash": unit_hash,
                        "source": "osm_address_point_hash",
                    })
                    parcel_records = _parcel_matches_for_address(parcel_by_base, base_hash, unit_hash)
                    for parcel_record in parcel_records:
                        parcel_record["_match_source"] = "osm_address_point_hash"
                    buildings[building_index]["parcel_use_records"].extend(parcel_records)
                osm_point_counts["points_inside_buildings"] += 1
                category = address_feature.get("game_category")
                if category:
                    register_osm_place_building_assignment(
                        osm_place_building_assignments,
                        address_feature["source_feature_id"],
                        building_index,
                    )
                    materialized = append_osm_place_if_unique(
                        buildings[building_index], address_feature, category
                    )
                    osm_poi_point_counts["categorized_points_inside_buildings"] += 1
                    if materialized:
                        osm_poi_point_counts["materialized_places_inside_buildings"] += 1
                    else:
                        osm_poi_point_counts["deduplicated_source_feature_points_inside_buildings"] += 1
            elif association["method"] == "ambiguous_multiple_footprints":
                osm_point_counts["ambiguous_points"] += 1
            else:
                osm_point_counts["points_outside_buildings"] += 1

    unassigned: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    assignment_counts: Counter[str] = Counter()
    for place in places:
        coordinates = place.get("coordinates")
        if not isinstance(coordinates, list) or len(coordinates) != 2:
            unassigned.append({"id": place.get("id"), "reason": "invalid_coordinates"})
            continue
        lon, lat = float(coordinates[0]), float(coordinates[1])
        easting, northing = transformer.transform(lon, lat, errcheck=True)
        point = Point(easting - anchor[0], northing - anchor[1])
        association = _associate_point(point, tree, geometries, review_radius_m)
        if association["method"] == "point_inside_footprint":
            index = association["building_index"]
            business = {
                "place_id": place["id"],
                "name": place.get("name"),
                "brand": place.get("brand"),
                "basic_category": place.get("basic_category"),
                "taxonomy": place.get("taxonomy"),
                "game_category": game_category_for_place(place),
                "operating_status": place.get("operating_status", "unknown"),
                "confidence": place.get("confidence"),
                "sources": place.get("sources", []),
                "source_type": "overture",
                "association_method": association["method"],
                "association_confidence": association["confidence"],
            }
            buildings[index]["places"].append(business)
            buildings[index]["parcel_use_records"].extend(
                _place_parcel_use_records(place, parcel_by_base)
            )
            assignment_counts["directly_assigned_places"] += 1
        elif association["method"] == "ambiguous_multiple_footprints":
            ambiguous.append({
                "place_id": place.get("id"),
                "name": place.get("name"),
                "basic_category": place.get("basic_category"),
                "building_ids": [buildings[i]["id"] for i in association["building_indices"]],
                "reason": "point_falls_inside_multiple_buildings",
            })
            assignment_counts["ambiguous_places"] += 1
        else:
            address_association = _resolve_place_address(place, address_candidates)
            if address_association.get("building_index") is not None:
                index = address_association["building_index"]
                business = {
                    "place_id": place["id"],
                    "name": place.get("name"),
                    "brand": place.get("brand"),
                    "basic_category": place.get("basic_category"),
                    "taxonomy": place.get("taxonomy"),
                    "game_category": game_category_for_place(place),
                    "operating_status": place.get("operating_status", "unknown"),
                    "confidence": place.get("confidence"),
                    "sources": place.get("sources", []),
                    "source_type": "overture",
                    "association_method": address_association["method"],
                    "association_confidence": address_association["confidence"],
                    "association_sources": address_association.get("sources", []),
                }
                buildings[index]["places"].append(business)
                buildings[index]["parcel_use_records"].extend(
                    _place_parcel_use_records(place, parcel_by_base)
                )
                assignment_counts["address_assigned_places"] += 1
            elif address_association["method"].startswith("ambiguous"):
                ambiguous.append({
                    "place_id": place.get("id"),
                    "name": place.get("name"),
                    "basic_category": place.get("basic_category"),
                    "building_ids": [
                        buildings[i]["id"] for i in address_association.get("building_indices", [])
                    ],
                    "reason": address_association["method"],
                })
                assignment_counts["ambiguous_address_places"] += 1
            else:
                row = {
                    "place_id": place.get("id"),
                    "name": place.get("name"),
                    "basic_category": place.get("basic_category"),
                    "operating_status": place.get("operating_status"),
                    "association_method": association["method"],
                    "address_association_method": address_association["method"],
                }
                if association.get("nearest_building_index") is not None:
                    row["nearest_building_id"] = buildings[association["nearest_building_index"]]["id"]
                    row["nearest_distance_m"] = round(association["distance_m"], 3)
                    row["second_nearest_distance_m"] = (
                        round(association["second_nearest_distance_m"], 3)
                        if association["second_nearest_distance_m"] is not None else None
                    )
                unassigned.append(row)
                assignment_counts["unassigned_places"] += 1

    building_category_counts: Counter[str] = Counter()
    semantic_class_counts: Counter[str] = Counter()
    buildings_with_places = 0
    multi_place_buildings = 0
    buildings_with_categorized_places = 0
    buildings_with_osm_classifiable_tags = 0
    buildings_with_assessor_use = 0
    buildings_with_assessor_business_category = 0
    buildings_with_zoning = 0
    zoning_building_counts: Counter[str] = Counter()
    city_feature_count = len(buildings)
    for building in buildings:
        places_for_building = sorted(building["places"], key=lambda row: row["place_id"])
        parcel_use = summarize_parcel_use(building.pop("parcel_use_records", []))
        building.pop("_osm_address_base_key_sha256", None)
        building.pop("_osm_address_unit_key_sha256", None)
        if parcel_use:
            if parcel_use["game_categories"]:
                buildings_with_assessor_use += 1
                if any(category != "residential" for category in parcel_use["game_categories"]):
                    buildings_with_assessor_business_category += 1
            if parcel_use.get("zoning_districts"):
                buildings_with_zoning += 1
            building_zoning_categories = set(parcel_use.get("zoning_categories", []))
            for zoning_category in building_zoning_categories:
                zoning_building_counts[zoning_category] += 1
            if len(building_zoning_categories) > 1:
                zoning_building_counts["mixed_zoning"] += 1
            if len(parcel_use.get("zoning_districts", [])) > 1:
                zoning_building_counts["multiple_zoning_districts"] += 1
            building["parcel_use"] = parcel_use
        summary = summarize_building(building["semantic_class"], places_for_building, building["osm_tags"], parcel_use)
        building.update(summary)
        if places_for_building:
            buildings_with_places += 1
        if len(places_for_building) > 1:
            multi_place_buildings += 1
        if summary["occupant_count"] > 0:
            buildings_with_categorized_places += 1
        if summary["osm_game_category"]:
            buildings_with_osm_classifiable_tags += 1
        semantic_class_counts[building["semantic_class"]] += 1
        building_category_counts[summary["primary_game_category"]] += 1
        tile_rows[building["tile_id"]].append({
            key: value for key, value in building.items() if key != "tile_id"
        })

    output.mkdir(parents=True, exist_ok=True)
    tile_entries = []
    for tile_id in sorted(tile_rows):
        meta = tile_meta[tile_id]
        features = sorted(tile_rows[tile_id], key=lambda row: row["id"])
        name = f"business_{meta['tile_x']}_{meta['tile_y']}.json.gz"
        asset = _write_gzip_json(output / "tiles" / name, {
            "type": "STLCitywideBusinessSemanticTile",
            "schema_version": SCHEMA_VERSION,
            "tile_id": tile_id,
            "feature_count": len(features),
            "features": features,
        })
        tile_entries.append({
            **meta,
            "feature_count": len(features),
            "asset": {**asset, "file": f"tiles/{name}"},
        })

    unassigned_asset = _write_gzip_jsonl(output / "unassigned-places.jsonl.gz", sorted(unassigned, key=lambda row: str(row.get("place_id") or "")))
    ambiguous_asset = _write_gzip_jsonl(output / "ambiguous-places.jsonl.gz", sorted(ambiguous, key=lambda row: str(row.get("place_id") or "")))
    license_assets: dict[str, dict[str, Any]] = {}
    places_license_assets = places_manifest.get("assets", {}).get("licenses", {})
    if places_license_assets:
        for item in places_license_assets.values():
            source_path = places_root / item["file"]
            if not source_path.is_file() or sha256_file(source_path) != item["sha256"]:
                raise BusinessSemanticError(f"Third-party license asset failed validation: {source_path}")
            destination = output / item["file"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_path, destination)
            license_assets[item["file"]] = {
                "file": item["file"], "bytes": item["bytes"], "sha256": item["sha256"],
            }

    manifest = {
        "type": "STLCitywideBusinessSemanticIndex",
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).isoformat(),
        "coordinate_reference": {
            "projected": PROJECT_CRS,
            "units": "metres",
            "axis_order": ["east", "north"],
            "preview_anchor_projected_m": anchor,
            "place_transform": transformer.description,
            "place_transform_accuracy_m": transformer.accuracy,
        },
        "source": {
            "places_provider": "Overture Maps Foundation",
            "places_release": places_manifest["source"]["release"],
            "places_manifest_sha256": sha256_file(places_root / "manifest.json"),
            "building_tile_manifest_sha256": source_info["manifest_sha256"],
            "building_tile_index_sha256": source_info["index_sha256"],
            "osm_manifest_sha256": source_info["osm_manifest_sha256"],
            "osm_attribution": "© OpenStreetMap contributors",
            "overture_attribution": "© Overture Maps Foundation; see per-record source licenses and notices.",
            "microsoft_attribution": "Microsoft Global ML Building Footprints; Bing Maps imagery contributors",
            **({
                "assessor_parcel_manifest_sha256": sha256_file(parcel_uses_root / "manifest.json") if parcel_uses_root else None,
                "assessor_parcel_polygon_manifest_sha256": sha256_file(parcel_polygons_root / "manifest.json") if parcel_polygons_root else None,
                "assessor_parcel_polygon_dataset_url": parcel_polygon_manifest["source"]["dataset_url"] if parcel_polygon_manifest else None,
                "assessor_parcel_polygon_service_url": parcel_polygon_manifest["source"]["service_url"] if parcel_polygon_manifest else None,
                "assessor_parcel_polygon_transform": parcel_polygon_manifest["coordinate_reference"] if parcel_polygon_manifest else None,
                "assessor_dataset_url": parcel_manifest["source"]["dataset_url"] if parcel_manifest else None,
                "assessor_terms_url": parcel_manifest["source"]["terms_url"] if parcel_manifest else None,
                "assessor_attribution": "City of St. Louis Assessor Office; see the City public-dataset terms.",
                "zoning_attribution": "City of St. Louis Assessor Office and Planning & Urban Design Agency; Land Records DBF, zoning fields ZONING1-ZONING3.",
            } if parcel_manifest or parcel_polygon_manifest else {}),
        },
        "license": _business_license_metadata(parcel_manifest is not None, parcel_polygon_manifest is not None),
        "association_policy": {
            "automatic": "A place point is assigned only when exactly one city building footprint contains it.",
            "review_radius_m": review_radius_m,
            "nearby_policy": "Nearest footprints are review-only; no distance-only automatic assignments.",
            "multi_tenant": "Multiple distinct place records may be assigned to one building.",
            "assessor_use": (
                "Not included; this package uses Overture Places and explicit OSM evidence only."
                if not (parcel_manifest or parcel_polygon_manifest)
                else "Assessor parcel-use and zoning records join to building footprints by verified parcel-polygon intersection (at least 85% footprint coverage, or a high-coverage multi-parcel union); exact normalized address hashes remain as an independent association and fallback. Raw addresses and owner fields are not retained."
            ),
        },
        "summary": {
            "city_building_count": city_feature_count,
            "buildings_with_any_place": buildings_with_places,
            "buildings_with_categorized_places": buildings_with_categorized_places,
            "multi_place_buildings": multi_place_buildings,
            "buildings_with_osm_classifiable_tags": buildings_with_osm_classifiable_tags,
            "buildings_with_assessor_use": buildings_with_assessor_use,
            "buildings_with_assessor_business_category": buildings_with_assessor_business_category,
            "buildings_with_zoning": buildings_with_zoning,
            "buildings_with_residential_zoning": zoning_building_counts["residential_zoning"],
            "buildings_with_commercial_zoning": zoning_building_counts["commercial_zoning"],
            "buildings_with_industrial_zoning": zoning_building_counts["industrial_zoning"],
            "buildings_with_unrestricted_zoning": zoning_building_counts["unrestricted_zoning"],
            "buildings_with_special_district_zoning": zoning_building_counts["special_district_zoning"],
            "buildings_with_not_zoned_designation": zoning_building_counts["not_zoned"],
            "buildings_with_unknown_zoning_code": zoning_building_counts["unknown_zoning"],
            "buildings_with_mixed_zoning_categories": zoning_building_counts["mixed_zoning"],
            "buildings_with_multiple_zoning_districts": zoning_building_counts["multiple_zoning_districts"],
            "buildings_without_zoning_record": city_feature_count - buildings_with_zoning,
            "parcel_polygon_source_feature_count": parcel_polygon_manifest["summary"]["source_parcel_polygon_count"] if parcel_polygon_manifest else 0,
            "parcel_polygon_count": len(parcel_handles),
            "parcel_polygon_duplicate_handle_feature_count": parcel_polygon_manifest["summary"]["duplicate_handle_feature_count"] if parcel_polygon_manifest else 0,
            "parcel_polygon_maximum_features_per_handle": parcel_polygon_manifest["summary"]["maximum_features_per_handle"] if parcel_polygon_manifest else 0,
            **dict(parcel_polygon_match_counts),
            "ambiguous_building_address_hash_count": ambiguous_building_address_hash_count,
            "osm_address_point_count": osm_address_point_count,
            "osm_point_feature_count": len(osm_address_points),
            "osm_point_inside_building_count": osm_point_counts["points_inside_buildings"],
            "osm_point_ambiguous_count": osm_point_counts["ambiguous_points"],
            "osm_point_outside_building_count": osm_point_counts["points_outside_buildings"],
            "osm_poi_categorized_inside_building_count": osm_poi_point_counts["categorized_points_inside_buildings"],
            "osm_poi_materialized_place_count": osm_poi_point_counts["materialized_places_inside_buildings"],
            "osm_poi_deduplicated_source_feature_count": osm_poi_point_counts["deduplicated_source_feature_points_inside_buildings"],
            "invalid_building_geometry_count": invalid_geometry_count,
            "place_count": len(places),
            **dict(assignment_counts),
            "ambiguous_place_count": len(ambiguous),
            "ambiguous_spatial_place_count": assignment_counts["ambiguous_places"],
            "ambiguous_address_place_count": assignment_counts["ambiguous_address_places"],
            "building_primary_category_counts": dict(sorted(building_category_counts.items())),
            "building_semantic_class_counts": dict(sorted(semantic_class_counts.items())),
            "tile_count": len(tile_entries),
        },
        "assets": {
            "tiles": tile_entries,
            "unassigned_places": unassigned_asset,
            "ambiguous_places": ambiguous_asset,
            "licenses": license_assets,
        },
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    index = {
        "type": manifest["type"],
        "schema_version": SCHEMA_VERSION,
        "coordinate_reference": manifest["coordinate_reference"],
        "license": manifest["license"],
        "summary": manifest["summary"],
        "tiles": tile_entries,
    }
    index_bytes = (json.dumps(index, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    (output / "business-tile-index.json").write_bytes(index_bytes)
    manifest["index_sha256"] = sha256_bytes(index_bytes)
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--places-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--parcel-uses-root", type=Path)
    parser.add_argument("--parcel-polygons-root", type=Path)
    parser.add_argument("--generated-at-utc")
    parser.add_argument("--review-radius-m", type=float, default=REVIEW_RADIUS_M)
    args = parser.parse_args()
    manifest = compile_business_semantics(
        args.source_root, args.places_root, args.output, args.review_radius_m,
        args.parcel_uses_root, args.parcel_polygons_root, args.generated_at_utc,
    )
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
