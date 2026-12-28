#!/usr/bin/env python3
"""Compare raw OSM building objects with a pinned Overture Buildings AOI query.

The comparison matches Overture OpenStreetMap source record IDs to raw OSM
way/relation IDs returned by Overpass. It reports coverage and source-version
agreement; it does not treat either dataset as authoritative ground truth.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

if __package__:
    from .inspect_overture_buildings import AOI, OVERTURE_RELEASE, query_feature_type
else:
    # Direct script execution places scripts/research on sys.path, not the repo root.
    from inspect_overture_buildings import AOI, OVERTURE_RELEASE, query_feature_type

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    # Kumi's global instance moved to Private.coffee; use its current canonical endpoint.
    "https://overpass.private.coffee/api/interpreter",
)
USER_AGENT = "STL-3D-Explorer-Research/1.0 (OSM and Overture source reconciliation)"
RECORD_ID_PATTERN = re.compile(r"^([nwr])(\d+)(?:@(\d+))?$")


def build_overpass_query(bbox: tuple[float, float, float, float], include_geometry: bool = False) -> str:
    west, south, east, north = bbox
    bounds = "{},{},{},{}".format(south, west, north, east)
    return (
        "[out:json][timeout:120];\n"
        "(\n"
        '  way["building"](' + bounds + ");\n"
        '  relation["building"](' + bounds + ");\n"
        '  way["building:part"](' + bounds + ");\n"
        '  relation["building:part"](' + bounds + ");\n"
        ");\n"
        + ("out meta geom;" if include_geometry else "out meta;")
    )


def parse_osm_record_id(record_id: str) -> tuple[str, int, int | None] | None:
    match = RECORD_ID_PATTERN.fullmatch(str(record_id or ""))
    if not match:
        return None
    version = int(match.group(3)) if match.group(3) else None
    return match.group(1), int(match.group(2)), version


def fetch_overpass(query: str) -> tuple[dict, str]:
    body = urlencode({"data": query}).encode("utf-8")
    last_error = None
    for endpoint in OVERPASS_ENDPOINTS:
        for attempt in range(3):
            request = Request(
                endpoint,
                data=body,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                },
                method="POST",
            )
            try:
                with urlopen(request, timeout=180) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                    if not isinstance(payload.get("elements"), list):
                        raise ValueError("Overpass response has no elements array.")
                    return payload, endpoint
            except HTTPError as error:
                last_error = error
                if error.code not in (429, 500, 502, 503, 504):
                    break
                retry_after = error.headers.get("Retry-After")
                try:
                    delay = int(retry_after)
                except (TypeError, ValueError):
                    delay = min(3 * (2 ** attempt), 20)
                if attempt < 2:
                    time.sleep(min(max(delay, 1), 30))
            except (URLError, TimeoutError, json.JSONDecodeError, ValueError) as error:
                last_error = error
                if attempt < 2:
                    time.sleep(min(3 * (2 ** attempt), 20))
    raise RuntimeError("All Overpass endpoints failed: {}".format(last_error))


def _object_key(object_type: str, object_id: int) -> str:
    return "{}:{}".format(object_type, object_id)


def summarize_comparison(
    osm_elements: list[dict],
    building_records: list[dict],
    part_records: list[dict],
) -> dict:
    raw = {}
    raw_parent = set()
    raw_parts = set()
    raw_type_counts = Counter()
    for element in osm_elements:
        object_type = element.get("type")
        object_id = element.get("id")
        if object_type not in ("way", "relation") or not isinstance(object_id, int):
            continue
        tags = element.get("tags") or {}
        key = _object_key(object_type, object_id)
        raw[key] = {
            "version": element.get("version"),
            "building": "building" in tags,
            "buildingPart": "building:part" in tags,
        }
        raw_type_counts[object_type] += 1
        if "building" in tags:
            raw_parent.add(key)
        if "building:part" in tags:
            raw_parts.add(key)

    def source_inventory(records: list[dict], raw_keys: set[str]) -> dict:
        source_records = []
        feature_ids_with_osm_source = set()
        for record in records:
            feature_id = record.get("id")
            for source in record.get("sources") or []:
                if source.get("dataset") != "OpenStreetMap":
                    continue
                parsed = parse_osm_record_id(source.get("record_id"))
                if parsed is None:
                    continue
                object_type, object_id, source_version = parsed
                if object_type not in ("w", "r"):
                    continue
                key = _object_key("way" if object_type == "w" else "relation", object_id)
                source_records.append(
                    {
                        "featureId": feature_id,
                        "objectKey": key,
                        "sourceVersion": source_version,
                    }
                )
                feature_ids_with_osm_source.add(feature_id)

        unique_keys = {item["objectKey"] for item in source_records}
        matched_keys = unique_keys & raw_keys
        version_matches = 0
        version_mismatches = []
        version_unknown = 0
        for item in source_records:
            current = raw.get(item["objectKey"])
            if current is None or item["objectKey"] not in raw_keys:
                continue
            if item["sourceVersion"] is None or current.get("version") is None:
                version_unknown += 1
            elif item["sourceVersion"] == current["version"]:
                version_matches += 1
            else:
                version_mismatches.append({
                    "featureId": item["featureId"],
                    "objectKey": item["objectKey"],
                    "sourceVersion": item["sourceVersion"],
                    "currentOsmVersion": current["version"],
                })

        return {
            "overtureFeatureCount": len(records),
            "featuresWithOpenStreetMapSource": len(feature_ids_with_osm_source),
            "openStreetMapSourceRecordCount": len(source_records),
            "uniqueOpenStreetMapObjectCount": len(unique_keys),
            "uniqueObjectsMatchedInRawOsm": len(matched_keys),
            "uniqueObjectsNotFoundInRawOsm": len(unique_keys - raw_keys),
            "rawOsmObjectsMatched": len(matched_keys),
            "sourceVersionMatches": version_matches,
            "sourceVersionMismatches": len(version_mismatches),
            "sourceVersionMismatchDetails": sorted(version_mismatches, key=lambda item: item["objectKey"]),
            "sourceVersionUnknown": version_unknown,
            "uniqueObjectsNotFoundInRawOsmDetails": sorted(unique_keys - raw_keys),
            "rawOsmObjectsNotRepresentedInOvertureSource": sorted(raw_keys - unique_keys),
            "rawOsmObjectCoveragePercent": round(100 * len(matched_keys) / len(raw_keys), 3) if raw_keys else None,
        }

    parent = source_inventory(building_records, raw_parent)
    parts = source_inventory(part_records, raw_parts)
    return {
        "rawOsm": {
            "buildingObjectCount": len(raw_parent),
            "buildingPartObjectCount": len(raw_parts),
            "buildingAndPartObjectCount": len(raw_parent | raw_parts),
            "wayCount": raw_type_counts.get("way", 0),
            "relationCount": raw_type_counts.get("relation", 0),
        },
        "overtureBuildings": parent,
        "overtureBuildingParts": parts,
        "interpretation": {
            "buildingSourceMatchPercent": round(
                100 * parent["uniqueObjectsMatchedInRawOsm"] / parent["uniqueOpenStreetMapObjectCount"], 3
            ) if parent["uniqueOpenStreetMapObjectCount"] else None,
            "rawOsmBuildingCoveragePercent": parent["rawOsmObjectCoveragePercent"],
            "warning": "Object-ID coverage is not geometry accuracy. Version mismatches can be expected because Overture is a pinned historical release while Overpass reflects current OSM state.",
        },
    }


def inspect(release: str, bbox: tuple[float, float, float, float]) -> dict:
    building_records, _ = query_feature_type("building", release, bbox)
    part_records, _ = query_feature_type("building_part", release, bbox)
    query = build_overpass_query(bbox)
    osm_payload, endpoint = fetch_overpass(query)
    comparison = summarize_comparison(osm_payload["elements"], building_records, part_records)
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "OpenStreetMap via Overpass API and Overture Maps Foundation",
        "overtureRelease": release,
        "overtureLicense": "ODbL-1.0",
        "osmLicense": "ODbL-1.0",
        "aoiWgs84": {
            "west": bbox[0], "south": bbox[1], "east": bbox[2], "north": bbox[3]
        },
        "overpassEndpoint": endpoint,
        "overpassTimestamp": (osm_payload.get("osm3s") or {}).get("timestamp_osm_base"),
        "comparison": comparison,
        "method": {
            "osmQuery": "Building and building:part ways/relations intersecting the same WGS84 bbox; metadata and tags only.",
            "matching": "Overture OpenStreetMap source record IDs matched to raw OSM way/relation IDs; current OSM versions are compared with pinned-release source versions.",
            "limitations": "No raw geometry comparison is performed. Object-ID match does not prove footprint geometry, topology, or height accuracy. OSM features represented by nodes are excluded from the footprint-object comparison.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default=OVERTURE_RELEASE)
    parser.add_argument("--output", default="artifacts/osm-overture-building-comparison.json")
    args = parser.parse_args()
    bbox = (AOI["west"], AOI["south"], AOI["east"], AOI["north"])
    report = inspect(args.release, bbox)
    with open(args.output, "w", encoding="utf-8") as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
        output.write("\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
