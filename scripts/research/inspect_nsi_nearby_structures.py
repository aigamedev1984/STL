#!/usr/bin/env python3
"""Query the public USACE NSI and summarize nearby structure evidence only.

The NSI is a modeled point inventory, not footprint geometry. Raw points and
exact query coordinates are never retained in the output.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pyproj import Transformer

API_ROOT = "https://nsi.sec.usace.army.mil/nsiapi/structures"
USER_AGENT = "STL-3D-Explorer-Research/1.0"
MAX_RESPONSE_BYTES = 60_000_000


def load_audit_point(path: Path) -> tuple[float, float]:
    audit = json.loads(path.read_text(encoding="utf-8"))
    query = audit.get("query") or {}
    longitude = query.get("longitude", query.get("lng"))
    latitude = query.get("latitude", query.get("lat"))
    if longitude is None or latitude is None:
        raise ValueError("Audit file does not contain a WGS84 query point.")
    longitude, latitude = float(longitude), float(latitude)
    if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
        raise ValueError("Audit query point is outside WGS84 coordinate bounds.")
    return longitude, latitude


def fetch_nsi_city() -> dict:
    url = API_ROOT + "?" + urlencode({"fips": "29510", "fmt": "fc"})
    request = Request(url, headers={"Accept": "application/geo+json,application/json", "User-Agent": USER_AGENT})
    with urlopen(request, timeout=90) as response:
        payload = response.read(MAX_RESPONSE_BYTES + 1)
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("NSI response exceeded the configured 60 MB safety limit.")
    data = json.loads(payload)
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise ValueError("NSI API did not return a GeoJSON FeatureCollection.")
    return data


def summarize_nearby_features(
    features: list[dict],
    longitude: float,
    latitude: float,
    radius_m: float = 50.0,
) -> dict:
    transformer = Transformer.from_crs(4326, 26915, always_xy=True, allow_ballpark=False)
    qx, qy = transformer.transform(longitude, latitude)
    nearby = []
    for feature in features:
        geometry = feature.get("geometry") or {}
        coords = geometry.get("coordinates")
        if geometry.get("type") != "Point" or not isinstance(coords, list) or len(coords) < 2:
            continue
        try:
            x, y = transformer.transform(float(coords[0]), float(coords[1]))
            distance = ((x - qx) ** 2 + (y - qy) ** 2) ** 0.5
        except (TypeError, ValueError):
            continue
        if distance > radius_m:
            continue
        properties = feature.get("properties") or {}
        nearby.append({
            "distance_m": round(distance, 2),
            "footprint_source": properties.get("ftprntsrc"),
            "footprint_id": properties.get("ftprntid"),
            "usa_structures_id": properties.get("usastrucid"),
            "occupancy_type": properties.get("occtype"),
            "damage_category": properties.get("st_damcat"),
            "number_of_stories": properties.get("num_story"),
            "building_height_m": properties.get("bldheight"),
            "footprint_area_sqft": properties.get("ftprntsqft"),
            "estimated_structure_sqft": properties.get("sqft"),
            "source": properties.get("source"),
        })
    nearby.sort(key=lambda item: (item["distance_m"], str(item.get("footprint_id") or "")))
    unique_footprints = {}
    for item in nearby:
        key = item.get("footprint_id") or item.get("usa_structures_id") or (
            item.get("distance_m"), item.get("footprint_source")
        )
        unique_footprints.setdefault(str(key), item)
    return {
        "query_radius_m": radius_m,
        "nearby_record_count": len(nearby),
        "nearby_unique_footprint_count": len(unique_footprints),
        "nearest_structures": nearby[:12],
        "interpretation": (
            "NSI points are modeled structure locations and may be footprint centroids or parcel centroids. "
            "They corroborate presence and provide weak attribute estimates; they do not define footprint outlines."
        ),
    }


def run(audit_path: Path, output_path: Path, radius_m: float = 50.0) -> dict:
    longitude, latitude = load_audit_point(audit_path)
    try:
        data = fetch_nsi_city()
        summary = summarize_nearby_features(data.get("features") or [], longitude, latitude, radius_m)
        summary.update({
            "status": "success",
            "provider": "USACE National Structure Inventory",
            "release": "2026",
            "api": API_ROOT,
            "public_api_license_status": "No explicit redistribution license identified in the reviewed public API documentation; raw records are not retained.",
            "exact_query_coordinates_retained": False,
        })
    except Exception as error:
        summary = {
            "status": "unavailable",
            "provider": "USACE National Structure Inventory",
            "release": "2026",
            "api": API_ROOT,
            "error": "{}: {}".format(type(error).__name__, error),
            "exact_query_coordinates_retained": False,
        }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-json", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--radius-m", type=float, default=50.0)
    args = parser.parse_args()
    print(json.dumps(run(args.audit_json, args.output, args.radius_m), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
