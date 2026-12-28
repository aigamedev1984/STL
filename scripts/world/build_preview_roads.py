#!/usr/bin/env python3
"""Transform Overture road centerlines into the provisional STL preview frame."""
from __future__ import annotations
import argparse, hashlib, json, math
from pathlib import Path
from typing import Any
ANCHOR = {"longitude": -90.184914, "latitude": 38.624523, "name": "Gateway Arch site-level locator",
          "source": "Library of Congress HAER MO-40", "source_url": "https://www.loc.gov/item/mo1124/"}
TARGET_CRS = "EPSG:6344"
class RoadPreviewError(ValueError):
    pass

def finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise RoadPreviewError(label + " must be finite")
    return float(value)

def transform_line(line, transformer, anchor_e, anchor_n):
    if not isinstance(line, list) or len(line) < 2:
        raise RoadPreviewError("road centerlines must contain at least two positions")
    result = []
    for point in line:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            raise RoadPreviewError("road positions need longitude and latitude")
        lon, lat = finite(point[0], "longitude"), finite(point[1], "latitude")
        if not -180 <= lon <= 180 or not -90 <= lat <= 90:
            raise RoadPreviewError("road coordinate outside geographic bounds")
        try:
            east, north = transformer.transform(lon, lat, errcheck=True)
        except Exception as exc:
            raise RoadPreviewError("coordinate transformation failed: " + str(exc)) from exc
        result.append([finite(east, "easting") - anchor_e, finite(north, "northing") - anchor_n])
    return result

def build_preview_layer(collection, manifest):
    try:
        from pyproj import CRS, Transformer
    except ImportError as exc:
        raise RoadPreviewError("install pyproj==3.8.0") from exc
    if collection.get("type") != "FeatureCollection" or not isinstance(collection.get("features"), list):
        raise RoadPreviewError("input must be a GeoJSON FeatureCollection")
    if manifest.get("license") != "ODbL-1.0":
        raise RoadPreviewError("expected reviewed ODbL-1.0 license")
    release = manifest.get("release")
    if not isinstance(release, str) or not release:
        raise RoadPreviewError("pinned release is required")
    transformer = Transformer.from_crs(CRS.from_user_input("OGC:CRS84"), CRS.from_user_input(TARGET_CRS),
        always_xy=True, allow_ballpark=False, only_best=True)
    if not transformer.description or "ballpark" in transformer.description.lower():
        raise RoadPreviewError("non-ballpark coordinate operation required")
    anchor_e, anchor_n = transformer.transform(ANCHOR["longitude"], ANCHOR["latitude"], errcheck=True)
    anchor_e, anchor_n = finite(anchor_e, "anchor easting"), finite(anchor_n, "anchor northing")
    seen, features, classes = set(), [], {}
    for item in sorted(collection["features"], key=lambda row: str(row.get("id") or "")):
        fid = item.get("id")
        if not isinstance(fid, str) or not fid or fid in seen:
            raise RoadPreviewError("road IDs must be non-empty and unique")
        seen.add(fid)
        geometry = item.get("geometry") or {}
        kind, coords = geometry.get("type"), geometry.get("coordinates")
        if kind == "LineString":
            projected = transform_line(coords, transformer, anchor_e, anchor_n)
        elif kind == "MultiLineString":
            if not isinstance(coords, list) or not coords:
                raise RoadPreviewError("MultiLineString needs components")
            projected = [transform_line(line, transformer, anchor_e, anchor_n) for line in coords]
        else:
            raise RoadPreviewError("only LineString and MultiLineString are supported")
        props = item.get("properties") or {}
        road_class = props.get("road_class") or "unknown"
        classes[road_class] = classes.get(road_class, 0) + 1
        features.append({
            "id": fid, "geometry": {"type": kind, "coordinates": projected},
            "name": props.get("name"), "road_class": road_class, "road_subclass": props.get("road_subclass"),
            "width_rules": props.get("width_rules"), "road_flags": props.get("road_flags"),
            "sources": props.get("sources") or [], "connectors": props.get("connectors") or [],
        })
    if not features:
        raise RoadPreviewError("road preview cannot be empty")
    return {
        "type": "STLPreviewRoadLayer", "schema_version": "0.1.0", "feature_count": len(features),
        "coordinate_reference": {"source": "OGC:CRS84", "projected": TARGET_CRS, "axis_order": ["east", "north"]},
        "preview_frame": {"status": "not-production-world-origin", "anchor": ANCHOR},
        "source": {"provider": manifest.get("provider"), "release": release, "license": manifest.get("license"),
            "license_url": manifest.get("license_url"), "attribution": manifest.get("attribution"),
            "geojson_sha256": manifest.get("geojson_sha256")},
        "class_counts": classes, "features": features, "limitations": manifest.get("limitations", []),
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    layer = build_preview_layer(json.loads(Path(args.input).read_text(encoding="utf-8")),
                                json.loads(Path(args.manifest).read_text(encoding="utf-8")))
    payload = json.dumps(layer, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode() + b"\n"
    layer["payload_sha256"] = hashlib.sha256(payload).hexdigest()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(layer, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"feature_count": layer["feature_count"], "class_counts": layer["class_counts"],
        "payload_bytes": len(payload), "payload_sha256": layer["payload_sha256"]}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
