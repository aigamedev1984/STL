#!/usr/bin/env python3
"""Inventory pinned Overture road segments in the STL downtown preview AOI."""
from __future__ import annotations
import argparse, json, sys, warnings
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

AOI = (-90.196, 38.615, -90.1735, 38.634)
RELEASE = "2026-12-16.0"
STAC_URL = "https://stac.overturemaps.org/{release}/transportation/segment/collection.json"

def fetch_json(url):
    request = Request(url, headers={"User-Agent": "STL-Research/1.0"})
    with urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))

def json_value(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if hasattr(value, "as_py"):
        return json_value(value.as_py())
    raise TypeError("Unsupported Overture property type: " + type(value).__name__)

def geometry_json(value):
    if value is None:
        raise ValueError("Road segment has no geometry.")
    if isinstance(value, dict) and value.get("type") and "coordinates" in value:
        geometry = value
    elif hasattr(value, "__geo_interface__"):
        geometry = value.__geo_interface__
    elif isinstance(value, memoryview):
        return geometry_json(value.tobytes())
    elif isinstance(value, (bytes, bytearray)):
        from shapely import wkb
        from shapely.geometry import mapping
        geometry = mapping(wkb.loads(bytes(value)))
    else:
        raise TypeError("Unsupported road geometry: " + type(value).__name__)
    if geometry.get("type") not in ("LineString", "MultiLineString"):
        raise ValueError("Road geometry must be a line.")
    return geometry

def inspect_roads(release=RELEASE, bbox=AOI):
    try:
        from overturemaps import record_batch_reader
        from overturemaps.core import StacIndexWarning
    except ImportError as error:
        raise RuntimeError("Install requirements-research-overture.txt first.") from error
    collection_url = STAC_URL.format(release=release)
    collection = fetch_json(collection_url)
    if collection.get("license") != "ODbL-1.0":
        raise ValueError("Unexpected Overture transportation license: " + str(collection.get("license")))
    with warnings.catch_warnings():
        warnings.simplefilter("error", StacIndexWarning)
        reader = record_batch_reader("segment", bbox=bbox, release=release, stac=True,
                                     connect_timeout=30, request_timeout=120)
    records = [] if reader is None else reader.read_all().to_pylist()
    roads = [record for record in records if record.get("subtype") == "road"]
    seen, features = set(), []
    classes, subclasses, source_counts, geometry_types = Counter(), Counter(), Counter(), Counter()
    for record in sorted(roads, key=lambda row: str(row.get("id") or "")):
        feature_id = record.get("id")
        if not isinstance(feature_id, str) or not feature_id or feature_id in seen:
            raise ValueError("Road IDs must be non-empty and unique.")
        seen.add(feature_id)
        geometry = geometry_json(record.get("geometry"))
        geometry_types[geometry["type"]] += 1
        road_class = str(record.get("class") or "unknown")
        road_subclass = record.get("subclass")
        classes[road_class] += 1
        if road_subclass:
            subclasses[str(road_subclass)] += 1
        sources = json_value(record.get("sources") or [])
        for source in sources:
            if isinstance(source, dict):
                source_counts[str(source.get("dataset") or "unspecified")] += 1
        names = json_value(record.get("names") or {})
        features.append({
            "id": feature_id, "geometry": geometry,
            "name": names.get("primary") if isinstance(names, dict) else None,
            "class": road_class, "subclass": str(road_subclass) if road_subclass is not None else None,
            "widthRules": json_value(record.get("width_rules")),
            "roadFlags": json_value(record.get("road_flags")),
            "sources": sources, "connectors": json_value(record.get("connectors") or []),
        })
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "Overture Maps Foundation", "release": release,
        "schemaVersion": "v2.1.0" if release == RELEASE else None,
        "collection": {"id": collection.get("id"), "license": collection.get("license"),
                       "featureCount": (collection.get("extra_fields") or {}).get("features"),
                       "url": collection_url},
        "aoiWgs84": {"west": bbox[0], "south": bbox[1], "east": bbox[2], "north": bbox[3]},
        "segmentCountInQuery": len(records), "roadFeatureCount": len(features),
        "nonRoadSegmentCount": len(records) - len(features),
        "geometryTypes": dict(geometry_types), "classCounts": dict(classes.most_common()),
        "subclassCounts": dict(subclasses.most_common()),
        "sourceDatasetRecordCounts": dict(source_counts.most_common()), "features": features,
        "limitations": [
            "AOI selection is a WGS84 bounding-box query, not exact polygon clipping.",
            "Road geometries are source centerlines, not surveyed pavement edges.",
            "Browser widths are cartographic display widths, not measured road widths.",
            "Connector references are retained, but no routable graph is built or validated.",
            "Overture transportation has mixed source provenance; source records are retained."
        ]
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default=RELEASE)
    parser.add_argument("--output", default="artifacts/overture-roads-aoi.json")
    args = parser.parse_args()
    report = inspect_roads(args.release)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("release", "roadFeatureCount", "nonRoadSegmentCount",
          "geometryTypes", "classCounts", "sourceDatasetRecordCounts")}, indent=2))
    print("Road inventory written to " + str(path), file=sys.stderr)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
