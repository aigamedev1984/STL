#!/usr/bin/env python3
"""Compare matched OSM and Overture building polygon geometry in metres.

This is a research-only QA tool. It downloads raw OSM geometry from Overpass,
reads a pinned Overture release, matches features by OSM source record IDs,
projects both sources to EPSG:6344, and reports geometry metrics. It does not
declare either source to be authoritative ground truth.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .compare_osm_overture_buildings import (
        build_overpass_query,
        fetch_overpass,
        parse_osm_record_id,
    )
    from .inspect_overture_buildings import (
        AOI,
        OVERTURE_RELEASE,
        OVERTURE_SCHEMA_VERSION,
        query_feature_type,
    )
else:
    from compare_osm_overture_buildings import (
        build_overpass_query,
        fetch_overpass,
        parse_osm_record_id,
    )
    from inspect_overture_buildings import (
        AOI,
        OVERTURE_RELEASE,
        OVERTURE_SCHEMA_VERSION,
        query_feature_type,
    )


def _polygonal(geometry):
    from shapely import make_valid
    from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
    from shapely.ops import unary_union

    if geometry is None or geometry.is_empty:
        return None
    if not geometry.is_valid:
        geometry = make_valid(geometry)

    if isinstance(geometry, Polygon):
        polygons = [geometry]
    elif isinstance(geometry, MultiPolygon):
        polygons = list(geometry.geoms)
    elif isinstance(geometry, GeometryCollection):
        polygons = []
        for item in geometry.geoms:
            polygon = _polygonal(item)
            if polygon is not None:
                if polygon.geom_type == "Polygon":
                    polygons.append(polygon)
                elif polygon.geom_type == "MultiPolygon":
                    polygons.extend(polygon.geoms)
    else:
        polygons = []

    if not polygons:
        return None
    result = unary_union(polygons)
    if not result.is_valid:
        result = make_valid(result)
        if result.geom_type == "GeometryCollection":
            return _polygonal(result)
    return result if result.geom_type in ("Polygon", "MultiPolygon") and not result.is_empty else None


def osm_element_geometry(element: dict):
    """Build a WGS84 polygon from an OSM way or multipolygon relation."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import polygonize, unary_union

    if element.get("type") == "way":
        points = element.get("geometry") or []
        coordinates = [(point["lon"], point["lat"]) for point in points if "lon" in point and "lat" in point]
        if len(coordinates) < 4 or coordinates[0] != coordinates[-1]:
            return None
        return Polygon(coordinates)

    if element.get("type") != "relation":
        return None

    outer_lines = []
    inner_lines = []
    for member in element.get("members") or []:
        if member.get("type") != "way":
            continue
        points = member.get("geometry") or []
        coordinates = [(point["lon"], point["lat"]) for point in points if "lon" in point and "lat" in point]
        if len(coordinates) < 2:
            continue
        line = LineString(coordinates)
        if member.get("role") == "inner":
            inner_lines.append(line)
        elif member.get("role") in ("outer", ""):
            outer_lines.append(line)

    if not outer_lines:
        return None
    outer_polygons = list(polygonize(unary_union(outer_lines)))
    if not outer_polygons:
        return None
    result = unary_union(outer_polygons)
    if inner_lines:
        inner_polygons = list(polygonize(unary_union(inner_lines)))
        if inner_polygons:
            result = result.difference(unary_union(inner_polygons))
    return result


def overture_record_geometry(record: dict):
    from shapely import from_wkb
    from shapely.geometry import shape

    value = record.get("geometry")
    if value is None:
        return None
    if hasattr(value, "geom_type"):
        return value
    if isinstance(value, dict):
        return shape(value)
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, bytearray):
        value = bytes(value)
    if isinstance(value, bytes):
        return from_wkb(value)
    raise TypeError("Unsupported Overture geometry representation: {}".format(type(value).__name__))


def _project_polygon(geometry, transformer):
    from shapely import transform as transform_geometry

    if geometry is None:
        return None, False
    original_valid = bool(geometry.is_valid)
    polygon = _polygonal(geometry)
    if polygon is None:
        return None, original_valid
    projected = transform_geometry(polygon, transformer.transform, interleaved=False)
    return _polygonal(projected), original_valid


def compare_polygon_geometries(osm_geometry, overture_geometry, transformer=None) -> dict | None:
    from pyproj import Transformer

    if transformer is None:
        transformer = Transformer.from_crs("EPSG:4326", "EPSG:6344", always_xy=True)

    osm_projected, osm_valid = _project_polygon(osm_geometry, transformer)
    overture_projected, overture_valid = _project_polygon(overture_geometry, transformer)
    if osm_projected is None or overture_projected is None:
        return None

    osm_area = float(osm_projected.area)
    overture_area = float(overture_projected.area)
    if osm_area <= 0 or overture_area <= 0:
        return None

    intersection_area = float(osm_projected.intersection(overture_projected).area)
    union_area = float(osm_projected.union(overture_projected).area)
    if union_area <= 0:
        return None

    iou = intersection_area / union_area
    signed_area_difference = 100.0 * (overture_area - osm_area) / osm_area
    centroid_offset = float(osm_projected.centroid.distance(overture_projected.centroid))
    hausdorff_distance = float(osm_projected.hausdorff_distance(overture_projected))
    values = (iou, signed_area_difference, centroid_offset, hausdorff_distance)
    if not all(math.isfinite(value) for value in values):
        return None

    return {
        "osmGeometryType": osm_geometry.geom_type,
        "overtureGeometryType": overture_geometry.geom_type,
        "osmGeometryValidBeforeRepair": osm_valid,
        "overtureGeometryValidBeforeRepair": overture_valid,
        "osmAreaSquareMeters": round(osm_area, 3),
        "overtureAreaSquareMeters": round(overture_area, 3),
        "intersectionAreaSquareMeters": round(intersection_area, 3),
        "osmAreaCoveredPercent": round(100.0 * intersection_area / osm_area, 3),
        "overtureAreaCoveredPercent": round(100.0 * intersection_area / overture_area, 3),
        "intersectionOverUnion": round(iou, 6),
        "signedAreaDifferencePercent": round(signed_area_difference, 3),
        "absoluteAreaDifferencePercent": round(abs(signed_area_difference), 3),
        "centroidOffsetMeters": round(centroid_offset, 3),
        "hausdorffDistanceMeters": round(hausdorff_distance, 3),
    }


def numeric_summary(values: list[float]) -> dict | None:
    clean = sorted(float(value) for value in values if math.isfinite(float(value)))
    if not clean:
        return None

    def percentile(fraction: float) -> float:
        position = (len(clean) - 1) * fraction
        lower = math.floor(position)
        upper = math.ceil(position)
        if lower == upper:
            return clean[lower]
        return clean[lower] + (clean[upper] - clean[lower]) * (position - lower)

    return {
        "count": len(clean),
        "minimum": round(clean[0], 6),
        "median": round(statistics.median(clean), 6),
        "p90": round(percentile(0.90), 6),
        "p95": round(percentile(0.95), 6),
        "maximum": round(clean[-1], 6),
    }


def _object_key(parsed: tuple[str, int, int | None]) -> str:
    object_type, object_id, _ = parsed
    return "{}:{}".format("way" if object_type == "w" else "relation", object_id)


def compare_feature_type(
    records: list[dict],
    osm_elements: list[dict],
    feature_type: str,
    transformer=None,
    related_records: list[dict] | None = None,
) -> dict:
    from pyproj import Transformer

    if transformer is None:
        transformer = Transformer.from_crs("EPSG:4326", "EPSG:6344", always_xy=True)

    raw_elements = {}
    raw_keys = set()
    raw_type_key = "building" if feature_type == "building" else "building:part"
    for element in osm_elements:
        if element.get("type") not in ("way", "relation") or not isinstance(element.get("id"), int):
            continue
        tags = element.get("tags") or {}
        if raw_type_key not in tags:
            continue
        key = "{}:{}".format(element["type"], element["id"])
        raw_elements[key] = element
        raw_keys.add(key)

    source_pairs = []
    source_keys = set()
    features_with_osm_source = set()
    for record in records:
        for source in record.get("sources") or []:
            if source.get("dataset") != "OpenStreetMap":
                continue
            parsed = parse_osm_record_id(source.get("record_id"))
            if parsed is None or parsed[0] not in ("w", "r"):
                continue
            key = _object_key(parsed)
            source_pairs.append({
                "featureId": record.get("id"),
                "recordId": source.get("record_id"),
                "objectKey": key,
                "sourceVersion": parsed[2],
                "record": record,
            })
            source_keys.add(key)
            features_with_osm_source.add(record.get("id"))

    osm_geometry_cache = {}
    audit = []
    ious = []
    area_differences = []
    centroid_offsets = []
    hausdorff_distances = []
    iou_bands = Counter()
    invalid_osm_count = 0
    invalid_overture_count = 0
    missing_osm_geometry_count = 0
    missing_overture_geometry_count = 0
    current_version_mismatches = 0

    for item in source_pairs:
        element = raw_elements.get(item["objectKey"])
        if element is None:
            audit.append({
                "featureId": item["featureId"],
                "osmObject": item["objectKey"],
                "sourceRecordId": item["recordId"],
                "status": "source_object_not_found_in_current_osm",
            })
            continue

        if item["objectKey"] not in osm_geometry_cache:
            osm_geometry_cache[item["objectKey"]] = osm_element_geometry(element)
        osm_geometry = osm_geometry_cache[item["objectKey"]]
        try:
            overture_geometry = overture_record_geometry(item["record"])
        except (TypeError, ValueError):
            overture_geometry = None

        if osm_geometry is None:
            missing_osm_geometry_count += 1
            audit.append({
                "featureId": item["featureId"],
                "osmObject": item["objectKey"],
                "sourceRecordId": item["recordId"],
                "status": "osm_geometry_unavailable_or_unbuildable",
            })
            continue
        if overture_geometry is None:
            missing_overture_geometry_count += 1
            audit.append({
                "featureId": item["featureId"],
                "osmObject": item["objectKey"],
                "sourceRecordId": item["recordId"],
                "status": "overture_geometry_missing_or_unreadable",
            })
            continue

        metrics = compare_polygon_geometries(osm_geometry, overture_geometry, transformer)
        if metrics is None:
            audit.append({
                "featureId": item["featureId"],
                "osmObject": item["objectKey"],
                "sourceRecordId": item["recordId"],
                "status": "non_polygonal_or_zero_area_geometry",
            })
            continue

        if not metrics["osmGeometryValidBeforeRepair"]:
            invalid_osm_count += 1
        if not metrics["overtureGeometryValidBeforeRepair"]:
            invalid_overture_count += 1
        current_version = element.get("version")
        if item["sourceVersion"] is not None and current_version is not None and item["sourceVersion"] != current_version:
            current_version_mismatches += 1

        iou = metrics["intersectionOverUnion"]
        if iou >= 0.98:
            iou_bands["at_least_0_98"] += 1
        elif iou >= 0.90:
            iou_bands["0_90_to_0_98"] += 1
        elif iou >= 0.75:
            iou_bands["0_75_to_0_90"] += 1
        else:
            iou_bands["below_0_75"] += 1

        ious.append(iou)
        area_differences.append(metrics["absoluteAreaDifferencePercent"])
        centroid_offsets.append(metrics["centroidOffsetMeters"])
        hausdorff_distances.append(metrics["hausdorffDistanceMeters"])
        audit.append({
            "featureId": item["featureId"],
            "osmObject": item["objectKey"],
            "sourceRecordId": item["recordId"],
            "sourceVersion": item["sourceVersion"],
            "currentOsmVersion": current_version,
            "status": "compared",
            **metrics,
        })

    unmatched_audit = []
    for object_key in sorted(raw_keys - source_keys):
        element = raw_elements[object_key]
        raw_geometry = osm_element_geometry(element)
        item = {
            "osmObject": object_key,
            "currentOsmVersion": element.get("version"),
            "tags": dict(sorted((element.get("tags") or {}).items())),
            "status": "geometry_unavailable_or_unbuildable",
        }
        if raw_geometry is not None:
            projected_raw, raw_valid = _project_polygon(raw_geometry, transformer)
            if projected_raw is not None and projected_raw.area > 0:
                item.update({
                    "status": "geometry_audited",
                    "geometryValidBeforeRepair": raw_valid,
                    "areaSquareMeters": round(float(projected_raw.area), 3),
                    "perimeterMeters": round(float(projected_raw.length), 3),
                    "centroidEpsg6344": {
                        "x": round(float(projected_raw.centroid.x), 3),
                        "y": round(float(projected_raw.centroid.y), 3),
                    },
                    "boundsEpsg6344": [round(float(value), 3) for value in projected_raw.bounds],
                })
                from shapely.ops import unary_union

                candidates = []
                candidate_geometries = []
                for record in records:
                    try:
                        candidate_raw = overture_record_geometry(record)
                    except (TypeError, ValueError):
                        candidate_raw = None
                    if candidate_raw is None:
                        continue
                    projected_candidate, _ = _project_polygon(candidate_raw, transformer)
                    if projected_candidate is not None and projected_candidate.area > 0:
                        candidate_geometries.append(projected_candidate)
                    metrics = compare_polygon_geometries(raw_geometry, candidate_raw, transformer)
                    if metrics is None:
                        continue
                    candidates.append({
                        "overtureFeatureId": record.get("id"),
                        "intersectionOverUnion": metrics["intersectionOverUnion"],
                        "rawOsmAreaCoveredPercent": metrics["osmAreaCoveredPercent"],
                        "overtureAreaCoveredPercent": metrics["overtureAreaCoveredPercent"],
                        "centroidOffsetMeters": metrics["centroidOffsetMeters"],
                        "hausdorffDistanceMeters": metrics["hausdorffDistanceMeters"],
                    })
                candidates.sort(
                    key=lambda candidate: (
                        candidate["intersectionOverUnion"],
                        candidate["rawOsmAreaCoveredPercent"],
                    ),
                    reverse=True,
                )
                item["bestOvertureGeometryCandidates"] = candidates[:3]
                if candidate_geometries:
                    candidate_union = unary_union(candidate_geometries)
                    item["overtureSameTypeUnionCoveragePercent"] = round(
                        100.0 * projected_raw.intersection(candidate_union).area / projected_raw.area, 3
                    )
                else:
                    item["overtureSameTypeUnionCoveragePercent"] = 0.0
                if related_records:
                    related_candidates = []
                    related_geometries = []
                    for related_record in related_records:
                        try:
                            related_geometry = overture_record_geometry(related_record)
                        except (TypeError, ValueError):
                            related_geometry = None
                        if related_geometry is None:
                            continue
                        projected_related, _ = _project_polygon(related_geometry, transformer)
                        if projected_related is not None and projected_related.area > 0:
                            related_geometries.append(projected_related)
                        related_metrics = compare_polygon_geometries(
                            raw_geometry, related_geometry, transformer
                        )
                        if related_metrics is None:
                            continue
                        related_candidates.append({
                            "overtureFeatureId": related_record.get("id"),
                            "intersectionOverUnion": related_metrics["intersectionOverUnion"],
                            "rawOsmAreaCoveredPercent": related_metrics["osmAreaCoveredPercent"],
                            "overtureAreaCoveredPercent": related_metrics["overtureAreaCoveredPercent"],
                            "centroidOffsetMeters": related_metrics["centroidOffsetMeters"],
                            "hausdorffDistanceMeters": related_metrics["hausdorffDistanceMeters"],
                        })
                    related_candidates.sort(
                        key=lambda candidate: (
                            candidate["rawOsmAreaCoveredPercent"],
                            candidate["intersectionOverUnion"],
                        ),
                        reverse=True,
                    )
                    item["relatedOvertureParentCandidates"] = related_candidates[:3]
                    if related_geometries:
                        related_union = unary_union(related_geometries)
                        item["relatedOvertureParentUnionCoveragePercent"] = round(
                            100.0 * projected_raw.intersection(related_union).area / projected_raw.area, 3
                        )
                    else:
                        item["relatedOvertureParentUnionCoveragePercent"] = 0.0
        unmatched_audit.append(item)

    audit.sort(key=lambda item: (item.get("osmObject", ""), item.get("featureId") or ""))
    return {
        "featureType": feature_type,
        "unmatchedRawOsmObjectAudit": unmatched_audit,
        "overtureFeatureCount": len(records),
        "featuresWithOpenStreetMapSource": len(features_with_osm_source),
        "uniqueOvertureOsmSourceObjectCount": len(source_keys),
        "rawOsmObjectCount": len(raw_keys),
        "matchedSourceObjectCount": len(source_keys & raw_keys),
        "rawOsmObjectsNotRepresentedInOvertureSource": sorted(raw_keys - source_keys),
        "overtureSourceObjectsNotFoundInCurrentOsm": sorted(source_keys - raw_keys),
        "geometryPairsCompared": len(ious),
        "missingOsmGeometryCount": missing_osm_geometry_count,
        "missingOvertureGeometryCount": missing_overture_geometry_count,
        "invalidOsmGeometryCountBeforeRepair": invalid_osm_count,
        "invalidOvertureGeometryCountBeforeRepair": invalid_overture_count,
        "sourceVersionMismatches": current_version_mismatches,
        "iouBands": dict(iou_bands),
        "intersectionOverUnion": numeric_summary(ious),
        "absoluteAreaDifferencePercent": numeric_summary(area_differences),
        "centroidOffsetMeters": numeric_summary(centroid_offsets),
        "hausdorffDistanceMeters": numeric_summary(hausdorff_distances),
        "featureAudit": audit,
    }


def inspect(release: str, bbox: tuple[float, float, float, float]) -> dict:
    building_records, _ = query_feature_type("building", release, bbox)
    part_records, _ = query_feature_type("building_part", release, bbox)
    osm_payload, endpoint = fetch_overpass(build_overpass_query(bbox, include_geometry=True))
    osm_elements = osm_payload["elements"]
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "OpenStreetMap via Overpass API and Overture Maps Foundation",
        "overtureRelease": release,
        "overtureSchemaVersion": OVERTURE_SCHEMA_VERSION if release == OVERTURE_RELEASE else None,
        "osmTimestamp": (osm_payload.get("osm3s") or {}).get("timestamp_osm_base"),
        "overpassEndpoint": endpoint,
        "horizontalComparisonCRS": "EPSG:6344 (NAD83(2011) / UTM zone 15N)",
        "aoiWgs84": {
            "west": bbox[0], "south": bbox[1], "east": bbox[2], "north": bbox[3]
        },
        "comparison": {
            "building": compare_feature_type(building_records, osm_elements, "building"),
            "buildingPart": compare_feature_type(
                part_records, osm_elements, "building_part", related_records=building_records
            ),
        },
        "method": {
            "geometry": "Overture WKB and OSM way/relation geometry are repaired to polygonal geometry when needed, transformed from WGS84 to EPSG:6344, then compared by intersection-over-union, relative area difference, centroid offset, and Hausdorff distance.",
            "relationHandling": "Multipolygon relation outer and inner member ways are polygonized separately; inner polygons are subtracted from outer polygons.",
            "limitations": "This is a geometry consistency comparison, not authoritative positional accuracy. OSM current geometry is compared with a pinned historical Overture release; source-version differences are reported. Overture geometry may be conflated or transformed, and no survey control is used.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default=OVERTURE_RELEASE)
    parser.add_argument("--output", default="artifacts/osm-overture-geometry-comparison.json")
    args = parser.parse_args()
    bbox = (AOI["west"], AOI["south"], AOI["east"], AOI["north"])
    report = inspect(args.release, bbox)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
        output.write("\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("OSM/Overture geometry report written to {}".format(output_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
