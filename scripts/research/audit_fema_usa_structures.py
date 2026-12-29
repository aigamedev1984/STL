#!/usr/bin/env python3
"""Research-only audit of FEMA/ORNL USA Structures near a test address.

The output is a source-comparison artifact, not production world data. The
dataset is public federal geospatial data; source vintage and per-feature
imagery dates are retained so stale or undersized features are not treated as
current ground truth.
"""
from __future__ import annotations

import argparse
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

GEOCODER = "https://nominatim.openstreetmap.org/search"
LAYER = "https://services.arcgis.com/VhMjCzR3cIjEkh7L/ArcGIS/rest/services/USA_Structures/FeatureServer/0"
FIELDS = [
    "OBJECTID", "BUILD_ID", "OCC_CLS", "PRIM_OCC", "SEC_OCC", "PROP_ADDR",
    "PROP_CITY", "PROP_ST", "PROP_ZIP", "OUTBLDG", "HEIGHT", "SQMETERS",
    "SQFEET", "PROD_DATE", "SOURCE", "LONGITUDE", "LATITUDE", "IMAGE_NAME",
    "IMAGE_DATE", "VAL_METHOD", "REMARKS", "UUID", "STATE_FIPS",
]


class SourceAuditError(RuntimeError):
    pass


def _json_request(url: str, timeout: int = 45) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "STL-geographic-research/1.0 (open-data completeness audit)",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as error:
        raise SourceAuditError(f"Request failed for {url.split('?')[0]}: {error}") from error
    if not isinstance(payload, dict):
        raise SourceAuditError("Service returned a non-object JSON response.")
    if "error" in payload:
        raise SourceAuditError("ArcGIS service error: " + json.dumps(payload["error"], sort_keys=True))
    return payload


def geocode_address(address: str) -> tuple[float, float, str]:
    params = urllib.parse.urlencode({
        "q": address + ", St. Louis, Missouri, USA",
        "format": "jsonv2",
        "limit": "1",
        "countrycodes": "us",
        "viewbox": "-90.36,38.80,-90.13,38.50",
        "bounded": "1",
        "addressdetails": "1",
    })
    results = _json_request(GEOCODER + "?" + params)
    # Nominatim returns an array, so use the dedicated request below.
    del results
    request = urllib.request.Request(
        GEOCODER + "?" + params,
        headers={"User-Agent": "STL-geographic-research/1.0 (open-data completeness audit)", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            values = json.loads(response.read().decode("utf-8"))
    except Exception as error:
        raise SourceAuditError(f"Address geocoding failed: {error}") from error
    if not isinstance(values, list) or not values:
        raise SourceAuditError("Address could not be geocoded inside the St. Louis city bounds.")
    item = values[0]
    lat, lon = float(item["lat"]), float(item["lon"])
    if not (38.50 <= lat <= 38.80 and -90.36 <= lon <= -90.13):
        raise SourceAuditError("Geocoder returned a point outside the St. Louis city search bounds.")
    return lon, lat, str(item.get("display_name", address))


def query_structures(longitude: float, latitude: float, radius_m: int = 250) -> dict[str, Any]:
    params = {
        "where": "1=1",
        "geometry": json.dumps({"x": longitude, "y": latitude, "spatialReference": {"wkid": 4326}}, separators=(",", ":")),
        "geometryType": "esriGeometryPoint",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "distance": str(radius_m),
        "units": "esriSRUnit_Meter",
        "returnIdsOnly": "true",
        "returnGeometry": "false",
        "f": "json",
    }
    url = LAYER + "/query?" + urllib.parse.urlencode(params)
    ids_payload = _json_request(url)
    object_ids = ids_payload.get("objectIds") or []
    if not isinstance(object_ids, list):
        raise SourceAuditError("USA Structures returned an invalid object ID list.")

    features: list[dict[str, Any]] = []
    for offset in range(0, len(object_ids), 500):
        chunk = object_ids[offset:offset + 500]
        feature_params = {
            "objectIds": ",".join(str(int(value)) for value in chunk),
            "outFields": ",".join(FIELDS),
            "returnGeometry": "true",
            "outSR": "4326",
            "f": "json",
        }
        payload = _json_request(LAYER + "/query?" + urllib.parse.urlencode(feature_params))
        features.extend(payload.get("features") or [])

    return {
        "objectIdCount": len(object_ids),
        "features": features,
        "radiusMeters": radius_m,
    }


def summarize(address: str, longitude: float, latitude: float, display_name: str, result: dict[str, Any]) -> dict[str, Any]:
    features = result["features"]
    by_occupancy: dict[str, int] = {}
    address_matches = []
    for feature in features:
        attrs = feature.get("attributes") or {}
        occupancy = str(attrs.get("OCC_CLS") or "Unknown")
        by_occupancy[occupancy] = by_occupancy.get(occupancy, 0) + 1
        prop_addr = str(attrs.get("PROP_ADDR") or "").strip().lower()
        if prop_addr and (address.lower() in prop_addr or prop_addr in address.lower()):
            address_matches.append(attrs.get("OBJECTID"))
    return {
        "schemaVersion": "1.0.0",
        "source": {
            "name": "FEMA/ORNL USA Structures",
            "service": LAYER,
            "licenseReference": "https://catalog.data.gov/dataset/usa-structures",
            "copyright": "Oak Ridge National Laboratory (ORNL); FEMA Geospatial Response Office",
            "documentedMinimumStructureAreaSquareFeet": 450,
            "serviceDataLastEdit": "2023-04-17 (service metadata; verify against current state download before production)",
            "limitations": [
                "The 450 sq ft minimum omits smaller structures by design.",
                "Feature-service vintage may lag current FEMA state downloads.",
                "Occupancy and address attributes are not proof of exact building identity.",
                "The dataset is a candidate source and requires geometry QA against imagery and other footprints.",
            ],
        },
        "query": {
            "address": address,
            "geocodedDisplayName": display_name,
            "longitude": longitude,
            "latitude": latitude,
            "radiusMeters": result["radiusMeters"],
        },
        "result": {
            "featureCount": len(features),
            "occupancyCounts": dict(sorted(by_occupancy.items())),
            "addressAttributeMatches": address_matches,
            "features": features,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--address", required=True)
    parser.add_argument("--radius-m", type=int, default=250)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 25 <= args.radius_m <= 1000:
        raise SystemExit("--radius-m must be between 25 and 1000.")
    lon, lat, display = geocode_address(args.address)
    result = query_structures(lon, lat, args.radius_m)
    report = summarize(args.address, lon, lat, display, result)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "featureCount": report["result"]["featureCount"],
        "occupancyCounts": report["result"]["occupancyCounts"],
        "addressAttributeMatches": report["result"]["addressAttributeMatches"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
