#!/usr/bin/env python3
"""Inspect a pinned Overture Buildings release in the approved St. Louis AOI.

This is a research-only tool. It writes compact metadata/statistics, not raw
worldwide data or runtime assets. The official Overture Python client uses the
release STAC index to limit downloads to files intersecting the requested bbox.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
import warnings
from collections import Counter
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

AOI = {
    "west": -90.196,
    "south": 38.615,
    "east": -90.1735,
    "north": 38.634,
}
OVERTURE_RELEASE = "2026-12-16.0"
OVERTURE_SCHEMA_VERSION = "v2.1.0"
OVERTURE_PACKAGE_VERSION = "2.2.0"
STAC_COLLECTION_URL = (
    "https://stac.overturemaps.org/{release}/buildings/{feature_type}/collection.json"
)
USER_AGENT = "STL-Research/1.0 (Overture AOI metadata inspection)"


def fetch_json(url: str) -> dict:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(4):
        try:
            with urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            retry_after = error.headers.get("Retry-After")
            try:
                delay = int(retry_after)
            except (TypeError, ValueError):
                delay = min(3 * (2 ** attempt), 20)
            time.sleep(min(max(delay, 1), 30))
        except (URLError, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(min(3 * (2 ** attempt), 20))
    raise RuntimeError("Overture STAC request exhausted retries.")


def numeric_stats(values: list[float]) -> dict | None:
    clean = sorted(float(value) for value in values if value is not None and math.isfinite(float(value)))
    if not clean:
        return None

    def percentile(fraction: float) -> float:
        position = (len(clean) - 1) * fraction
        lower = math.floor(position)
        upper = math.ceil(position)
        if lower == upper:
            return clean[lower]
        return clean[lower] + (clean[upper] - clean[lower]) * (position - lower)

    return {
        "count": len(clean),
        "minimum": clean[0],
        "mean": statistics.fmean(clean),
        "median": statistics.median(clean),
        "p90": percentile(0.90),
        "p95": percentile(0.95),
        "maximum": clean[-1],
    }


def simplify_sources(sources: list) -> list[dict]:
    simplified = []
    for source in sources or []:
        if not isinstance(source, dict):
            continue
        simplified.append(
            {
                "dataset": source.get("dataset"),
                "property": source.get("property"),
                "record_id": source.get("record_id"),
                "update_time": source.get("update_time"),
                "confidence": source.get("confidence"),
            }
        )
    return simplified


def serialize_geometry(value):
    """Serialize GeoParquet geometry for temporary research artifacts."""
    if value is None:
        return None
    if isinstance(value, dict) and value.get("type") and "coordinates" in value:
        return {"format": "geojson", "data": value}
    if hasattr(value, "__geo_interface__"):
        return {"format": "geojson", "data": value.__geo_interface__}
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, bytearray):
        value = bytes(value)
    if isinstance(value, bytes):
        return {"format": "wkb_hex", "data": value.hex()}
    raise TypeError("Unsupported Overture geometry representation: {}".format(type(value).__name__))


def summarize_records(records: list[dict], feature_type: str, schema_fields: list[str]) -> dict:
    total = len(records)
    heights = []
    floors = []
    roof_heights = []
    roof_shapes = Counter()
    subtypes = Counter()
    classes = Counter()
    source_datasets = Counter()
    source_update_times = []
    ids = set()
    duplicate_ids = 0
    geometry_count = 0
    bbox_count = 0
    source_count = 0
    features_with_sources = 0
    height_count = 0
    floors_count = 0
    roof_height_count = 0
    has_parts_count = 0
    underground_count = 0
    examples = []
    feature_audit = []
    height_below_one_meter_count = 0
    height_above_150_meters_count = 0
    floors_above_50_count = 0
    roof_height_exceeds_height_count = 0

    for record in records:
        feature_id = record.get("id")
        if feature_id is not None:
            if feature_id in ids:
                duplicate_ids += 1
            ids.add(feature_id)

        if record.get("geometry") is not None:
            geometry_count += 1
        if record.get("bbox") is not None:
            bbox_count += 1

        height = record.get("height")
        if isinstance(height, (int, float)) and math.isfinite(float(height)) and height > 0:
            heights.append(float(height))
            height_count += 1
            if height < 1.0:
                height_below_one_meter_count += 1
            if height > 150.0:
                height_above_150_meters_count += 1

        num_floors = record.get("num_floors")
        if isinstance(num_floors, (int, float)) and math.isfinite(float(num_floors)) and num_floors > 0:
            floors.append(float(num_floors))
            floors_count += 1
            if num_floors > 50:
                floors_above_50_count += 1

        roof_height = record.get("roof_height")
        if isinstance(roof_height, (int, float)) and math.isfinite(float(roof_height)) and roof_height > 0:
            roof_heights.append(float(roof_height))
            roof_height_count += 1
            if isinstance(height, (int, float)) and roof_height > height:
                roof_height_exceeds_height_count += 1

        if record.get("roof_shape"):
            roof_shapes[str(record["roof_shape"])] += 1
        if record.get("subtype"):
            subtypes[str(record["subtype"])] += 1
        if record.get("class"):
            classes[str(record["class"])] += 1
        if record.get("has_parts") is True:
            has_parts_count += 1
        if record.get("is_underground") is True:
            underground_count += 1

        sources = record.get("sources") or []
        if sources:
            features_with_sources += 1
        for source in sources:
            if not isinstance(source, dict):
                continue
            source_count += 1
            dataset = source.get("dataset") or "unspecified"
            source_datasets[str(dataset)] += 1
            if source.get("update_time"):
                source_update_times.append(str(source["update_time"]))

        bbox_value = record.get("bbox")
        if isinstance(bbox_value, dict):
            bbox_summary = {
                key: bbox_value.get(key)
                for key in ("xmin", "ymin", "xmax", "ymax")
            }
        elif isinstance(bbox_value, (list, tuple)):
            bbox_summary = list(bbox_value)
        else:
            bbox_summary = None

        feature_audit.append(
            {
                "id": feature_id,
                "buildingId": record.get("building_id"),
                "bboxWgs84": bbox_summary,
                "geometry": serialize_geometry(record.get("geometry")),
                "heightMeters": height,
                "minHeightMeters": record.get("min_height"),
                "numFloors": num_floors,
                "roofHeightMeters": roof_height,
                "roofShape": record.get("roof_shape"),
                "subtype": record.get("subtype"),
                "class": record.get("class"),
                "hasParts": record.get("has_parts"),
                "sources": simplify_sources(sources),
            }
        )

        if len(examples) < 12:
            examples.append(
                {
                    "id": feature_id,
                    "buildingId": record.get("building_id"),
                    "heightMeters": height,
                    "numFloors": num_floors,
                    "roofShape": record.get("roof_shape"),
                    "roofHeightMeters": roof_height,
                    "subtype": record.get("subtype"),
                    "class": record.get("class"),
                    "hasParts": record.get("has_parts"),
                    "sources": simplify_sources(sources)[:4],
                }
            )

    return {
        "featureType": feature_type,
        "featureCount": total,
        "schemaFields": schema_fields,
        "geometryPresentCount": geometry_count,
        "bboxPresentCount": bbox_count,
        "duplicateIdCount": duplicate_ids,
        "qualityFlags": {
            "heightBelowOneMeterCount": height_below_one_meter_count,
            "heightAbove150MetersCount": height_above_150_meters_count,
            "numFloorsAbove50Count": floors_above_50_count,
            "roofHeightExceedsHeightCount": roof_height_exceeds_height_count,
        },
        "height": {
            "presentCount": height_count,
            "coveragePercent": round(100.0 * height_count / total, 3) if total else 0.0,
            "statisticsMeters": numeric_stats(heights),
        },
        "numFloors": {
            "presentCount": floors_count,
            "coveragePercent": round(100.0 * floors_count / total, 3) if total else 0.0,
            "statistics": numeric_stats(floors),
        },
        "roofHeight": {
            "presentCount": roof_height_count,
            "coveragePercent": round(100.0 * roof_height_count / total, 3) if total else 0.0,
            "statisticsMeters": numeric_stats(roof_heights),
        },
        "roofShapeCounts": dict(roof_shapes.most_common()),
        "subtypeCounts": dict(subtypes.most_common()),
        "classCounts": dict(classes.most_common()),
        "hasPartsCount": has_parts_count,
        "undergroundCount": underground_count,
        "featuresWithSourcesCount": features_with_sources,
        "sourceRecordCount": source_count,
        "sourceDatasetRecordCounts": dict(source_datasets.most_common()),
        "sourceUpdateTimeRange": {
            "earliest": min(source_update_times) if source_update_times else None,
            "latest": max(source_update_times) if source_update_times else None,
        },
        "examples": examples,
        "featureAudit": feature_audit,
    }


def query_feature_type(feature_type: str, release: str, bbox: tuple[float, float, float, float]) -> tuple[list[dict], list[str]]:
    try:
        from overturemaps import record_batch_reader
        from overturemaps.core import StacIndexWarning
    except ImportError as error:
        raise RuntimeError(
            "Install the pinned research dependency with: pip install -r requirements-research-overture.txt"
        ) from error

    # A failed STAC index must not silently trigger a scan of the global dataset.
    with warnings.catch_warnings():
        warnings.simplefilter("error", StacIndexWarning)
        reader = record_batch_reader(
            feature_type,
            bbox=bbox,
            release=release,
            stac=True,
            connect_timeout=30,
            request_timeout=120,
        )
    if reader is None:
        return [], []
    table = reader.read_all()
    return table.to_pylist(), list(table.schema.names)


def inspect_release(release: str, bbox: tuple[float, float, float, float]) -> dict:
    collection_metadata = {}
    feature_results = {}
    for feature_type in ("building", "building_part"):
        collection_url = STAC_COLLECTION_URL.format(release=release, feature_type=feature_type)
        collection = fetch_json(collection_url)
        summaries = collection.get("summaries") or {}
        columns = ((summaries.get("lists") or {}).get("columns")) or []
        links = collection.get("links") or []
        collection_metadata[feature_type] = {
            "id": collection.get("id"),
            "license": collection.get("license"),
            "featureCount": (collection.get("extra_fields") or {}).get("features"),
            "columnNames": columns,
            "stacItemLinkCount": sum(1 for link in links if link.get("rel") == "item"),
            "url": collection_url,
        }

        records, schema_fields = query_feature_type(feature_type, release, bbox)
        feature_results[feature_type] = summarize_records(records, feature_type, schema_fields)
        if feature_type == "building":
            building_records = records
        else:
            building_part_records = records

    building_ids = {
        record.get("id")
        for record in building_records
        if record.get("id") is not None
    }
    feature_results["building_part"]["parentBuildingPresentInSameAoiQueryCount"] = sum(
        1 for record in building_part_records
        if record.get("building_id") in building_ids
    )
    feature_results["building_part"]["parentBuildingOutsideSameAoiQueryCount"] = sum(
        1 for record in building_part_records
        if record.get("building_id") not in building_ids
    )

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "Overture Maps Foundation",
        "release": release,
        "schemaVersion": OVERTURE_SCHEMA_VERSION if release == OVERTURE_RELEASE else None,
        "pythonClientVersion": OVERTURE_PACKAGE_VERSION,
        "aoiWgs84": {
            "west": bbox[0],
            "south": bbox[1],
            "east": bbox[2],
            "north": bbox[3],
        },
        "collections": collection_metadata,
        "aoiResults": feature_results,
        "method": {
            "query": "Official overturemaps Python client record_batch_reader with pinned release and STAC index.",
            "stacFallback": "Disabled by converting StacIndexWarning to an error; no global scan is permitted.",
            "note": "AOI is a WGS84 bounding box. Features intersecting the bbox are counted; this is not a clipped exact polygon extraction.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default=OVERTURE_RELEASE)
    parser.add_argument("--output", default="artifacts/overture-buildings-aoi.json")
    args = parser.parse_args()

    bbox = (AOI["west"], AOI["south"], AOI["east"], AOI["north"])
    report = inspect_release(args.release, bbox)
    with open(args.output, "w", encoding="utf-8") as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
        output.write("\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("Overture AOI inventory written to {}".format(args.output), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
