#!/usr/bin/env python3
"""Overlay current OSM and pinned Overture footprints on MSDIS orthophotos.

This is a research-only visual QA tool. It intentionally reports no positional
accuracy statistic: OSM coordinate accuracy is unquantified, the available
WGS84-to-NAD83 operation is metre-scale, the imagery has no downtown-local
checkpoint, and roof edges may be displaced from ground footprints.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PIL import Image, ImageDraw, ImageFont
from pyproj import CRS
from pyproj.transformer import TransformerGroup
from shapely import make_valid, transform as transform_geometry, wkb
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, box, shape

from scripts.research.compare_osm_overture_buildings import (
    fetch_overpass,
    parse_osm_record_id,
)
from scripts.research.compare_overture_osm_geometry import (
    _polygonal,
    osm_element_geometry,
)
from scripts.research.inspect_overture_buildings import (
    AOI,
    OVERTURE_RELEASE,
    OVERTURE_SCHEMA_VERSION,
)
from scripts.research.compare_osm_overture_buildings import build_overpass_query

SOURCE_CRS = "EPSG:4326"
IMAGE_CRS = "EPSG:26915"
OSM_COLOR = (0, 220, 255)
OVERTURE_COLOR = (255, 40, 190)
BACKGROUND_LABEL = (12, 18, 26, 220)


def load_world_file(path: Path) -> tuple[float, float, float, float, float, float]:
    values = [float(line.strip()) for line in path.read_text(encoding="ascii").splitlines() if line.strip()]
    if len(values) != 6 or not all(math.isfinite(value) for value in values):
        raise ValueError("World file must contain six finite numeric values.")
    a, d, b, e, c, f = values
    if abs(b) > 1e-12 or abs(d) > 1e-12 or a <= 0 or e >= 0:
        raise ValueError("Only north-up, unrotated EPSG:26915 world files are supported.")
    return a, d, b, e, c, f


def world_to_pixel(x: float, y: float, world: tuple[float, float, float, float, float, float]) -> tuple[float, float]:
    a, d, b, e, c, f = world
    if abs(b) > 1e-12 or abs(d) > 1e-12:
        raise ValueError("Rotated world files are not supported.")
    return (x - c) / a, (y - f) / e


def _iter_polygons(geometry):
    if geometry is None or geometry.is_empty:
        return
    if isinstance(geometry, Polygon):
        yield geometry
    elif isinstance(geometry, MultiPolygon):
        yield from geometry.geoms
    elif isinstance(geometry, GeometryCollection):
        for item in geometry.geoms:
            yield from _iter_polygons(item)


def _draw_ring(draw: ImageDraw.ImageDraw, coordinates, world, color, width, image_size) -> None:
    points = []
    image_width, image_height = image_size
    for x, y in coordinates:
        px, py = world_to_pixel(float(x), float(y), world)
        if -image_width <= px <= image_width * 2 and -image_height <= py <= image_height * 2:
            points.append((round(px), round(py)))
    if len(points) >= 2:
        draw.line(points, fill=color, width=width, joint="curve")


def draw_geometry(
    draw: ImageDraw.ImageDraw,
    geometry,
    sample_bounds,
    world,
    color,
    width,
    image_size,
) -> bool:
    if geometry is None or geometry.is_empty:
        return False
    polygon = _polygonal(geometry)
    if polygon is None:
        return False
    clipped = polygon.intersection(sample_bounds)
    if clipped.is_empty:
        return False
    for item in _iter_polygons(clipped):
        _draw_ring(draw, item.exterior.coords, world, color, width, image_size)
        for interior in item.interiors:
            _draw_ring(draw, interior.coords, world, color, max(1, width - 1), image_size)
    return True


def _source_osm_keys(record: dict) -> set[str]:
    keys = set()
    for source in record.get("sources") or []:
        if source.get("dataset") != "OpenStreetMap":
            continue
        parsed = parse_osm_record_id(source.get("record_id"))
        if parsed and parsed[0] in ("w", "r"):
            object_type = "way" if parsed[0] == "w" else "relation"
            keys.add("{}:{}".format(object_type, parsed[1]))
    return keys


def _load_sample(report_path: Path, image_path: Path, world_path: Path) -> dict:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("provider") != "MSDIS Missouri Statewide Aerial Imagery Collection":
        raise ValueError("Unexpected orthophoto provider in sample report.")
    export = report.get("export") or {}
    image = export.get("image") or {}
    if image.get("sha256") != _sha256_file(image_path):
        raise ValueError("Image checksum does not match the recorded export report.")
    georef = image.get("georeferencing") or {}
    if georef.get("spatialReference") != IMAGE_CRS:
        raise ValueError("Sample image is not explicitly georeferenced in EPSG:26915.")
    world = load_world_file(world_path)
    if georef.get("worldFileValues") is not None:
        recorded = [float(value) for value in georef["worldFileValues"]]
        if len(recorded) != 6 or any(abs(a - b) > 1e-9 for a, b in zip(world, recorded)):
            raise ValueError("World file values do not match the export report.")
    pixel_size = georef.get("pixelSizeMeters") or {}
    if abs(world[0] - float(pixel_size.get("x", 0))) > 1e-9:
        raise ValueError("World-file X pixel size does not match the export report.")
    if abs(abs(world[3]) - float(pixel_size.get("y", 0))) > 1e-9:
        raise ValueError("World-file Y pixel size does not match the export report.")
    bbox = report["coordinateTransformation"]["imageBbox"]
    if bbox.get("crs") != IMAGE_CRS:
        raise ValueError("Sample bbox CRS does not match the image CRS.")
    with Image.open(image_path) as source:
        image_width, image_height = source.size
    a, _, _, e, c, f = world
    image_extent = {
        "xmin": c - a / 2,
        "ymin": f + (image_height - 0.5) * e,
        "xmax": c + (image_width - 0.5) * a,
        "ymax": f - e / 2,
    }
    for key, value in image_extent.items():
        if abs(value - float(bbox[key])) > 0.02:
            raise ValueError("World-file image extent does not match the export report bbox.")
    bounds = box(bbox["xmin"], bbox["ymin"], bbox["xmax"], bbox["ymax"])
    return {
        "report": report,
        "imagePath": image_path,
        "worldPath": world_path,
        "world": world,
        "bounds": bounds,
        "name": report.get("sampleName") or image_path.stem,
    }


def _sha256_file(path: Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _decode_overture_geometry(feature: dict):
    encoded = feature.get("geometry")
    if not encoded:
        return None
    geometry_format = encoded.get("format")
    if geometry_format == "geojson":
        return shape(encoded["data"])
    if geometry_format == "wkb_hex":
        return wkb.loads(bytes.fromhex(encoded["data"]))
    raise ValueError("Unsupported serialized Overture geometry format: {!r}".format(geometry_format))


def _load_overture_records(report_path: Path, release: str) -> tuple[list[dict], list[dict], dict]:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("provider") != "Overture Maps Foundation":
        raise ValueError("Unexpected Overture report provider.")
    if report.get("release") != release:
        raise ValueError("Overture artifact release does not match the requested pinned release.")
    if release == OVERTURE_RELEASE and report.get("schemaVersion") != OVERTURE_SCHEMA_VERSION:
        raise ValueError("Overture artifact schema does not match the pinned release schema.")
    aoi = report.get("aoiWgs84") or {}
    expected = {"west": AOI["west"], "south": AOI["south"], "east": AOI["east"], "north": AOI["north"]}
    for key, value in expected.items():
        if key not in aoi or abs(float(aoi[key]) - value) > 1e-9:
            raise ValueError("Overture artifact AOI does not match the approved Arch/downtown bbox.")

    def load_collection(collection_name: str) -> tuple[list[dict], int]:
        result = report.get("aoiResults", {}).get(collection_name, {})
        features = result.get("featureAudit") or []
        if not features or len(features) != int(result.get("featureCount", -1)):
            raise ValueError("Overture {} artifact is missing per-feature geometry audit records.".format(collection_name))
        records = []
        missing_geometry = 0
        for feature in features:
            geometry = _decode_overture_geometry(feature)
            if geometry is None:
                missing_geometry += 1
            records.append({
                "id": feature.get("id"),
                "buildingId": feature.get("buildingId"),
                "sources": feature.get("sources") or [],
                "geometry": geometry,
                "heightMeters": feature.get("heightMeters"),
                "minHeightMeters": feature.get("minHeightMeters"),
                "roofHeightMeters": feature.get("roofHeightMeters"),
                "roofShape": feature.get("roofShape"),
                "subtype": feature.get("subtype"),
                "class": feature.get("class"),
                "numFloors": feature.get("numFloors"),
            })
        if missing_geometry:
            raise ValueError("Pinned Overture {} artifact has {} features without geometry.".format(collection_name, missing_geometry))
        return records, missing_geometry

    records, missing_parent_geometry = load_collection("building")
    part_records, missing_part_geometry = load_collection("building_part")
    metadata = {
        "generatedAt": report.get("generatedAt"),
        "release": report.get("release"),
        "schemaVersion": report.get("schemaVersion"),
        "featureCount": len(records),
        "buildingPartFeatureCount": len(part_records),
        "featuresMissingGeometry": missing_parent_geometry + missing_part_geometry,
        "sourceReportPath": str(report_path),
    }
    return records, part_records, metadata

def _project(geometry, transformer):
    if geometry is None:
        return None
    if not geometry.is_valid:
        geometry = make_valid(geometry)
    polygon = _polygonal(geometry)
    if polygon is None:
        return None
    return _polygonal(transform_geometry(polygon, transformer.transform, interleaved=False))


def _build_source_layers(osm_elements: list[dict], overture_records: list[dict], transformer, sample_bounds) -> tuple[list, list, dict]:
    osm_geometries = []
    osm_keys = set()
    osm_invalid = 0
    for element in osm_elements:
        tags = element.get("tags") or {}
        if element.get("type") not in ("way", "relation") or "building" not in tags:
            continue
        key = "{}:{}".format(element["type"], element["id"])
        osm_keys.add(key)
        geometry = osm_element_geometry(element)
        if geometry is None:
            continue
        if not geometry.is_valid:
            osm_invalid += 1
        projected = _project(geometry, transformer)
        if projected is not None and projected.intersects(sample_bounds):
            osm_geometries.append((key, projected))

    overture_geometries = []
    overture_keys = set()
    overture_without_osm = 0
    for record in overture_records:
        source_keys = _source_osm_keys(record)
        overture_keys.update(source_keys)
        if not source_keys:
            overture_without_osm += 1
        geometry = record.get("geometry")
        if geometry is None:
            continue
        projected = _project(geometry, transformer)
        if projected is not None and projected.intersects(sample_bounds):
            overture_geometries.append((str(record.get("id")), projected, source_keys))

    summary = {
        "rawOsmBuildingObjectsInQuery": len(osm_keys),
        "overtureBuildingsInQuery": len(overture_records),
        "osmBuildingGeometriesIntersectingSample": len(osm_geometries),
        "overtureBuildingGeometriesIntersectingSample": len(overture_geometries),
        "overtureBuildingsWithoutOsmSourceInQuery": overture_without_osm,
        "osmObjectsWithOvertureSourceInQuery": len(osm_keys & overture_keys),
        "rawOsmBuildingObjectsNotRepresentedInOvertureSourceInQuery": sorted(osm_keys - overture_keys),
        "invalidOsmGeometryCountBeforeRepair": osm_invalid,
    }
    return osm_geometries, overture_geometries, summary


def _source_record_inventory(records: list[dict]) -> dict[str, list[dict]]:
    inventory: dict[str, list[dict]] = {}
    for record in records:
        for source in record.get("sources") or []:
            if source.get("dataset") != "OpenStreetMap":
                continue
            parsed = parse_osm_record_id(source.get("record_id"))
            if parsed is None or parsed[0] not in ("w", "r"):
                continue
            object_type = "way" if parsed[0] == "w" else "relation"
            key = "{}:{}".format(object_type, parsed[1])
            inventory.setdefault(key, []).append({
                "featureId": record.get("id"),
                "sourceRecordId": source.get("record_id"),
                "sourceVersion": parsed[2],
            })
    return inventory


def _selected_osm_tags(tags: dict) -> dict:
    allowed = (
        "name", "building", "building:part", "height", "min_height",
        "roof:height", "roof:shape", "building:levels", "building:material",
        "type", "amenity", "man_made", "bridge", "location", "layer", "start_date", "site",
    )
    return {key: tags[key] for key in allowed if key in tags}


def _nearest_overture_geometry_candidates(osm_geometry, overture_records: list[dict], transformer, osm_by_key: dict[str, dict], limit: int = 5) -> list[dict]:
    projected_osm = _project(osm_geometry, transformer)
    if projected_osm is None or projected_osm.is_empty:
        return []
    candidates = []
    for record in overture_records:
        projected_overture = _project(record.get("geometry"), transformer)
        if projected_overture is None or projected_overture.is_empty:
            continue
        intersection_area = float(projected_osm.intersection(projected_overture).area)
        union_area = float(projected_osm.union(projected_overture).area)
        iou = intersection_area / union_area if union_area > 0 else 0.0
        source_ids = [
            source.get("record_id")
            for source in record.get("sources") or []
            if source.get("dataset") == "OpenStreetMap" and source.get("record_id")
        ]
        source_details = []
        for source_id in sorted(source_ids):
            parsed = parse_osm_record_id(source_id)
            if parsed is None or parsed[0] not in ("w", "r"):
                continue
            source_key = "{}:{}".format("way" if parsed[0] == "w" else "relation", parsed[1])
            current_osm = osm_by_key.get(source_key)
            source_details.append({
                "sourceRecordId": source_id,
                "sourceVersion": parsed[2],
                "currentOsmVersion": current_osm.get("version") if current_osm else None,
                "currentOsmTimestamp": current_osm.get("timestamp") if current_osm else None,
                "currentOsmTags": _selected_osm_tags(current_osm.get("tags") or {}) if current_osm else None,
            })
        candidates.append({
            "featureId": record.get("id"),
            "sourceRecordIds": sorted(source_ids),
            "sourceDetails": source_details,
            "heightMeters": record.get("heightMeters"),
            "minHeightMeters": record.get("minHeightMeters"),
            "roofHeightMeters": record.get("roofHeightMeters"),
            "intersectionOverUnion": round(iou, 6),
            "intersectionAreaSquareMeters": round(intersection_area, 3),
            "distanceMeters": round(float(projected_osm.distance(projected_overture)), 3),
            "centroidDistanceMeters": round(float(projected_osm.centroid.distance(projected_overture.centroid)), 3),
            "hausdorffDistanceMeters": round(float(projected_osm.hausdorff_distance(projected_overture)), 3),
            "areaRatioOvertureToOsm": round(float(projected_overture.area / projected_osm.area), 6) if projected_osm.area > 0 else None,
        })
    candidates.sort(key=lambda item: (
        -item["intersectionOverUnion"],
        item["distanceMeters"],
        item["centroidDistanceMeters"],
        str(item["featureId"]),
    ))
    return candidates[:limit]


def _osm_object_diagnostic(element: dict, transformer, overture_candidates: list[dict], osm_by_key: dict[str, dict]) -> dict:
    object_type = element.get("type")
    object_id = element.get("id")
    tags = element.get("tags") or {}
    geometry = osm_element_geometry(element)
    diagnostic = {
        "objectKey": "{}:{}".format(object_type, object_id),
        "objectType": object_type,
        "objectId": object_id,
        "version": element.get("version"),
        "timestamp": element.get("timestamp"),
        "changeset": element.get("changeset"),
        "tags": _selected_osm_tags(tags),
        "geometryValid": bool(geometry.is_valid) if geometry is not None else False,
    }
    if geometry is not None and not geometry.is_empty:
        diagnostic["bboxWgs84"] = {
            "xmin": geometry.bounds[0], "ymin": geometry.bounds[1],
            "xmax": geometry.bounds[2], "ymax": geometry.bounds[3],
        }
        projected = _project(geometry, transformer)
        if projected is not None and not projected.is_empty:
            diagnostic["nearestOvertureGeometryCandidates"] = _nearest_overture_geometry_candidates(
                geometry, overture_candidates, transformer, osm_by_key
            )
            diagnostic["projectedGeometryEPSG26915"] = {
                "bbox": {
                    "xmin": projected.bounds[0], "ymin": projected.bounds[1],
                    "xmax": projected.bounds[2], "ymax": projected.bounds[3],
                },
                "areaSquareMeters": round(float(projected.area), 3),
                "centroid": {
                    "easting": round(float(projected.centroid.x), 3),
                    "northing": round(float(projected.centroid.y), 3),
                },
            }
    return diagnostic


FOCUS_OSM_WAY_IDS = (
    1349287640, 313319770, 481119267, 108704211, 307094662, 481119266,
)
OSM_API_BASE_URL = "https://api.openstreetmap.org/api/0.6"
OSM_API_USER_AGENT = "STL-3D-Explorer-Research/1.0 (OSM parent-relation audit; https://github.com/aigamedev1984/STL)"


def fetch_osm_way_relations(way_id: int) -> str:
    url = "{}/way/{}/relations".format(OSM_API_BASE_URL, way_id)
    request = Request(
        url,
        headers={"User-Agent": OSM_API_USER_AGENT, "Accept": "application/xml"},
    )
    with urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def parse_osm_api_relation_xml(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    relations = []
    for relation in root.findall("relation"):
        members = []
        for member in relation.findall("member"):
            try:
                ref = int(member.attrib.get("ref", ""))
            except ValueError:
                continue
            members.append({
                "type": member.attrib.get("type"),
                "ref": ref,
                "role": member.attrib.get("role", ""),
            })
        tags = {
            tag.attrib["k"]: tag.attrib.get("v", "")
            for tag in relation.findall("tag")
            if "k" in tag.attrib
        }
        try:
            relation_id = int(relation.attrib.get("id", ""))
        except ValueError:
            continue
        try:
            version = int(relation.attrib.get("version", ""))
        except ValueError:
            version = None
        relations.append({
            "type": "relation",
            "id": relation_id,
            "version": version,
            "timestamp": relation.attrib.get("timestamp"),
            "tags": tags,
            "members": members,
        })
    return relations


def query_osm_api_parent_relations(
    way_ids: tuple[int, ...] = FOCUS_OSM_WAY_IDS,
    osm_elements: list[dict] | None = None,
) -> dict:
    build_osm_parent_relation_query(way_ids)
    relations_by_id = {}
    errors = []
    request_count = 0
    for way_id in way_ids:
        request_count += 1
        try:
            xml_text = fetch_osm_way_relations(way_id)
            for relation in parse_osm_api_relation_xml(xml_text):
                relations_by_id[relation["id"]] = relation
        except (HTTPError, URLError, TimeoutError, ValueError, ET.ParseError) as error:
            errors.append({
                "wayId": way_id,
                "error": "{}: {}".format(type(error).__name__, error),
            })
        if way_id != way_ids[-1]:
            time.sleep(1.0)

    focus_ways = [
        element for element in (osm_elements or [])
        if element.get("type") == "way" and element.get("id") in way_ids
    ]
    payload = {"elements": focus_ways + list(relations_by_id.values())}
    result = summarize_osm_parent_relations(
        payload, "{}/way/{id}/relations".format(OSM_API_BASE_URL), way_ids
    )
    result.update({
        "queryMethod": "osm_api",
        "queryTimestamp": datetime.now(timezone.utc).isoformat(),
        "apiRequestCount": request_count,
        "apiErrors": errors,
        "querySucceeded": not errors,
    })
    return result


def build_osm_parent_relation_query(way_ids: tuple[int, ...] = FOCUS_OSM_WAY_IDS) -> str:
    if not way_ids or any(not isinstance(value, int) or value <= 0 for value in way_ids):
        raise ValueError("OSM relation audit requires positive integer way IDs.")
    if len(set(way_ids)) != len(way_ids):
        raise ValueError("OSM relation audit way IDs must be unique.")
    ids = ",".join(str(value) for value in way_ids)
    return (
        "[out:json][timeout:60];"
        "way(id:{})->.focusWays;"
        "rel(bw.focusWays)->.parentRelations;"
        "(.focusWays;.parentRelations;);"
        "out meta geom;"
    ).format(ids)


def summarize_osm_parent_relations(payload: dict, endpoint: str, way_ids: tuple[int, ...] = FOCUS_OSM_WAY_IDS) -> dict:
    elements = payload.get("elements") or []
    ways = {}
    relations = []
    memberships = {str(way_id): [] for way_id in way_ids}
    for element in elements:
        if element.get("type") == "way" and element.get("id") in way_ids:
            ways[str(element["id"])] = {
                "version": element.get("version"),
                "timestamp": element.get("timestamp"),
                "tags": _selected_osm_tags(element.get("tags") or {}),
            }
        elif element.get("type") == "relation":
            members = []
            for member in element.get("members") or []:
                record = {
                    "type": member.get("type"),
                    "ref": member.get("ref"),
                    "role": member.get("role"),
                }
                members.append(record)
                if member.get("type") == "way" and member.get("ref") in way_ids:
                    memberships[str(member["ref"])].append({
                        "relationId": element.get("id"),
                        "relationVersion": element.get("version"),
                        "relationTags": _selected_osm_tags(element.get("tags") or {}),
                        "memberRole": member.get("role"),
                    })
            relations.append({
                "relationId": element.get("id"),
                "version": element.get("version"),
                "timestamp": element.get("timestamp"),
                "tags": _selected_osm_tags(element.get("tags") or {}),
                "members": members,
            })
    relations.sort(key=lambda item: int(item["relationId"] or 0))
    return {
        "querySucceeded": True,
        "endpoint": endpoint,
        "osmTimestamp": (payload.get("osm3s") or {}).get("timestamp_osm_base"),
        "focusWayIds": list(way_ids),
        "focusWaysReturned": ways,
        "relationCount": len(relations),
        "parentRelations": relations,
        "focusWayParentRelations": memberships,
        "interpretation": [
            "Only explicit parent relation memberships returned by this Overpass query are reported; geometric containment is not treated as an OSM parent/child relation.",
            "Absence from a relation does not mean a building part is not spatially associated with a parent polygon.",
        ],
    }


def query_osm_parent_relations(
    way_ids: tuple[int, ...] = FOCUS_OSM_WAY_IDS,
    osm_elements: list[dict] | None = None,
) -> dict:
    api_result = query_osm_api_parent_relations(way_ids, osm_elements)
    if api_result["querySucceeded"]:
        return api_result

    query = build_osm_parent_relation_query(way_ids)
    try:
        payload, endpoint = fetch_overpass(query)
    except Exception as overpass_error:
        return {
            "querySucceeded": False,
            "queryMethod": "osm_api_and_overpass_failed",
            "focusWayIds": list(way_ids),
            "osmApiErrors": api_result.get("apiErrors", []),
            "overpassError": "{}: {}".format(type(overpass_error).__name__, overpass_error),
            "parentRelations": api_result.get("parentRelations", []),
            "focusWayParentRelations": api_result.get(
                "focusWayParentRelations", {str(way_id): [] for way_id in way_ids}
            ),
        }
    result = summarize_osm_parent_relations(payload, endpoint, way_ids)
    result["queryMethod"] = "overpass_fallback"
    result["osmApiErrors"] = api_result.get("apiErrors", [])
    return result


def summarize_source_provenance(
    osm_elements: list[dict],
    overture_buildings: list[dict],
    overture_parts: list[dict],
    transformer,
) -> dict:
    parent_inventory = _source_record_inventory(overture_buildings)
    part_inventory = _source_record_inventory(overture_parts)
    raw_parent: dict[str, dict] = {}
    raw_parts: dict[str, dict] = {}
    for element in osm_elements:
        object_type = element.get("type")
        object_id = element.get("id")
        tags = element.get("tags") or {}
        if object_type not in ("way", "relation") or not isinstance(object_id, int):
            continue
        key = "{}:{}".format(object_type, object_id)
        if "building" in tags:
            raw_parent[key] = element
        if "building:part" in tags:
            raw_parts[key] = element

    osm_by_key = {
        "{}:{}".format(item.get("type"), item.get("id")): item
        for item in osm_elements
    }
    missing_parents = [
        _osm_object_diagnostic(element, transformer, overture_buildings, osm_by_key)
        for key, element in sorted(raw_parent.items())
        if key not in parent_inventory
    ]
    missing_parts = [
        _osm_object_diagnostic(element, transformer, overture_parts, osm_by_key)
        for key, element in sorted(raw_parts.items())
        if key not in part_inventory
    ]

    for diagnostic in missing_parents:
        element = raw_parent[diagnostic["objectKey"]]
        geometry = osm_element_geometry(element)
        diagnostic["nearestOvertureBuildingPartCandidates"] = _nearest_overture_geometry_candidates(
            geometry, overture_parts, transformer, osm_by_key
        )
    for diagnostic in missing_parts:
        element = raw_parts[diagnostic["objectKey"]]
        geometry = osm_element_geometry(element)
        diagnostic["nearestOvertureParentBuildingCandidates"] = _nearest_overture_geometry_candidates(
            geometry, overture_buildings, transformer, osm_by_key
        )

    def source_only_features(records: list[dict], collection: str) -> list[dict]:
        output = []
        for record in records:
            source_keys = _source_osm_keys(record)
            if source_keys:
                continue
            geometry = record.get("geometry")
            output.append({
                "collection": collection,
                "featureId": record.get("id"),
                "bboxWgs84": (
                    {
                        "xmin": geometry.bounds[0], "ymin": geometry.bounds[1],
                        "xmax": geometry.bounds[2], "ymax": geometry.bounds[3],
                    }
                    if geometry is not None else None
                ),
                "heightMeters": record.get("heightMeters"),
                "minHeightMeters": record.get("minHeightMeters"),
                "roofHeightMeters": record.get("roofHeightMeters"),
                "subtype": record.get("subtype"),
                "class": record.get("class"),
            })
        return output

    arch_part_audit = []
    arch_parent_id = "a185e8da-ec77-4bbb-bb7e-55b882691d51"
    for record in overture_parts:
        if str(record.get("buildingId")) != arch_parent_id:
            continue
        source_details = []
        for source in record.get("sources") or []:
            if source.get("dataset") != "OpenStreetMap":
                continue
            parsed = parse_osm_record_id(source.get("record_id"))
            if parsed is None or parsed[0] not in ("w", "r"):
                continue
            key = "{}:{}".format("way" if parsed[0] == "w" else "relation", parsed[1])
            osm = osm_by_key.get(key)
            source_details.append({
                "sourceRecordId": source.get("record_id"),
                "sourceUpdateTime": source.get("update_time"),
                "sourceVersion": parsed[2],
                "currentOsmVersion": osm.get("version") if osm else None,
                "currentOsmTimestamp": osm.get("timestamp") if osm else None,
                "currentOsmTags": _selected_osm_tags(osm.get("tags") or {}) if osm else None,
            })
        arch_part_audit.append({
            "featureId": record.get("id"),
            "heightMeters": record.get("heightMeters"),
            "minHeightMeters": record.get("minHeightMeters"),
            "roofHeightMeters": record.get("roofHeightMeters"),
            "roofShape": record.get("roofShape"),
            "bboxWgs84": (
                {
                    "xmin": record["geometry"].bounds[0], "ymin": record["geometry"].bounds[1],
                    "xmax": record["geometry"].bounds[2], "ymax": record["geometry"].bounds[3],
                }
                if record.get("geometry") is not None else None
            ),
            "sources": source_details,
        })
    arch_part_audit.sort(key=lambda item: item["featureId"])

    return {
        "rawOsmBuildingObjectCount": len(raw_parent),
        "rawOsmBuildingPartObjectCount": len(raw_parts),
        "overtureBuildingFeatureCount": len(overture_buildings),
        "overtureBuildingPartFeatureCount": len(overture_parts),
        "osmParentObjectsMissingFromOvertureSourceRecords": missing_parents,
        "osmBuildingPartsMissingFromOvertureSourceRecords": missing_parts,
        "overtureFeaturesWithoutOsmSource": (
            source_only_features(overture_buildings, "building")
            + source_only_features(overture_parts, "building_part")
        ),
        "gatewayArchBuildingPartSourceAudit": arch_part_audit,
        "limitations": [
            "An absent source record is not proof of an Overture omission: release cutoffs, feature classification, geometry filtering, and source aggregation can differ.",
            "OSM and Overture source-linked geometries are not independent survey measurements.",
            "Projected coordinates use the same WGS84-to-EPSG:26915 operation recorded in the overlay report (provider accuracy estimate 4 m); nearest-feature IoU/distance metrics are source-geometry diagnostics, not positional accuracy.",
        ],
    }


def _draw_label(image: Image.Image, sample_name: str, counts: dict, transform_accuracy: float) -> None:
    draw = ImageDraw.Draw(image, "RGBA")
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
        small = font
    lines = [
        "MSDIS 2024 orthophoto | {} sample".format(sample_name),
        "OSM current buildings (cyan): {} | Overture {} (magenta): {}".format(
            counts["osmBuildingGeometriesIntersectingSample"],
            OVERTURE_RELEASE,
            counts["overtureBuildingGeometriesIntersectingSample"],
        ),
        "Visual QA only | WGS84-to-NAD83 operation accuracy: {} m".format(transform_accuracy),
    ]
    padding = 18
    heights = [draw.textbbox((0, 0), line, font=font if index == 0 else small)[3] for index, line in enumerate(lines)]
    height = sum(heights) + padding * 2 + 14
    draw.rectangle((0, 0, image.width, height), fill=BACKGROUND_LABEL)
    y = padding
    for index, line in enumerate(lines):
        active_font = font if index == 0 else small
        draw.text((padding, y), line, fill=(255, 255, 255, 255), font=active_font)
        y += heights[index] + 7


def render_overlay(sample: dict, osm_geometries: list, overture_geometries: list, output_path: Path, transform_accuracy: float) -> dict:
    with Image.open(sample["imagePath"]) as source:
        image = source.convert("RGB")
    if image.width < 512 or image.height < 512:
        raise ValueError("Orthophoto sample dimensions are unexpectedly small.")
    draw = ImageDraw.Draw(image)
    osm_drawn = 0
    overture_drawn = 0
    for _, geometry, _ in overture_geometries:
        if draw_geometry(draw, geometry, sample["bounds"], sample["world"], OVERTURE_COLOR, 6, image.size):
            overture_drawn += 1
    for _, geometry in osm_geometries:
        if draw_geometry(draw, geometry, sample["bounds"], sample["world"], OSM_COLOR, 2, image.size):
            osm_drawn += 1
    counts = {
        "osmBuildingGeometriesIntersectingSample": len(osm_geometries),
        "overtureBuildingGeometriesIntersectingSample": len(overture_geometries),
    }
    _draw_label(image, sample["name"], counts, transform_accuracy)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="JPEG", quality=94, optimize=True, progressive=True)
    return {
        "fileName": output_path.name,
        "bytes": output_path.stat().st_size,
        "sha256": _sha256_file(output_path),
        "osmGeometryCountDrawn": osm_drawn,
        "overtureGeometryCountDrawn": overture_drawn,
        "width": image.width,
        "height": image.height,
    }


def inspect_samples(sample_args: list[tuple[str, Path, Path, Path]], release: str, overture_report_path: Path, output_dir: Path) -> dict:
    group = TransformerGroup(CRS.from_user_input(SOURCE_CRS), CRS.from_user_input(IMAGE_CRS), always_xy=True)
    if not group.best_available or not group.transformers:
        raise RuntimeError("No best-available WGS84-to-EPSG:26915 coordinate operation is available.")
    transformer = group.transformers[0]
    accuracy = float(transformer.accuracy)
    if not math.isfinite(accuracy) or accuracy < 0 or accuracy > 5.0:
        raise RuntimeError("WGS84-to-imagery operation accuracy is unknown or exceeds 5 m.")
    bbox = (AOI["west"], AOI["south"], AOI["east"], AOI["north"])
    overture_records, overture_part_records, overture_metadata = _load_overture_records(overture_report_path, release)
    osm_payload, endpoint = fetch_overpass(build_overpass_query(bbox, include_geometry=True))
    osm_elements = osm_payload["elements"]
    source_provenance_audit = summarize_source_provenance(
        osm_elements, overture_records, overture_part_records, transformer
    )
    source_provenance_audit["focusedOsmParentRelationAudit"] = query_osm_parent_relations(osm_elements=osm_elements)
    reports = []
    for sample_name, report_path, image_path, world_path in sample_args:
        sample = _load_sample(report_path, image_path, world_path)
        if sample["name"] != sample_name:
            raise ValueError("Expected sample {!r}, found {!r}.".format(sample_name, sample["name"]))
        osm_geometries, overture_geometries, counts = _build_source_layers(
            osm_elements, overture_records, transformer, sample["bounds"]
        )
        output_path = output_dir / "msdis-{}-footprint-overlay.jpg".format(sample_name)
        rendered = render_overlay(sample, osm_geometries, overture_geometries, output_path, accuracy)
        reports.append({
            "sampleName": sample_name,
            "imageSource": "MSDIS Missouri Statewide Aerial Imagery Collection",
            "imageAcquisitionDate": "2024-02-23",
            "imageCRS": IMAGE_CRS,
            "overtureRelease": release,
            "overtureSchemaVersion": overture_metadata["schemaVersion"],
            "overtureArtifactGeneratedAt": overture_metadata["generatedAt"],
            "osmTimestamp": (osm_payload.get("osm3s") or {}).get("timestamp_osm_base"),
            "overpassEndpoint": endpoint,
            "coordinateOperation": {
                "sourceCrs": SOURCE_CRS,
                "targetCrs": IMAGE_CRS,
                "bestAvailable": group.best_available,
                "description": transformer.description,
                "accuracyMeters": accuracy,
                "definition": transformer.definition,
            },
            "counts": counts,
            "overlay": rendered,
            "interpretation": [
                "This overlay is a qualitative visual aid for omissions and gross shape mismatches only.",
                "OSM coordinate accuracy is not established by this process; the displayed coordinate-operation accuracy is a provider estimate, not the accuracy of OSM features.",
                "The orthophoto has no downtown-local surveyed checkpoint. Its statewide 0.539 m NSSDA statistic is context only.",
                "Roof edges may be displaced from ground footprints by building height and camera geometry. Do not treat roof-edge differences as footprint error or infer 3D heights.",
                "OSM and Overture share source objects for most features; their overlap is not independent validation.",
            ],
        })
    output_dir.mkdir(parents=True, exist_ok=True)
    result = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "MSDIS + OpenStreetMap + Overture Maps Foundation",
        "overtureRelease": release,
        "overtureSchemaVersion": overture_metadata["schemaVersion"],
        "overtureArtifactGeneratedAt": overture_metadata["generatedAt"],
        "osmTimestamp": (osm_payload.get("osm3s") or {}).get("timestamp_osm_base"),
        "sourceProvenanceAudit": source_provenance_audit,
        "samples": reports,
    }
    report_path = output_dir / "msdis-footprint-overlay-summary.json"
    report_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return result


def _sample_argument(value: str) -> tuple[str, Path, Path, Path]:
    parts = value.split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("Sample must be NAME,REPORT_JSON,IMAGE_JPG,WORLD_FILE.")
    return parts[0], Path(parts[1]), Path(parts[2]), Path(parts[3])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default=OVERTURE_RELEASE)
    parser.add_argument("--overture-report", type=Path, default=Path("artifacts/overture-buildings-aoi.json"))
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/msdis-footprint-overlays"))
    parser.add_argument("--sample", action="append", type=_sample_argument, required=True)
    args = parser.parse_args()
    inspect_samples(args.sample, args.release, args.overture_report, args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
