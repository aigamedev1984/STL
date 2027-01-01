#!/usr/bin/env python3
"""Query the official USGS 3DEP lidar-point-cloud index for a provisional AOI.

Uses only the Python standard library. The report contains source metadata and
tile-footprint geometry, not the point-cloud data itself.
"""

from __future__ import annotations

import argparse
import json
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


def build_count_params() -> dict[str, str]:
    return {
        "where": "1=1",
        "returnCountOnly": "true",
        "f": "json",
    }


def build_query_params(offset: int) -> dict[str, str]:
    return {
        "where": "1=1",
        "outFields": FIELDS,
        "returnGeometry": "false",
        "orderByFields": "OBJECTID ASC",
        "resultOffset": str(offset),
        "resultRecordCount": str(PAGE_SIZE),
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


def diagnose_arcgis_page_query() -> dict:
    """Isolate which non-spatial MapServer page parameter causes a query error."""
    base = {"where": "1=1", "returnGeometry": "false", "f": "json"}
    probes = {
        "objectid_fields_only": {**base, "outFields": "OBJECTID"},
        "objectid_fields_with_limit": {**base, "outFields": "OBJECTID", "resultRecordCount": str(PAGE_SIZE)},
        "objectid_fields_with_offset": {**base, "outFields": "OBJECTID", "resultRecordCount": str(PAGE_SIZE), "resultOffset": "0"},
        "objectid_fields_ordered": {**base, "outFields": "OBJECTID", "resultRecordCount": str(PAGE_SIZE), "resultOffset": "0", "orderByFields": "OBJECTID ASC"},
        "all_fields_without_pagination": {**base, "outFields": FIELDS},
        "all_fields_with_pagination": build_query_params(0),
    }
    results = {}
    for name, params in probes.items():
        try:
            payload = request_page(params)
            results[name] = {
                "success": True,
                "featureCount": len(payload.get("features", [])),
                "exceededTransferLimit": bool(payload.get("exceededTransferLimit", False)),
            }
        except RuntimeError as error:
            results[name] = {"success": False, "error": str(error)}
    return results


def fetch_features_arcgis() -> tuple[list[dict], dict]:
    count_payload = request_page(build_count_params())
    try:
        total_count = int(count_payload.get("count"))
    except (TypeError, ValueError) as error:
        raise RuntimeError("USGS ArcGIS catalog count query returned an invalid count.") from error
    if total_count < 0:
        raise RuntimeError("USGS ArcGIS catalog count query returned a negative count.")

    features: list[dict] = []
    page_metadata: list[dict] = []
    for offset in range(0, total_count, PAGE_SIZE):
        try:
            payload = request_page(build_query_params(offset))
        except RuntimeError as error:
            diagnostics = diagnose_arcgis_page_query() if offset == 0 else {}
            raise RuntimeError(
                "USGS ArcGIS attribute page failed at offset {}: {}; query diagnostics: {}".format(
                    offset, error, json.dumps(diagnostics, sort_keys=True)
                )
            ) from error
        page = payload.get("features", [])
        if not isinstance(page, list):
            raise RuntimeError("USGS ArcGIS catalog page did not return a features array.")
        expected_count = min(PAGE_SIZE, total_count - offset)
        if len(page) != expected_count:
            raise RuntimeError(
                "USGS ArcGIS catalog pagination returned {} features at offset {}; expected {}.".format(
                    len(page), offset, expected_count
                )
            )
        features.extend(page)
        page_metadata.append(
            {
                "offset": offset,
                "requested": PAGE_SIZE,
                "returned": len(page),
                "exceededTransferLimit": bool(payload.get("exceededTransferLimit", False)),
            }
        )
        if payload.get("exceededTransferLimit", False):
            raise RuntimeError(
                "USGS ArcGIS catalog page exceeded the transfer limit; reduce PAGE_SIZE."
            )

    features.sort(key=_feature_sort_key)
    object_ids = [
        (feature.get("attributes") or {}).get("OBJECTID")
        for feature in features
    ]
    if len(object_ids) != len(set(object_ids)):
        raise RuntimeError("USGS ArcGIS catalog pagination returned duplicate OBJECTIDs.")
    metadata = {
        "service": API_URL,
        "fieldsRequested": FIELDS.split(","),
        "catalogFeatureCount": len(features),
        "catalogCountReported": total_count,
        "pages": page_metadata,
        "queryStrategy": "count-driven-ordered-attribute-pagination",
        "spatialFilterUse": "none; AOI validation is performed against VPC and metadata tile footprints",
        "candidateDiscovery": "project-name-and-collection-year-filtered-locally",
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
        arcgis_features, arcgis_metadata = fetch_features_arcgis()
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
            "No 2017 St. Louis candidate work unit was identified in the work-unit catalog. "
            "Review the TNM product search and source metadata before concluding that no matching project is available."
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
            "layer": query_metadata.get("layer", "Lidar Point Cloud (query-view MapServer layer 24; full work-unit catalog)"),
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
        "candidate2017StLouisWorkUnitCount": len(candidate_features),
        "projectSummaries": summarize_projects(features),
        "candidate2017StLouisFeatures": candidate_features,
        "allCatalogWorkUnits": features,
        "warnings": warnings,
        "interpretation": (
            "The ArcGIS work-unit catalog is inventoried without a spatial filter; "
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
