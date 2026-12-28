#!/usr/bin/env python3
"""Export a deterministic, provenance-preserving Overture building GeoJSON snapshot."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

PROVIDER = "Overture Maps Foundation"
LICENSE = "ODbL-1.0"
LICENSE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"
SOURCE_URL = "https://docs.overturemaps.org/"
ATTRIBUTION = "© Overture Maps Foundation; includes data from OpenStreetMap contributors and other sources."

def _geometry_from_audit(value):
    if value is None:
        raise ValueError("Feature has no geometry; refusing to silently omit it.")
    fmt, data = value.get("format"), value.get("data")
    if fmt == "geojson" and isinstance(data, dict):
        geometry = data
    elif fmt == "wkb_hex" and isinstance(data, str):
        try:
            from shapely import wkb
            from shapely.geometry import mapping
        except ImportError as error:
            raise RuntimeError("WKB export requires the pinned Shapely research dependency.") from error
        geometry = mapping(wkb.loads(bytes.fromhex(data)))
    else:
        raise ValueError("Unsupported serialized geometry representation.")
    if geometry.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError("Only Polygon and MultiPolygon building geometries are accepted.")
    try:
        from shapely.geometry import shape
        parsed = shape(geometry)
    except ImportError as error:
        raise RuntimeError("Geometry validation requires the pinned Shapely research dependency.") from error
    if parsed.is_empty or not parsed.is_valid:
        raise ValueError("Invalid or empty source geometry; no automatic repair is performed.")
    return geometry

def build_snapshot(report):
    release, schema = report.get("release"), report.get("schemaVersion")
    if not isinstance(release, str) or not release:
        raise ValueError("Input report is missing its pinned Overture release.")
    if not isinstance(schema, str) or not schema:
        raise ValueError("Input report is missing its Overture schema version.")
    buildings = (report.get("aoiResults") or {}).get("building") or {}
    audits = buildings.get("featureAudit")
    if not isinstance(audits, list) or not audits:
        raise ValueError("Input report has no parent-building feature audit.")
    seen, features, geometry_types = set(), [], set()
    for item in sorted(audits, key=lambda row: str(row.get("id") or "")):
        feature_id = item.get("id")
        if not isinstance(feature_id, str) or not feature_id or feature_id in seen:
            raise ValueError("Building feature IDs must be non-empty and unique.")
        seen.add(feature_id)
        geometry = _geometry_from_audit(item.get("geometry"))
        geometry_types.add(geometry["type"])
        properties = {
            "building_id": item.get("buildingId"), "height_m": item.get("heightMeters"),
            "min_height_m": item.get("minHeightMeters"), "num_floors": item.get("numFloors"),
            "roof_height_m": item.get("roofHeightMeters"), "roof_shape": item.get("roofShape"),
            "subtype": item.get("subtype"), "class": item.get("class"),
            "has_parts": item.get("hasParts"), "sources": item.get("sources") or [],
            "source_provider": PROVIDER, "source_release": release, "source_schema_version": schema,
        }
        features.append({"type": "Feature", "id": feature_id, "properties": properties, "geometry": geometry})
    collection = {"type": "FeatureCollection", "features": features}
    canonical = json.dumps(collection, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
    manifest = {
        "schema_version": 1, "dataset": "stl-overture-arch-downtown-parent-buildings",
        "provider": PROVIDER, "source_url": SOURCE_URL, "release": release,
        "schema_version_source": schema, "license": LICENSE, "license_url": LICENSE_URL,
        "attribution": ATTRIBUTION, "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
        "aoi_wgs84": report.get("aoiWgs84"), "feature_type": "building",
        "feature_count": len(features),
        "feature_id_sha256": hashlib.sha256("\n".join(sorted(seen)).encode("utf-8")).hexdigest(),
        "geometry_types": sorted(geometry_types),
        "geojson_sha256": hashlib.sha256(canonical).hexdigest(),
        "limitations": [
            "Research-only packaging input; not approved for runtime or production city geometry.",
            "AOI selection is bbox intersection; geometries are not clipped to the AOI polygon.",
            "Overture is conflated with mixed source provenance; preserve every feature sources array.",
            "Missing or anomalous heights are not filled or treated as authoritative.",
            "OSM-linked Overture geometry is not independent positional-accuracy validation.",
            "No geometry repair, simplification, reprojection, or height inference is performed.",
        ],
    }
    return collection, manifest

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    report = json.loads(Path(args.input).read_text(encoding="utf-8"))
    collection, manifest = build_snapshot(report)
    payload = json.dumps(collection, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
    manifest["geojson_sha256"] = hashlib.sha256(payload).hexdigest()
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_bytes(payload)
    Path(args.manifest).write_text(json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
