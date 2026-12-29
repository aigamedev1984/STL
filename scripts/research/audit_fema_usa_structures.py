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
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
PARQUET_URL = "https://parquetry.geomermaids.com/structures/latest/state=MO/structures.parquet"
IMAGERY_SERVICE = "https://stateimagery.msdis.missouri.edu/arcgis/rest/services/Missouri_6inch_Statewide_2023_2024_Dynamic/ImageServer"
FIELDS = [
    "OBJECTID", "BUILD_ID", "POP_MEDIAN", "POP_CI95_LOWER", "POP_CI95_UPPER", "OCC_CLS", "PRIM_OCC", "SEC_OCC", "PROP_ADDR",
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
        "address": address + ", St. Louis, MO 63139",
        "benchmark": "Public_AR_Current",
        "format": "json",
    })
    payload = _json_request(GEOCODER + "?" + params)
    matches = payload.get("result", {}).get("addressMatches") or []
    if not matches:
        raise SourceAuditError("The Census Geocoder could not match this address.")
    match = matches[0]
    coordinates = match.get("coordinates") or {}
    lon, lat = float(coordinates["x"]), float(coordinates["y"])
    if not (38.50 <= lat <= 38.80 and -90.36 <= lon <= -90.13):
        raise SourceAuditError("Census Geocoder returned a point outside St. Louis city bounds.")
    return lon, lat, str(match.get("matchedAddress", address))


def query_structures(longitude: float, latitude: float, radius_m: int = 250) -> dict[str, Any]:
    try:
        import duckdb
    except ImportError as error:
        raise SourceAuditError("DuckDB is required for the pinned Missouri USA Structures GeoParquet audit.") from error

    connection = duckdb.connect(":memory:")
    try:
        connection.execute("INSTALL httpfs")
        connection.execute("LOAD httpfs")
        connection.execute("INSTALL spatial")
        connection.execute("LOAD spatial")
        description = connection.execute(
            "DESCRIBE SELECT * FROM read_parquet(?)", [PARQUET_URL]
        ).fetchall()
        columns = [row[0] for row in description]
        geometry_column = next((name for name in columns if name.lower() in {"geometry", "geom", "wkb_geometry"}), None)
        if geometry_column is None:
            raise SourceAuditError("Missouri USA Structures GeoParquet has no recognized geometry column.")
        lat_delta = radius_m / 110_500.0
        lon_delta = radius_m / (110_500.0 * math.cos(math.radians(latitude)))
        select_columns = [name for name in FIELDS if name in columns]
        projection = ", ".join('"' + name.replace('"', '""') + '"' for name in select_columns)
        geom_sql = '"' + geometry_column.replace('"', '""') + '"'
        sql = f"""
            SELECT {projection}, ST_AsGeoJSON({geom_sql}) AS geometry_geojson
            FROM read_parquet(?)
            WHERE ST_Intersects(
              {geom_sql},
              ST_MakeEnvelope(?, ?, ?, ?)
            )
        """
        rows = connection.execute(
            sql,
            [PARQUET_URL, longitude-lon_delta, latitude-lat_delta, longitude+lon_delta, latitude+lat_delta],
        ).fetchall()
        names = select_columns + ["geometry_geojson"]
        features = []
        for row in rows:
            attrs = dict(zip(names, row))
            geometry = json.loads(attrs.pop("geometry_geojson")) if attrs.get("geometry_geojson") else None
            features.append({"attributes": attrs, "geometry": geometry})
        return {
            "objectIdCount": len(features),
            "features": features,
            "radiusMeters": radius_m,
            "sourceVintage": "2025-09-13",
            "sourceUrl": PARQUET_URL,
            "schemaColumns": columns,
        }
    except Exception as error:
        if isinstance(error, SourceAuditError):
            raise
        raise SourceAuditError("Missouri USA Structures GeoParquet query failed: " + str(error)) from error
    finally:
        connection.close()



def export_aerial_imagery(longitude: float, latitude: float, output: Path, half_width_m: int = 100) -> dict[str, Any]:
    """Export a small, high-resolution QA chip from Missouri's CC BY 4.0 imagery."""
    lat_delta = half_width_m / 110_500.0
    lon_delta = half_width_m / (110_500.0 * math.cos(math.radians(latitude)))
    params = urllib.parse.urlencode({
        "bbox": ",".join(str(value) for value in (
            longitude - lon_delta, latitude - lat_delta,
            longitude + lon_delta, latitude + lat_delta,
        )),
        "bboxSR": "4326",
        "imageSR": "4326",
        "size": "1024,1024",
        "format": "png",
        "f": "image",
    })
    request = urllib.request.Request(
        IMAGERY_SERVICE + "/exportImage?" + params,
        headers={"User-Agent": "STL-geographic-research/1.0 (open-data footprint QA)", "Accept": "image/png"},
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            content_type = response.headers.get("Content-Type", "")
            image_bytes = response.read()
    except Exception as error:
        raise SourceAuditError("Missouri aerial imagery export failed: " + str(error)) from error
    if "image/" not in content_type or not image_bytes.startswith(b"\\x89PNG\\r\\n\\x1a\\n"):
        raise SourceAuditError("Missouri imagery service did not return a valid PNG image.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(image_bytes)
    return {
        "service": IMAGERY_SERVICE,
        "license": "CC BY 4.0",
        "attribution": "Missouri Spatial Data Information Service (MSDIS), 2023/2024 6-inch statewide aerial imagery",
        "halfWidthMeters": half_width_m,
        "requestedPixelSizeMetersApprox": round((2 * half_width_m) / 1024, 4),
        "width": 1024,
        "height": 1024,
        "contentType": content_type,
        "bytes": len(image_bytes),
        "file": output.name,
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
            "service": PARQUET_URL,
            "licenseReference": "https://catalog.data.gov/dataset/usa-structures",
            "copyright": "Oak Ridge National Laboratory (ORNL); FEMA Geospatial Response Office",
            "documentedMinimumStructureAreaSquareFeet": 450,
            "serviceDataLastEdit": "Missouri state delivery 2025-09-13 (GeoParquet mirror; verify against the official FEMA state GDB before production)",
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
            "sourceVintage": result.get("sourceVintage"),
            "sourceUrl": result.get("sourceUrl"),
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
    parser.add_argument("--imagery-output", type=Path, required=True)
    args = parser.parse_args()
    if not 25 <= args.radius_m <= 1000:
        raise SystemExit("--radius-m must be between 25 and 1000.")
    lon, lat, display = geocode_address(args.address)
    result = query_structures(lon, lat, args.radius_m)
    imagery = export_aerial_imagery(lon, lat, args.imagery_output)
    report = summarize(args.address, lon, lat, display, result)
    report["imagery"] = imagery
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "featureCount": report["result"]["featureCount"],
        "occupancyCounts": report["result"]["occupancyCounts"],
        "addressAttributeMatches": report["result"]["addressAttributeMatches"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
