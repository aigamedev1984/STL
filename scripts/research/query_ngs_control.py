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
from urllib.request import Request, urlopen

API_URL = "https://geodesy.noaa.gov/api/nde/radial"
PID_API_URL = "https://geodesy.noaa.gov/api/nde/pid"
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
    if len(clean_pids) > 200:
        raise ValueError("NGS datasheet/API PID batch is limited to 200 identifiers.")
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
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key not in ("records", "pidDetails")}, indent=2))
    print("NGS control inventory written to {}".format(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
