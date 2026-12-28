#!/usr/bin/env python3
"""Inventory NOAA NGS survey-control marks around the Gateway Arch.

This is a candidate-control inventory only. It does not claim that a mark was
recovered in the 2017 lidar survey or that the lidar has a measured horizontal
accuracy. Datasheets and physical mark identity must be reviewed separately.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API_URL = "https://geodesy.noaa.gov/api/nde/radial"
PID_API_URL = "https://geodesy.noaa.gov/api/nde/pid"
NCAT_LLH_URL = "https://geodesy.noaa.gov/api/ncat/llh"
MAX_RESULTS = 500
ARCH_AREA_CENTER = {"latitude": 38.6246128, "longitude": -90.1849746704}
DEFAULT_RADIUS_METERS = 2500
FIELDS = (
    "pid", "name", "lat", "lon", "ellipHeight", "posDatum",
    "posSource", "posOrder", "orthoHt", "vertDatum", "vertSource",
    "vertOrder",
)


def records_from_payload(payload: object) -> list[dict]:
    """Accept the documented single-record, array, or common wrapped JSON forms."""
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict):
        if "pid" in payload:
            records = [payload]
        else:
            records = None
            for key in ("results", "data", "stations", "items", "features"):
                candidate = payload.get(key)
                if isinstance(candidate, list):
                    records = candidate
                    break
            if records is None:
                raise ValueError("NGS radial response has no recognizable record collection.")
    else:
        raise ValueError("NGS radial response must be a JSON object or array.")
    if any(not isinstance(record, dict) for record in records):
        raise ValueError("NGS radial response contains a non-object record.")
    return records


def clean_value(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def normalize_records(records: list[dict]) -> list[dict]:
    normalized = []
    seen = set()
    for record in records:
        item = {field: clean_value(record.get(field)) for field in FIELDS}
        pid = item["pid"]
        if not pid:
            continue
        if pid in seen:
            continue
        seen.add(pid)
        try:
            latitude = float(item["lat"]) if item["lat"] is not None else math.nan
            longitude = float(item["lon"]) if item["lon"] is not None else math.nan
        except ValueError:
            latitude = longitude = math.nan
        item["hasValidPosition"] = (
            math.isfinite(latitude) and math.isfinite(longitude)
            and -90 <= latitude <= 90 and -180 <= longitude <= 180
        )
        normalized.append(item)
    return sorted(normalized, key=lambda item: item["pid"])


def pid_query_url(pids: list[str]) -> str:
    clean_pids = sorted({pid.strip().upper() for pid in pids if pid and pid.strip()})
    if not clean_pids:
        raise ValueError("At least one NGS PID is required.")
    return PID_API_URL + "?" + urlencode({"pid": ",".join(clean_pids)})


def query_pid_details(pids: list[str], timeout: int = 45) -> object:
    request = Request(
        pid_query_url(pids),
        headers={"User-Agent": "STL-3D-Explorer-Research/1.0 (open geospatial QA)"},
    )
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError("NGS PID API returned HTTP {}".format(response.status))
        return json.loads(response.read().decode("utf-8"))


def datasheet_url(pid: str) -> str:
    clean_pid = pid.strip().upper()
    if not clean_pid:
        raise ValueError("An NGS PID is required.")
    return "https://www.ngs.noaa.gov/cgi-bin/ds_mark.prl?" + urlencode({"PidBox": clean_pid})


def fetch_datasheet(pid: str, timeout: int = 45) -> dict:
    url = datasheet_url(pid)
    request = Request(
        url,
        headers={"User-Agent": "STL-3D-Explorer-Research/1.0 (open geospatial QA)"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return {
                "pid": pid,
                "url": url,
                "httpStatus": response.status,
                "contentType": response.headers.get("Content-Type"),
                "body": body,
            }
    except HTTPError as error:
        return {
            "pid": pid,
            "url": url,
            "httpStatus": error.code,
            "error": str(error),
            "body": error.read().decode("utf-8", errors="replace"),
        }
    except Exception as error:
        return {"pid": pid, "url": url, "error": "{}: {}".format(type(error).__name__, error)}


def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371008.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = phi2 - phi1
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def select_datasheet_pids(
    pid_details: list[dict], latitude: float, longitude: float
) -> list[str]:
    """Fetch all adjusted-position datasheets plus the nearest HD_HELD1 mark."""
    adjusted = {
        item.get("pid") for item in pid_details
        if clean_value(item.get("posSource")) == "ADJUSTED" and clean_value(item.get("pid"))
    }
    detail_by_pid = {item.get("pid"): item for item in pid_details}
    held1 = []
    for pid, detail in detail_by_pid.items():
        if clean_value(detail.get("posSource")) != "HD_HELD1":
            continue
        try:
            mark_lat = float(detail.get("lat"))
            mark_lon = float(detail.get("lon"))
        except (TypeError, ValueError):
            continue
        distance = haversine_distance_meters(latitude, longitude, mark_lat, mark_lon)
        held1.append((distance, pid))
    if held1:
        adjusted.add(min(held1)[1])
    return sorted(adjusted)


def normalize_ncat_input_datum(source_datum: str, state_county: str | None = None) -> str:
    """Map a state-specific HARN realization to NCAT's HARN frame label.

    NGS identifies Missouri's HARN realization as NAD 83(1997:MO). NCAT
    instructs users to select NAD83(HARN) for state-specific HARN realizations.
    """
    normalized = (source_datum or "").strip().upper().replace(" ", "")
    county = (state_county or "").strip().upper()
    if normalized in {"NAD83(1997)", "NAD83(1997:MO)"} and county.startswith("MO,"):
        return "nad83(harn)"
    return source_datum.strip().lower().replace(" ", "")


def ncat_transform_url(
    latitude: float, longitude: float, input_datum: str,
    output_datum: str = "nad83(2011)", utm_zone: int = 15,
) -> str:
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Invalid latitude/longitude for NCAT transformation.")
    if not input_datum or not input_datum.strip():
        raise ValueError("An input datum is required for NCAT transformation.")
    if not 1 <= utm_zone <= 60:
        raise ValueError("UTM zone must be between 1 and 60.")
    query = urlencode({
        "lat": latitude,
        "lon": longitude,
        "inDatum": input_datum.strip().lower().replace(" ", ""),
        "outDatum": output_datum.strip().lower().replace(" ", ""),
        "utmZone": utm_zone,
    })
    return NCAT_LLH_URL + "?" + query


def query_ncat_transform(
    latitude: float, longitude: float, input_datum: str, timeout: int = 45
) -> object:
    url = ncat_transform_url(latitude, longitude, input_datum)
    request = Request(
        url,
        headers={"User-Agent": "STL-3D-Explorer-Research/1.0 (open geospatial QA)"},
    )
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError("NGS NCAT API returned HTTP {}".format(response.status))
        body = response.read().decode("utf-8", errors="replace")
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {"rawResponse": body}


def build_report(payload: object, latitude: float, longitude: float, radius_meters: int) -> dict:
    records = normalize_records(records_from_payload(payload))
    return {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "NOAA National Geodetic Survey Data Explorer API",
        "apiUrl": API_URL,
        "search": {
            "centerLatitude": latitude,
            "centerLongitude": longitude,
            "radiusMeters": radius_meters,
            "centerDescription": "Gateway Arch Overture bounding-box midpoint; search center only, not the approved world origin.",
        },
        "recordCount": len(records),
        "mayBeTruncatedAtApiLimit": len(records) >= MAX_RESULTS,
        "recordsWithValidPosition": sum(1 for item in records if item["hasValidPosition"]),
        "positionDatumCounts": dict(sorted(Counter(
            item["posDatum"] or "Unknown" for item in records
        ).items())),
        "verticalDatumCounts": dict(sorted(Counter(
            item["vertDatum"] or "Unknown" for item in records
        ).items())),
        "records": records,
        "interpretation": [
            "This is an inventory of published NGS control marks within the requested radius, not proof that any mark was present, visible, or used in the 2017 lidar survey.",
            "Position datum, epoch, source, and order must be checked in each original datasheet before transforming coordinates into EPSG:6344.",
            "Vertical heights must be checked for datum/geoid compatibility with NAVD88/GEOID12B before comparison.",
            "Horizontal accuracy cannot be estimated from this inventory alone; a mark must be positively identified in suitable independent imagery or survey evidence.",
        ],
    }


def query_ngs(latitude: float, longitude: float, radius_meters: int, timeout: int = 45) -> object:
    query = urlencode({
        "lat": latitude,
        "lon": longitude,
        "radius": radius_meters,
        "units": "METER",
    })
    request = Request(
        API_URL + "?" + query,
        headers={"User-Agent": "STL-3D-Explorer-Research/1.0 (open geospatial QA)"},
    )
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError("NGS API returned HTTP {}".format(response.status))
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--latitude", type=float, default=ARCH_AREA_CENTER["latitude"])
    parser.add_argument("--longitude", type=float, default=ARCH_AREA_CENTER["longitude"])
    parser.add_argument("--radius-meters", type=int, default=DEFAULT_RADIUS_METERS)
    parser.add_argument("--output", type=Path, default=Path("artifacts/ngs-control-arch-area.json"))
    args = parser.parse_args()
    if not -90 <= args.latitude <= 90 or not -180 <= args.longitude <= 180:
        parser.error("latitude/longitude are outside valid ranges")
    if args.radius_meters <= 0:
        parser.error("--radius-meters must be positive")
    payload = query_ngs(args.latitude, args.longitude, args.radius_meters)
    report = build_report(payload, args.latitude, args.longitude, args.radius_meters)
    pids = [item["pid"] for item in report["records"]]
    pid_details = records_from_payload(query_pid_details(pids)) if pids else []
    report["pidDetailRecordCount"] = len(pid_details)
    report["pidDetails"] = pid_details
    datasheet_pids = select_datasheet_pids(pid_details, args.latitude, args.longitude)
    report["datasheetPids"] = datasheet_pids
    report["datasheets"] = [fetch_datasheet(pid) for pid in datasheet_pids]
    report["datasheetFetchCount"] = len(report["datasheets"])
    detail_by_pid = {item.get("pid"): item for item in pid_details}
    transformations = []
    for pid in datasheet_pids:
        detail = detail_by_pid.get(pid, {})
        try:
            source_datum = str(detail["posDatum"])
            input_datum = normalize_ncat_input_datum(source_datum, detail.get("stCounty"))
            response = query_ncat_transform(
                float(detail["lat"]), float(detail["lon"]), input_datum
            )
            transformations.append({
                "pid": pid,
                "sourceDatum": source_datum,
                "inputDatum": input_datum,
                "outputDatum": "NAD83(2011)",
                "datumMappingNote": (
                    "Missouri NAD83(1997:MO) is a HARN realization; NCAT requests NAD83(HARN) for state-specific HARN realizations."
                    if input_datum == "nad83(harn)" and source_datum.upper().replace(" ", "") == "NAD83(1997)"
                    else None
                ),
                "response": response,
            })
        except Exception as error:
            transformations.append({
                "pid": pid,
                "inputDatum": detail.get("posDatum"),
                "outputDatum": "NAD83(2011)",
                "error": "{}: {}".format(type(error).__name__, error),
            })
    report["ncatTransformations"] = transformations
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key not in ("records", "pidDetails", "datasheets", "ncatTransformations")}, indent=2))
    print("NGS control inventory written to {}".format(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
