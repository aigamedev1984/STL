#!/usr/bin/env python3
"""Query the official USGS 3DEP lidar-point-cloud index for a provisional AOI.

Uses only the Python standard library. The report contains source metadata and
tile-footprint geometry, not the point-cloud data itself.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_URL = (
    "https://index.nationalmap.gov/arcgis/rest/services/"
    "3DEPElevationIndex/MapServer/24/query"
)
PAGE_SIZE = 1000
TNM_API_URL = "https://tnmaccess.nationalmap.gov/api/v1/products"
TNM_DATASET = "Lidar Point Cloud (LPC)"
TNM_FORMATS = "LAS,LAZ"
TNM_PAGE_SIZE = 1000
FIELDS = ",".join(
    [
        "OBJECTID",
        "workunit",
        "workunit_id",
        "project",
        "project_id",
        "collect_start",
        "collect_end",
        "ql",
        "spec",
        "p_method",
        "dem_gsd_meters",
        "horiz_crs",
        "vert_crs",
        "geoid",
        "lpc_link",
        "sourcedem_link",
        "metadata_link",
        "lpc_pub_date",
        "sourcedem_pub_date",
    ]
)


def load_aoi(path: Path) -> tuple[list[list[float]], dict]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("type") != "FeatureCollection":
        raise ValueError("AOI must be a GeoJSON FeatureCollection.")
    features = document.get("features", [])
    if len(features) != 1:
        raise ValueError("AOI must contain exactly one Feature.")
    feature = features[0]
    geometry = feature.get("geometry") or {}
    if geometry.get("type") != "Polygon":
        raise ValueError("AOI geometry must be a Polygon.")
    rings = geometry.get("coordinates") or []
    if len(rings) != 1:
        raise ValueError("AOI must contain exactly one exterior ring.")
    ring = rings[0]
    if len(ring) < 4 or ring[0] != ring[-1]:
        raise ValueError("AOI polygon ring must be closed and have at least four points.")
    for coordinate in ring:
        if len(coordinate) < 2:
            raise ValueError("Each AOI coordinate must contain longitude and latitude.")
        longitude, latitude = coordinate[:2]
        if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
            raise ValueError("AOI coordinates must be WGS84 longitude/latitude.")
    return ring, feature.get("properties") or {}


def wgs84_to_web_mercator(longitude: float, latitude: float) -> tuple[float, float]:
    """Project WGS84 longitude/latitude to the service's native EPSG:3857."""
    radius = 6_378_137.0
    latitude = max(-85.0511287798066, min(85.0511287798066, latitude))
    return (
        radius * math.radians(longitude),
        radius * math.log(math.tan(math.pi / 4.0 + math.radians(latitude) / 2.0)),
    )


def build_query_params(ring: list[list[float]]) -> dict[str, str]:
    # Ask ArcGIS for matching object IDs first. This avoids pagination/order-by
    # behavior differences between MapServer query layers and regular layers.
    web_mercator = [wgs84_to_web_mercator(longitude, latitude) for longitude, latitude in ring]
    eastings = [coordinate[0] for coordinate in web_mercator]
    northings = [coordinate[1] for coordinate in web_mercator]
    geometry = ",".join(
        f"{value:.6f}"
        for value in (
            min(eastings),
            min(northings),
            max(eastings),
            max(northings),
        )
    )
    return {
        "where": "1=1",
        "geometry": geometry,
        "geometryType": "esriGeometryEnvelope",
        "inSR": "102100",
        "spatialRel": "esriSpatialRelIntersects",
        "returnIdsOnly": "true",
        "f": "json",
    }


def build_feature_params(object_ids: list[int]) -> dict[str, str]:
    if not object_ids:
        raise ValueError("At least one USGS object ID is required.")
    return {
        "objectIds": ",".join(str(object_id) for object_id in object_ids),
        "outFields": FIELDS,
        "returnGeometry": "false",
        "f": "json",
    }


def build_tnm_params(ring: list[list[float]], offset: int) -> dict[str, str]:
    longitudes = [coordinate[0] for coordinate in ring]
    latitudes = [coordinate[1] for coordinate in ring]
    bbox = ",".join(
        f"{value:.6f}"
        for value in (
            min(longitudes),
            min(latitudes),
            max(longitudes),
            max(latitudes),
        )
    )
    return {
        "bbox": bbox,
        "datasets": TNM_DATASET,
        "prodFormats": TNM_FORMATS,
        "max": str(TNM_PAGE_SIZE),
        "offset": str(offset),
        "outputFormat": "JSON",
    }


def request_tnm_page(params: dict[str, str]) -> dict:
    url = TNM_API_URL + "?" + urlencode(params)
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "STL-3D-Explorer-Research/1.0",
        },
    )
    try:
        with urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"USGS TNM Access request failed: {error}") from error
    errors = payload.get("errors") or []
    if errors:
        raise RuntimeError("USGS TNM Access query failed: " + json.dumps(errors, sort_keys=True))
    return payload


def request_page(params: dict[str, str]) -> dict:
    url = API_URL + "?" + urlencode(params)
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "STL-3D-Explorer-Research/1.0",
        },
    )
    try:
        with urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"USGS ArcGIS query request failed: {error}") from error
    if "error" in payload:
        error = payload["error"]
        raise RuntimeError("USGS ArcGIS query failed: " + json.dumps(error, sort_keys=True))
    return payload


def diagnose_arcgis_query(ring: list[list[float]]) -> dict:
    """Run bounded read-only probes to isolate ArcGIS query parameter failures."""
    full = build_query_params(ring)
    web_mercator = [wgs84_to_web_mercator(longitude, latitude) for longitude, latitude in ring]
    eastings = [coordinate[0] for coordinate in web_mercator]
    northings = [coordinate[1] for coordinate in web_mercator]
    compact_envelope = ",".join(
        f"{value:.6f}"
        for value in (min(eastings), min(northings), max(eastings), max(northings))
    )
    longitudes = [coordinate[0] for coordinate in ring]
    latitudes = [coordinate[1] for coordinate in ring]
    wgs84_envelope = ",".join(
        f"{value:.8f}"
        for value in (min(longitudes), min(latitudes), max(longitudes), max(latitudes))
    )
    wgs84_polygon = {
        "rings": [ring],
        "spatialReference": {"wkid": 4326},
    }
    web_mercator_json = {
        "xmin": min(eastings),
        "ymin": min(northings),
        "xmax": max(eastings),
        "ymax": max(northings),
        "spatialReference": {"wkid": 102100},
    }
    probes = {
        "where_only_count": {
            "where": "1=1",
            "returnCountOnly": "true",
            "f": "json",
        },
        "envelope_count": {
            key: full[key]
            for key in ("where", "geometry", "geometryType", "inSR")
        } | {"returnCountOnly": "true", "f": "json"},
        "envelope_no_in_sr_count": {
            "where": "1=1",
            "geometry": compact_envelope,
            "geometryType": "esriGeometryEnvelope",
            "returnCountOnly": "true",
            "f": "json",
        },
        "web_mercator_3857_count": {
            "where": "1=1",
            "geometry": compact_envelope,
            "geometryType": "esriGeometryEnvelope",
            "inSR": "3857",
            "returnCountOnly": "true",
            "f": "json",
        },
        "json_envelope_no_in_sr_count": {
            "where": "1=1",
            "geometry": json.dumps(web_mercator_json, separators=(",", ":")),
            "geometryType": "esriGeometryEnvelope",
            "returnCountOnly": "true",
            "f": "json",
        },
        "wgs84_envelope_count": {
            "where": "1=1",
            "geometry": wgs84_envelope,
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "returnCountOnly": "true",
            "f": "json",
        },
        "wgs84_polygon_count": {
            "where": "1=1",
            "geometry": json.dumps(wgs84_polygon, separators=(",", ":")),
            "geometryType": "esriGeometryPolygon",
            "inSR": "4326",
            "returnCountOnly": "true",
            "f": "json",
        },
        "envelope_intersects_count": {
            key: full[key]
            for key in ("where", "geometry", "geometryType", "inSR", "spatialRel")
        } | {"returnCountOnly": "true", "f": "json"},
        "envelope_ids": full,
    }
    results = {}
    for name, params in probes.items():
        try:
            payload = request_page(params)
            results[name] = {
                "success": True,
                "count": payload.get("count"),
                "objectIdCount": len(payload.get("objectIds", [])),
            }
        except RuntimeError as error:
            results[name] = {"success": False, "error": str(error)}
    return results


def fetch_features_arcgis(ring: list[list[float]]) -> tuple[list[dict], dict]:
    try:
        id_payload = request_page(build_query_params(ring))
    except RuntimeError as error:
        diagnostics = diagnose_arcgis_query(ring)
        raise RuntimeError(
            "USGS ArcGIS spatial ID query failed: {}; bounded query diagnostics: {}".format(
                error, json.dumps(diagnostics, sort_keys=True)
            )
        ) from error
    object_ids = id_payload.get("objectIds")
    if not isinstance(object_ids, list):
        raise RuntimeError("USGS ArcGIS ID query did not return an objectIds array.")
    object_ids = sorted({int(object_id) for object_id in object_ids})
    features: list[dict] = []
    page_metadata: list[dict] = []

    for batch_index, start in enumerate(range(0, len(object_ids), PAGE_SIZE)):
        batch_ids = object_ids[start : start + PAGE_SIZE]
        payload = request_page(build_feature_params(batch_ids))
        page = payload.get("features", [])
        features.extend(page)
        page_metadata.append(
            {
                "batch": batch_index,
                "requestedObjectIds": len(batch_ids),
                "returned": len(page),
                "exceededTransferLimit": bool(payload.get("exceededTransferLimit", False)),
            }
        )
        if payload.get("exceededTransferLimit", False):
            raise RuntimeError(
                "USGS object-ID batch exceeded the transfer limit; reduce PAGE_SIZE."
            )

    features.sort(key=_feature_sort_key)
    metadata = {
        "spatialReference": id_payload.get("spatialReference"),
        "fieldsRequested": FIELDS.split(","),
        "matchedObjectIdCount": len(object_ids),
        "pages": page_metadata,
        "queryStrategy": "spatial-object-ids-then-batched-object-id-fetch",
        "spatialRelation": "esriSpatialRelIntersects",
        "spatialFilterUse": "candidate_discovery_only_may_include_false_positives",
    }
    return features, metadata


def _feature_sort_key(feature: dict) -> tuple[int, object]:
    attributes = feature.get("attributes") or {}
    object_id = attributes.get("OBJECTID")
    if isinstance(object_id, (int, float)) and not isinstance(object_id, bool):
        return (0, int(object_id))
    return (
        1,
        str(
            attributes.get("sourceId")
            or attributes.get("workunit_id")
            or attributes.get("project_id")
            or attributes.get("project")
            or ""
        ),
    )


def fetch_tnm_products(ring: list[list[float]]) -> tuple[list[dict], dict]:
    features: list[dict] = []
    pages: list[dict] = []
    offset = 0
    total = 0
    bbox = build_tnm_params(ring, 0)["bbox"]

    while True:
        payload = request_tnm_page(build_tnm_params(ring, offset))
        items = payload.get("items") or []
        try:
            total = int(payload.get("total", 0))
        except (TypeError, ValueError) as error:
            raise RuntimeError("USGS TNM Access returned a non-numeric total count.") from error

        for item in items:
            source_id = item.get("sourceId")
            title = item.get("title") or "Unknown USGS lidar product"
            features.append(
                {
                    "attributes": {
                        "project": title,
                        "project_id": source_id,
                        "workunit": title,
                        "workunit_id": source_id,
                        "sourceId": source_id,
                        "title": title,
                        "dataset": item.get("dataset") or TNM_DATASET,
                        "format": item.get("format"),
                        "lpc_link": item.get("downloadURL"),
                        "metadata_link": item.get("vendorMetaUrl") or item.get("metaUrl"),
                        "lpc_pub_date": item.get("publicationDate"),
                        "boundingBox": item.get("boundingBox"),
                    }
                }
            )

        pages.append(
            {
                "offset": offset,
                "requested": TNM_PAGE_SIZE,
                "returned": len(items),
                "total": total,
            }
        )
        if not items:
            break
        offset += len(items)
        if offset >= total:
            break

    features.sort(key=_feature_sort_key)
    metadata = {
        "service": TNM_API_URL,
        "layer": "Lidar Point Cloud (LPC) downloadable products",
        "dataset": TNM_DATASET,
        "formats": TNM_FORMATS.split(","),
        "bboxWgs84": bbox,
        "totalProducts": total,
        "pages": pages,
        "queryStrategy": "TNMAccess products API with offset pagination",
    }
    return features, metadata


def fetch_features(ring: list[list[float]]) -> tuple[list[dict], dict]:
    # TNM Access supplies downloadable-product discovery, but not the
    # work-unit horizontal/vertical CRS and geoid fields required to validate
    # a point-cloud source. The ArcGIS query view remains authoritative for
    # those technical attributes, so query it even when TNM returns products.
    try:
        tnm_features, tnm_metadata = fetch_tnm_products(ring)
        tnm_error = None
    except RuntimeError as error:
        tnm_features, tnm_metadata = [], None
        tnm_error = str(error)

    try:
        arcgis_features, arcgis_metadata = fetch_features_arcgis(ring)
    except RuntimeError as arcgis_error:
        detail = (
            "TNM Access found {} product(s), but cannot supply the required "
            "horizontal CRS, vertical CRS, and geoid metadata. ".format(len(tnm_features))
        )
        if tnm_error:
            detail += "TNM Access error: {}. ".format(tnm_error)
        raise RuntimeError(
            detail + "USGS ArcGIS work-unit metadata query failed: {}".format(arcgis_error)
        ) from arcgis_error

    if tnm_features and not arcgis_features:
        raise RuntimeError(
            "TNM Access found downloadable products, but the ArcGIS work-unit "
            "metadata query returned no records. Refusing to treat incomplete "
            "product metadata as a validated LiDAR source."
        )

    metadata = dict(arcgis_metadata)
    metadata["service"] = API_URL
    metadata["productSearch"] = {
        "service": TNM_API_URL,
        "dataset": TNM_DATASET,
        "formats": TNM_FORMATS.split(","),
        "totalProducts": (tnm_metadata or {}).get("totalProducts", 0),
        "pages": (tnm_metadata or {}).get("pages", []),
        "status": "success" if tnm_metadata is not None else "unavailable",
        "error": tnm_error,
    }
    return arcgis_features, metadata


def normalized_text(value: object) -> str:
    return "".join(character for character in str(value or "").lower() if character.isalnum())


def year_from_value(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc).year
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value)
    if len(text) >= 4 and text[:4].isdigit():
        return int(text[:4])
    return None


def project_name(attributes: dict) -> str:
    return str(attributes.get("project") or "Unknown project")


def is_st_louis_2017_candidate(feature: dict) -> bool:
    attributes = feature.get("attributes") or {}
    project = normalized_text(attributes.get("project"))
    start_year = year_from_value(attributes.get("collect_start"))
    end_year = year_from_value(attributes.get("collect_end"))
    is_st_louis = "stlouis" in project or "saintlouis" in project
    is_2017 = "2017" in project or start_year == 2017 or end_year == 2017
    return is_st_louis and is_2017


def summarize_projects(features: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for feature in features:
        groups[project_name(feature.get("attributes") or {})].append(feature)

    summaries = []
    for project, project_features in sorted(groups.items()):
        attributes = [feature.get("attributes") or {} for feature in project_features]

        def unique(field: str) -> list:
            return sorted(
                {
                    str(item.get(field))
                    for item in attributes
                    if item.get(field) not in (None, "")
                }
            )

        summaries.append(
            {
                "project": project,
                "workUnitCount": len(project_features),
                "workUnits": [item.get("workunit") or item.get("workunit_id") for item in attributes],
                "qualityLevels": unique("ql"),
                "horizontalCRS": unique("horiz_crs"),
                "verticalCRS": unique("vert_crs"),
                "geoids": unique("geoid"),
                "pointCloudLinks": unique("lpc_link"),
                "metadataLinks": unique("metadata_link"),
            }
        )
    return summaries


def create_report(aoi_path: Path) -> dict:
    ring, properties = load_aoi(aoi_path)
    features, query_metadata = fetch_features(ring)
    candidate_features = [
        feature for feature in features if is_st_louis_2017_candidate(feature)
    ]
    warnings = []
    if not candidate_features:
        warnings.append(
            "No 2017 St. Louis candidate work unit was identified in the provisional AOI. "
            "Review all returned projects and AOI geometry before concluding that coverage is absent."
        )
    if features and not any(
        (feature.get("attributes") or {}).get("horiz_crs") for feature in features
    ):
        warnings.append("The index returned no populated horizontal CRS values.")
    if features and not any(
        (feature.get("attributes") or {}).get("lpc_link") for feature in features
    ):
        warnings.append("The index returned no populated point-cloud download links.")

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": {
            "provider": "U.S. Geological Survey 3D Elevation Program",
            "service": query_metadata.get("service", API_URL),
            "layer": query_metadata.get("layer", "Lidar Point Cloud (query-view MapServer layer 24)"),
        },
        "aoi": {
            "file": str(aoi_path),
            "properties": properties,
            "geometry": {"type": "Polygon", "coordinates": [ring]},
            "coordinateReferenceSystem": "WGS84 longitude/latitude (EPSG:4326)",
            "status": properties.get("status", "unspecified"),
        },
        "query": query_metadata,
        "featureCount": len(features),
        "candidate2017StLouisFeatureCount": len(candidate_features),
        "projectSummaries": summarize_projects(features),
        "candidate2017StLouisFeatures": candidate_features,
        "allIntersectingFeatures": features,
        "warnings": warnings,
        "interpretation": (
            "Spatial-index intersection is candidate discovery only and may include false positives; "
            "it is not proof of exact footprint intersection or usable data coverage. "
            "Before baking, inspect the linked source metadata and original LAS/DEM headers, "
            "verify vertical geoid and checkpoint accuracy, and confirm actual valid point returns."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--aoi",
        type=Path,
        default=Path("research/aois/arch-downtown-preflight.geojson"),
        help="Single-feature GeoJSON Polygon AOI.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/usgs-lidar-preflight.json"),
        help="Path for the machine-readable report.",
    )
    arguments = parser.parse_args()

    try:
        report = create_report(arguments.aoi)
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except Exception as error:
        print("Preflight failed: {}".format(error), file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, sort_keys=True))
    print("Report written to {}".format(arguments.output), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
