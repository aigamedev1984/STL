#!/usr/bin/env python3
"""Retrieve Missouri Geographic Reference System control monuments near the Arch-area search point.

The NGS JC0188 transformed coordinate is used only as a search locator. It is
not the project origin or an accepted horizontal control point.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SERVICE_URL = "https://gis.mo.gov/arcgis/rest/services/MDA/controlPts/MapServer/0"
QUERY_URL = SERVICE_URL + "/query"
ITEMINFO_URL = SERVICE_URL + "/iteminfo"
SERVICE_ITEM_ID = "f35bff9f02984edeb46fe7a01e9d31b3"
ATTRIBUTION = "Bruce L. Wilson, Missouri Department of Natural Resources-Missouri Land Survey Program"
SOURCE_DESCRIPTION = (
    "Missouri Geographic Reference System network of horizontal and vertical control monuments."
)
SEARCH_CENTER_X = 745052.345
SEARCH_CENTER_Y = 4278828.094
SEARCH_CENTER_REFERENCE = (
    "NGS JC0188 Arch subway headwall mark transformed into EPSG:26915; search locator only, "
    "not the Gateway Arch midpoint or an accepted horizontal control point."
)
SOURCE_CRS = "EPSG:26915"
PAGE_SIZE = 500
MAX_PAGES = 100
OUT_FIELDS = ",".join(
    (
        "OBJECTID", "PID", "CORS_ID", "STANAME", "PSTATENAME", "COUNTYNAME",
        "MAPNAME", "TWP_NUM", "TWP_DIR", "RNG_NUM", "RNG_DIR", "SEC_TEXT",
        "SEC_DESCR", "HZ_ORDER", "VT_ORDER", "GPS_VISIBL", "CONDITION_",
        "MONUM_DATE", "REPRT_DATE", "ESTAB_BY", "ELEVATION", "STA_TYPE",
        "URL", "GISID",
    )
)


class ControlAuditError(RuntimeError):
    """Raised when the public control-point service cannot be audited safely."""


def _request_json(url: str, timeout: float = 30.0) -> dict[str, Any]:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "STL-OpenGeodata-Research/1.0 (non-commercial QA)",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ControlAuditError(f"Request failed for {url}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ControlAuditError("ArcGIS service returned a non-object JSON response")
    if "error" in payload:
        raise ControlAuditError(f"ArcGIS service error: {json.dumps(payload['error'], sort_keys=True)}")
    return payload


def _query_parameters(
    center_x: float,
    center_y: float,
    radius_m: float,
    offset: int,
    page_size: int,
) -> dict[str, str]:
    envelope = {
        "xmin": center_x - radius_m,
        "ymin": center_y - radius_m,
        "xmax": center_x + radius_m,
        "ymax": center_y + radius_m,
        "spatialReference": {"wkid": 26915},
    }
    return {
        "where": "1=1",
        "geometry": json.dumps(envelope, separators=(",", ":"), sort_keys=True),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "26915",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": OUT_FIELDS,
        "returnGeometry": "true",
        "outSR": "26915",
        "orderByFields": "OBJECTID ASC",
        "resultOffset": str(offset),
        "resultRecordCount": str(page_size),
        "f": "json",
    }


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _normalize_features(
    raw_features: list[dict[str, Any]],
    center_x: float,
    center_y: float,
    radius_m: float,
) -> tuple[list[dict[str, Any]], int]:
    normalized: list[dict[str, Any]] = []
    missing_geometry = 0
    seen_ids: set[str] = set()
    for feature in raw_features:
        attributes = feature.get("attributes")
        geometry = feature.get("geometry")
        if not isinstance(attributes, dict) or not isinstance(geometry, dict):
            missing_geometry += 1
            continue
        x = _finite_number(geometry.get("x"))
        y = _finite_number(geometry.get("y"))
        if x is None or y is None:
            missing_geometry += 1
            continue
        distance = math.hypot(x - center_x, y - center_y)
        if distance > radius_m + 0.01:
            continue
        object_id = attributes.get("OBJECTID")
        identity = str(object_id if object_id is not None else attributes.get("PID", ""))
        if identity and identity in seen_ids:
            continue
        if identity:
            seen_ids.add(identity)
        normalized.append(
            {
                "object_id": object_id,
                "pid": attributes.get("PID"),
                "station_name": attributes.get("STANAME"),
                "alternate_name": attributes.get("PSTATENAME"),
                "cors_id": attributes.get("CORS_ID"),
                "county": attributes.get("COUNTYNAME"),
                "map_name": attributes.get("MAPNAME"),
                "horizontal_order": attributes.get("HZ_ORDER"),
                "vertical_order": attributes.get("VT_ORDER"),
                "gps_visibility": attributes.get("GPS_VISIBL"),
                "condition": attributes.get("CONDITION_"),
                "monument_date": attributes.get("MONUM_DATE"),
                "report_date": attributes.get("REPRT_DATE"),
                "established_by": attributes.get("ESTAB_BY"),
                "elevation_text": attributes.get("ELEVATION"),
                "station_type": attributes.get("STA_TYPE"),
                "station_details_url": attributes.get("URL"),
                "gis_id": attributes.get("GISID"),
                "easting_epsg26915_m": round(x, 4),
                "northing_epsg26915_m": round(y, 4),
                "distance_from_search_center_m": round(distance, 3),
            }
        )
    normalized.sort(
        key=lambda item: (
            item["distance_from_search_center_m"],
            str(item.get("station_name") or ""),
            str(item.get("pid") or ""),
        )
    )
    return normalized, missing_geometry


def fetch_control_points(
    center_x: float = SEARCH_CENTER_X,
    center_y: float = SEARCH_CENTER_Y,
    radius_m: float = 5000.0,
    request_json: Callable[[str], dict[str, Any]] = _request_json,
    page_size: int = PAGE_SIZE,
) -> tuple[list[dict[str, Any]], int]:
    if not all(math.isfinite(value) for value in (center_x, center_y, radius_m)):
        raise ValueError("Search coordinates and radius must be finite")
    if radius_m <= 0:
        raise ValueError("Search radius must be greater than zero")
    if not 1 <= page_size <= 2000:
        raise ValueError("Page size must be between 1 and 2000")

    raw_features: list[dict[str, Any]] = []
    offset = 0
    for _ in range(MAX_PAGES):
        params = _query_parameters(center_x, center_y, radius_m, offset, page_size)
        url = QUERY_URL + "?" + urlencode(params)
        payload = request_json(url)
        features = payload.get("features")
        if not isinstance(features, list):
            raise ControlAuditError("ArcGIS response is missing a features array")
        if not features:
            break
        raw_features.extend(feature for feature in features if isinstance(feature, dict))
        offset += len(features)
        if not payload.get("exceededTransferLimit", False) and len(features) < page_size:
            break
    else:
        raise ControlAuditError(f"Pagination exceeded the safety limit of {MAX_PAGES} pages")

    return _normalize_features(raw_features, center_x, center_y, radius_m)


def _counts(features: list[dict[str, Any]], field: str) -> dict[str, int]:
    counts = Counter(
        str(feature[field]).strip()
        for feature in features
        if feature.get(field) not in (None, "")
    )
    return dict(sorted(counts.items()))


def build_audit(
    features: list[dict[str, Any]],
    missing_geometry_count: int,
    center_x: float,
    center_y: float,
    radius_m: float,
    retrieved_at: str,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "type": "MissouriGRSControlPointAudit",
        "source": {
            "service_url": SERVICE_URL,
            "layer_url": SERVICE_URL,
            "iteminfo_url": ITEMINFO_URL,
            "service_item_id": SERVICE_ITEM_ID,
            "title": "Missouri Geographic Reference System Control Points",
            "description": SOURCE_DESCRIPTION,
            "attribution": ATTRIBUTION,
            "source_crs": SOURCE_CRS,
            "license_status": (
                "The service item metadata has blank licenseInfo. Do not redistribute or "
                "incorporate the data into production until reuse terms are confirmed."
            ),
        },
        "query": {
            "retrieved_at_utc": retrieved_at,
            "search_center": {
                "easting_epsg26915_m": center_x,
                "northing_epsg26915_m": center_y,
                "reference": SEARCH_CENTER_REFERENCE,
            },
            "radius_m": radius_m,
            "spatial_filter": "EPSG:26915 square envelope followed by exact radial distance filtering",
            "output_crs": SOURCE_CRS,
            "page_size": PAGE_SIZE,
            "fields_requested": OUT_FIELDS.split(","),
        },
        "summary": {
            "feature_count": len(features),
            "missing_geometry_count": missing_geometry_count,
            "horizontal_order_counts": _counts(features, "horizontal_order"),
            "vertical_order_counts": _counts(features, "vertical_order"),
            "condition_counts": _counts(features, "condition"),
            "gps_visibility_counts": _counts(features, "gps_visibility"),
            "nearest_station": features[0] if features else None,
            "interpretation_limit": (
                "Order and condition attributes are preserved as published labels. This audit "
                "does not translate them into a numeric accuracy estimate or assert that a "
                "station is suitable as an independent checkpoint."
            ),
        },
        "features": features,
    }


def run_audit(
    output_dir: Path,
    center_x: float = SEARCH_CENTER_X,
    center_y: float = SEARCH_CENTER_Y,
    radius_m: float = 5000.0,
) -> dict[str, Any]:
    features, missing_geometry = fetch_control_points(center_x, center_y, radius_m)
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    audit = build_audit(
        features, missing_geometry, center_x, center_y, radius_m, retrieved_at
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "missouri-grs-control-points-arch-area.json"
    json_path.write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    csv_path = output_dir / "missouri-grs-control-points-arch-area.csv"
    columns = [
        "object_id", "pid", "station_name", "alternate_name", "county",
        "horizontal_order", "vertical_order", "gps_visibility", "condition",
        "monument_date", "report_date", "elevation_text", "station_type",
        "easting_epsg26915_m", "northing_epsg26915_m",
        "distance_from_search_center_m", "station_details_url",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(features)
    return audit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/missouri-grs-control-audit"))
    parser.add_argument("--center-x", type=float, default=SEARCH_CENTER_X)
    parser.add_argument("--center-y", type=float, default=SEARCH_CENTER_Y)
    parser.add_argument("--radius-m", type=float, default=5000.0)
    args = parser.parse_args()
    result = run_audit(args.output_dir, args.center_x, args.center_y, args.radius_m)
    print(json.dumps(result["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
