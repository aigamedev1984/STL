#!/usr/bin/env python3
"""Retrieve Missouri Geographic Reference System control monuments near the Arch-area search point.

The NGS JC0188 transformed coordinate is used only as a search locator. It is
not the project origin or an accepted horizontal control point.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlparse
from urllib.request import Request, urlopen

SERVICE_URL = "https://gis.mo.gov/arcgis/rest/services/MDA/controlPts/MapServer/0"
QUERY_URL = SERVICE_URL + "/query"
ITEMINFO_URL = SERVICE_URL + "/iteminfo"
NGS_PID_API_URL = "https://geodesy.noaa.gov/api/nde/pid"
NGS_RADIAL_API_URL = "https://geodesy.noaa.gov/api/nde/radial"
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


def _request_json(url: str, timeout: float = 30.0, attempts: int = 3) -> Any:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "STL-OpenGeodata-Research/1.0 (non-commercial QA)",
        },
    )
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(payload, (dict, list)):
                raise ControlAuditError("Geodetic service returned an unsupported JSON response")
            if isinstance(payload, dict) and "error" in payload:
                raise ControlAuditError(
                    f"ArcGIS service error: {json.dumps(payload['error'], sort_keys=True)}"
                )
            return payload
        except HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < attempts:
                time.sleep(2 ** attempt)
                continue
            raise ControlAuditError(f"HTTP {exc.code} for {url}: {exc}") from exc
        except (URLError, TimeoutError) as exc:
            if attempt + 1 < attempts:
                time.sleep(2 ** attempt)
                continue
            raise ControlAuditError(f"Request failed for {url}: {exc}") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ControlAuditError(f"Invalid JSON response from {url}: {exc}") from exc
    raise ControlAuditError(f"Request exhausted retries for {url}")


def _assert_output_spatial_reference(payload: dict[str, Any]) -> None:
    spatial_reference = payload.get("spatialReference")
    if not isinstance(spatial_reference, dict):
        for feature in payload.get("features", []):
            geometry = feature.get("geometry") if isinstance(feature, dict) else None
            if isinstance(geometry, dict) and isinstance(geometry.get("spatialReference"), dict):
                spatial_reference = geometry["spatialReference"]
                break
    if not isinstance(spatial_reference, dict):
        raise ControlAuditError("ArcGIS response did not declare its output spatial reference")
    wkid = spatial_reference.get("latestWkid", spatial_reference.get("wkid"))
    if wkid != 26915:
        raise ControlAuditError(f"Expected EPSG:26915 output coordinates, received WKID {wkid!r}")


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


def _is_recent_vertical_control_candidate(record: dict[str, Any]) -> bool:
    if str(record.get("vertOrder") or "").strip() != "1":
        return False
    if str(record.get("vertClass") or "").strip() not in {"1", "2"}:
        return False
    if str(record.get("condition") or "").strip().upper() != "GOOD":
        return False
    distance = _finite_number(record.get("distance_from_search_center_m"))
    if distance is None or distance > 10000:
        return False
    recovered = str(record.get("lastRecovered") or "").strip()
    return len(recovered) == 8 and recovered.isdigit() and recovered >= "20150101"


def _valid_pid(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    pid = value.strip().upper()
    return pid if re.fullmatch(r"[A-Z0-9]{6}", pid) else None


def _haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_m = 6_371_008.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    term = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    return 2 * earth_radius_m * math.asin(math.sqrt(term))


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    if not isinstance(value, (int, float, str)):
        return None
    try:
        result = float(value)
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def fetch_ngs_records(
    pids: list[str],
    request_json: Callable[[str], Any] = _request_json,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Cross-reference station PIDs against NOAA NGS Data Explorer.

    NGS rejects an entire comma-separated request when even one PID is invalid.
    Query one PID at a time so a local/non-NGS identifier cannot suppress all
    otherwise valid station records.
    """
    normalized_pids = sorted({pid for value in pids if (pid := _valid_pid(value))})
    records: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    for pid in normalized_pids:
        url = NGS_PID_API_URL + "?" + urlencode({"pid": pid})
        try:
            payload = request_json(url)
        except ControlAuditError as exc:
            message = str(exc)
            if "Invalid pid" in message:
                errors[pid] = message
                continue
            raise
        if not isinstance(payload, list):
            errors[pid] = "NGS PID API did not return the documented JSON array"
            continue
        matching = [
            record for record in payload
            if isinstance(record, dict) and str(record.get("pid", "")).upper() == pid
        ]
        if matching:
            records.extend(matching)
        else:
            errors[pid] = "No published NGS record returned for this PID"
    records.sort(key=lambda record: str(record.get("pid", "")))
    return records, errors


def fetch_ngs_radial_records(
    latitude: float,
    longitude: float,
    radius_m: float,
    request_json: Callable[[str], Any] = _request_json,
) -> list[dict[str, Any]]:
    """Find additional NGS marks around the search locator, beyond the Missouri GRS layer."""
    if not all(math.isfinite(value) for value in (latitude, longitude, radius_m)):
        raise ValueError("NGS radial coordinates and radius must be finite")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180 or radius_m <= 0:
        raise ValueError("NGS radial coordinates or radius are out of range")
    url = NGS_RADIAL_API_URL + "?" + urlencode(
        {"lat": f"{latitude:.10f}", "lon": f"{longitude:.10f}", "radius": f"{radius_m:.1f}", "units": "METER"}
    )
    payload = request_json(url)
    if not isinstance(payload, list):
        raise ControlAuditError("NGS radial API did not return the documented JSON array")
    records = [record for record in payload if isinstance(record, dict) and record.get("pid")]
    records.sort(key=lambda record: str(record.get("pid", "")))
    return records


def _download_bytes(url: str, timeout: float = 15.0, max_bytes: int = 10_000_000) -> tuple[bytes, str]:
    request = Request(
        url,
        headers={
            "Accept": "application/pdf,text/plain,application/octet-stream,*/*",
            "User-Agent": "STL-OpenGeodata-Research/1.0 (non-commercial QA)",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            content = response.read(max_bytes + 1)
            content_type = response.headers.get_content_type()
    except (HTTPError, URLError, TimeoutError) as exc:
        raise ControlAuditError(f"Station document request failed for {url}: {exc}") from exc
    if len(content) > max_bytes:
        raise ControlAuditError(f"Station document exceeded {max_bytes} bytes: {url}")
    return content, content_type


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)


def extract_ngs_photo_urls(html_text: str, expected_pid: str) -> list[str]:
    """Extract only NGS image-download links for the requested six-character PID."""
    parser = _LinkParser()
    parser.feed(html_text)
    urls: set[str] = set()
    for raw_href in parser.hrefs:
        href = re.sub(r"\s+", "", raw_href)
        if "get_image.prl" not in href or "PROCESSING=get_image" not in href:
            continue
        absolute_url = urljoin("https://geodesy.noaa.gov", href)
        query = parse_qs(urlparse(absolute_url).query)
        if query.get("PID", [""])[0].upper() != expected_pid.upper():
            continue
        urls.add(absolute_url)
    return sorted(urls)


def download_station_documents(
    features: list[dict[str, Any]],
    ngs_records: list[dict[str, Any]],
    radial_records: list[dict[str, Any]],
    output_dir: Path,
    fetch_bytes: Callable[[str], tuple[bytes, str]] = _download_bytes,
) -> list[dict[str, Any]]:
    """Download only nearby candidate station sheets into the ephemeral CI artifact."""
    documents: dict[str, dict[str, str]] = {}
    existing_ngs_urls: dict[str, str] = {}
    for feature in features:
        pid = _valid_pid(feature.get("pid")) or ""
        url = feature.get("station_details_url")
        if isinstance(url, str) and url.strip():
            host = urlparse(url).hostname
            if host in {"www.ngs.noaa.gov", "geodesy.noaa.gov"}:
                existing_ngs_urls.setdefault(pid, url)
            if feature.get("horizontal_order") in ("1", "NET") or pid == "JC0188":
                source = "noaa_ngs" if host in {"www.ngs.noaa.gov", "geodesy.noaa.gov"} else "missouri_grs"
                documents.setdefault(url, {"pid": pid, "source": source})
                if pid:
                    local_accuracy_url = f"https://www.ngs.noaa.gov/cgi-bin/lna_ret.prl?PID={pid}"
                    documents.setdefault(
                        local_accuracy_url, {"pid": pid, "source": "noaa_ngs_local_accuracy"}
                    )
    ngs_candidates = []
    for record in [*ngs_records, *radial_records]:
        pid = _valid_pid(record.get("pid")) or ""
        has_horizontal_order = bool(str(record.get("posOrder") or "").strip())
        has_network_accuracy = bool(str(record.get("netAccHz") or "").strip())
        if (
            pid == "JC0188"
            or has_horizontal_order
            or has_network_accuracy
            or _is_recent_vertical_control_candidate(record)
        ):
            if pid and len(pid) == 6:
                ngs_candidates.append(pid)
    for pid in sorted(set(ngs_candidates)):
        url = existing_ngs_urls.get(pid) or f"https://geodesy.noaa.gov/cgi-bin/ds_mark.prl?PidBox={pid}.pdf"
        documents.setdefault(url, {"pid": pid, "source": "noaa_ngs"})
        local_accuracy_url = f"https://www.ngs.noaa.gov/cgi-bin/lna_ret.prl?PID={pid}"
        documents.setdefault(
            local_accuracy_url, {"pid": pid, "source": "noaa_ngs_local_accuracy"}
        )
        photo_list_url = "https://geodesy.noaa.gov/cgi-bin/get_image.prl?" + urlencode(
            {"PROCESSING": "list", "PID": pid}
        )
        documents.setdefault(
            photo_list_url, {"pid": pid, "source": "noaa_ngs_photo_list"}
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    allowed_hosts = {"agriculture.mo.gov", "www.ngs.noaa.gov", "geodesy.noaa.gov"}

    def download_one(item: tuple[str, dict[str, str]]) -> dict[str, Any]:
        url, metadata = item
        parsed = urlparse(url)
        result = {"url": url, **metadata, "status": "not_downloaded"}
        if parsed.scheme not in ("http", "https") or parsed.hostname not in allowed_hosts:
            result.update({"status": "rejected_url", "error": "Unapproved station document host"})
            return result
        try:
            content, content_type = fetch_bytes(url)
            if content.startswith(b"%PDF-"):
                extension = ".pdf"
            elif content_type == "text/plain":
                extension = ".txt"
            elif content_type == "text/html":
                extension = ".html"
            elif content_type in ("image/jpeg", "image/pjpeg"):
                extension = ".jpg"
            elif content_type == "image/png":
                extension = ".png"
            elif content_type == "image/tiff":
                extension = ".tif"
            elif content_type == "image/webp":
                extension = ".webp"
            else:
                extension = ".bin"
            filename = (
                f"{metadata['source']}-{metadata['pid']}-"
                f"{hashlib.sha256(url.encode('utf-8')).hexdigest()[:8]}{extension}"
            )
            (output_dir / filename).write_bytes(content)
            result.update(
                {
                    "status": "downloaded",
                    "file": filename,
                    "content_type": content_type,
                    "bytes": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            )
        except ControlAuditError as exc:
            result.update({"status": "download_failed", "error": str(exc)})
        return result

    ordered_documents = sorted(documents.items())
    if not ordered_documents:
        return []
    def download_many(items: list[tuple[str, dict[str, str]]]) -> list[dict[str, Any]]:
        if not items:
            return []
        with ThreadPoolExecutor(max_workers=min(6, len(items))) as executor:
            return list(executor.map(download_one, items))

    results = download_many(ordered_documents)
    photo_documents: dict[str, dict[str, str]] = {}
    for result in results:
        if result.get("source") != "noaa_ngs_photo_list" or result.get("status") != "downloaded":
            continue
        photo_path = output_dir / str(result["file"])
        try:
            html_text = photo_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for photo_url in extract_ngs_photo_urls(html_text, str(result["pid"])):
            photo_documents.setdefault(
                photo_url, {"pid": str(result["pid"]), "source": "noaa_ngs_photo"}
            )
    photo_results = download_many(sorted(photo_documents.items()))
    return results + photo_results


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
        _assert_output_spatial_reference(payload)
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
    values = []
    for feature in features:
        raw_value = feature.get(field)
        if raw_value is None:
            continue
        value = str(raw_value).strip()
        if value:
            values.append(value)
    return dict(sorted(Counter(values).items()))


def build_audit(
    features: list[dict[str, Any]],
    missing_geometry_count: int,
    center_x: float,
    center_y: float,
    radius_m: float,
    retrieved_at: str,
    service_metadata: dict[str, Any] | None = None,
    item_metadata: dict[str, Any] | None = None,
    ngs_records: list[dict[str, Any]] | None = None,
    ngs_status: dict[str, Any] | None = None,
    ngs_radial_records: list[dict[str, Any]] | None = None,
    ngs_radial_status: dict[str, Any] | None = None,
    station_documents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    item_metadata = item_metadata or {}
    license_info = item_metadata.get("licenseInfo") or ""
    access_information = item_metadata.get("accessInformation") or ATTRIBUTION
    service_metadata = service_metadata or {}
    ngs_records = ngs_records or []
    ngs_status = ngs_status or {"status": "not_queried"}
    ngs_radial_records = ngs_radial_records or []
    ngs_radial_status = ngs_radial_status or {"status": "not_queried"}
    station_documents = station_documents or []
    ngs_by_pid = {
        str(record.get("pid", "")).upper(): record
        for record in ngs_records
        if record.get("pid")
    }
    for feature in features:
        pid = str(feature.get("pid") or "").upper()
        feature["ngs_record"] = ngs_by_pid.get(pid)
    service_extent = service_metadata.get("extent")
    if not isinstance(service_extent, dict):
        service_extent = {}
    service_sr = service_metadata.get("spatialReference") or service_extent.get("spatialReference") or {"wkid": 26915}
    advanced_query = service_metadata.get("advancedQueryCapabilities")
    if not isinstance(advanced_query, dict):
        advanced_query = {}
    return {
        "schema_version": "1.0.0",
        "type": "MissouriGRSControlPointAudit",
        "source": {
            "service_url": SERVICE_URL,
            "layer_url": SERVICE_URL,
            "iteminfo_url": ITEMINFO_URL,
            "ngs_pid_api_url": NGS_PID_API_URL,
            "ngs_radial_api_url": NGS_RADIAL_API_URL,
            "service_item_id": SERVICE_ITEM_ID,
            "title": "Missouri Geographic Reference System Control Points",
            "description": SOURCE_DESCRIPTION,
            "attribution": access_information,
            "source_crs": SOURCE_CRS,
            "license_info": license_info,
            "license_status": (
                "The service item metadata has blank licenseInfo. Do not redistribute or "
                "incorporate the data into production until reuse terms are confirmed."
                if not license_info else
                "A licenseInfo field is present; review its exact terms before reuse."
            ),
            "item_metadata": {
                "title": item_metadata.get("title"),
                "description": item_metadata.get("description"),
                "summary": item_metadata.get("summary"),
                "access_information": access_information,
                "license_info": license_info,
            },
            "service_metadata": {
                "name": service_metadata.get("name"),
                "display_field": service_metadata.get("displayField"),
                "max_record_count": service_metadata.get("maxRecordCount"),
                "supports_pagination": advanced_query.get("supportsPagination"),
                "spatial_reference": service_sr,
                "geometry_type": service_metadata.get("geometryType"),
                "field_names": [
                    field.get("name") for field in service_metadata.get("fields", [])
                    if isinstance(field, dict) and field.get("name")
                ],
            },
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
        "ngs_cross_reference": {
            **ngs_status,
            "requested_pids": sorted({
                pid for feature in features if (pid := _valid_pid(feature.get("pid")))
            }),
            "returned_record_count": len(ngs_records),
            "position_datum_counts": _counts(
                [{"position_datum": record.get("posDatum")} for record in ngs_records],
                "position_datum",
            ),
            "horizontal_order_counts": _counts(
                [{"horizontal_order": record.get("posOrder")} for record in ngs_records],
                "horizontal_order",
            ),
            "vertical_datum_counts": _counts(
                [{"vertical_datum": record.get("vertDatum")} for record in ngs_records],
                "vertical_datum",
            ),
        },
        "station_document_downloads": station_documents,
        "ngs_accuracy_metadata": {
            "netAccHz_units": "cm",
            "confidence": "95% (FGDC)",
            "definition": (
                "The NGS API describes netAccHz as 2-sigma horizontal network accuracy in two "
                "dimensions. Full NGS datasheets and local-accuracy reports label the corresponding "
                "FGDC values as centimetres at 95% confidence."
            ),
            "unit_evidence": "Downloaded NGS station datasheets and local-accuracy reports",
        },
        "ngs_radial_search": {
            **ngs_radial_status,
            "record_count": len(ngs_radial_records),
            "position_datum_counts": _counts(ngs_radial_records, "posDatum"),
            "horizontal_order_counts": _counts(ngs_radial_records, "posOrder"),
            "vertical_order_counts": _counts(ngs_radial_records, "vertOrder"),
            "nearby_vertical_control_candidates": [
                {
                    "pid": record.get("pid"),
                    "name": record.get("name"),
                    "distance_from_search_center_m": record.get("distance_from_search_center_m"),
                    "vertOrder": record.get("vertOrder"),
                    "vertClass": record.get("vertClass"),
                    "vertDatum": record.get("vertDatum"),
                    "orthoHt": record.get("orthoHt"),
                    "condition": record.get("condition"),
                    "stability": record.get("stability"),
                    "lastRecovered": record.get("lastRecovered"),
                    "posSource": record.get("posSource"),
                    "lat": record.get("lat"),
                    "lon": record.get("lon"),
                }
                for record in ngs_radial_records
                if _is_recent_vertical_control_candidate(record)
            ],
            "records_with_network_accuracy": [
                {
                    "pid": record.get("pid"),
                    "name": record.get("name"),
                    "distance_from_search_center_m": record.get("distance_from_search_center_m"),
                    "posDatum": record.get("posDatum"),
                    "epoch": record.get("epoch"),
                    "posOrder": record.get("posOrder"),
                    "netAccHz": record.get("netAccHz"),
                    "netAccHz_units": "cm",
                    "netAccHz_confidence": "95% (FGDC)",
                    "stability": record.get("stability"),
                    "condition": record.get("condition"),
                    "lastRecovered": record.get("lastRecovered"),
                }
                for record in ngs_radial_records
                if str(record.get("netAccHz") or "").strip()
            ],
            "records_with_published_horizontal_order": [
                {
                    "pid": record.get("pid"),
                    "name": record.get("name"),
                    "distance_from_search_center_m": record.get("distance_from_search_center_m"),
                    "posDatum": record.get("posDatum"),
                    "epoch": record.get("epoch"),
                    "posOrder": record.get("posOrder"),
                    "posSource": record.get("posSource"),
                    "netAccHz": record.get("netAccHz"),
                    "stability": record.get("stability"),
                    "condition": record.get("condition"),
                    "lastRecovered": record.get("lastRecovered"),
                }
                for record in ngs_radial_records
                if str(record.get("posOrder") or "").strip()
            ],
            "records": ngs_radial_records,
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
    ngs_radial_radius_m: float = 10000.0,
) -> dict[str, Any]:
    service_metadata = _request_json(SERVICE_URL + "?f=pjson")
    item_metadata = _request_json(ITEMINFO_URL + "?f=json")
    service_extent = service_metadata.get("extent")
    if not isinstance(service_extent, dict):
        service_extent = {}
    service_sr = service_metadata.get("spatialReference") or service_extent.get("spatialReference")
    service_wkid = (
        service_sr.get("latestWkid", service_sr.get("wkid"))
        if isinstance(service_sr, dict) else None
    )
    if service_wkid != 26915:
        raise ControlAuditError(f"Control-point layer is not EPSG:26915: WKID {service_wkid!r}")
    features, missing_geometry = fetch_control_points(center_x, center_y, radius_m)
    requested_pids = sorted({
        pid for feature in features if (pid := _valid_pid(feature.get("pid")))
    })
    try:
        ngs_records, ngs_errors = fetch_ngs_records(requested_pids)
        returned_pids = {str(record.get("pid", "")).upper() for record in ngs_records}
        ngs_status = {
            "status": "success" if not ngs_errors else "partial",
            "matched_pid_count": len(returned_pids),
            "unmatched_pids": sorted(set(requested_pids) - returned_pids),
            "pid_errors": ngs_errors,
        }
    except ControlAuditError as exc:
        ngs_records = []
        ngs_status = {"status": "error", "error": str(exc), "matched_pid_count": 0}
    ngs_radial_records: list[dict[str, Any]] = []
    jc0188 = next((record for record in ngs_records if str(record.get("pid")) == "JC0188"), None)
    if jc0188:
        latitude = _finite_number(jc0188.get("lat"))
        longitude = _finite_number(jc0188.get("lon"))
    else:
        latitude = longitude = None
    if latitude is not None and longitude is not None:
        try:
            ngs_radial_records = fetch_ngs_radial_records(
                latitude, longitude, ngs_radial_radius_m
            )
            for record in ngs_radial_records:
                record_lat = _finite_number(record.get("lat"))
                record_lon = _finite_number(record.get("lon"))
                if record_lat is not None and record_lon is not None:
                    record["distance_from_search_center_m"] = round(
                        _haversine_distance_m(latitude, longitude, record_lat, record_lon), 2
                    )
            ngs_radial_status = {
                "status": "success",
                "center_pid": "JC0188",
                "center_latitude": latitude,
                "center_longitude": longitude,
                "radius_m": ngs_radial_radius_m,
                "within_5km_count": sum(
                    1 for record in ngs_radial_records
                    if record.get("distance_from_search_center_m", float("inf")) <= 5000
                ),
                "result_limit": 500,
                "possibly_truncated": len(ngs_radial_records) >= 500,
            }
        except ControlAuditError as exc:
            ngs_radial_status = {"status": "error", "error": str(exc)}
    else:
        ngs_radial_status = {
            "status": "skipped",
            "reason": "No published JC0188 latitude/longitude was available for the radial search.",
        }
    station_documents = download_station_documents(
        features, ngs_records, ngs_radial_records, output_dir / "station-documents"
    )
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    audit = build_audit(
        features, missing_geometry, center_x, center_y, radius_m, retrieved_at,
        service_metadata=service_metadata, item_metadata=item_metadata,
        ngs_records=ngs_records, ngs_status=ngs_status,
        ngs_radial_records=ngs_radial_records, ngs_radial_status=ngs_radial_status,
        station_documents=station_documents,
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
    parser.add_argument("--ngs-radial-radius-m", type=float, default=10000.0)
    args = parser.parse_args()
    result = run_audit(
        args.output_dir, args.center_x, args.center_y, args.radius_m, args.ngs_radial_radius_m
    )
    print(json.dumps(result["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
