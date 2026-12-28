#!/usr/bin/env python3
"""Export deterministic Overture road centerlines with provenance."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
PROVIDER = "Overture Maps Foundation"
LICENSE = "ODbL-1.0"
LICENSE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"
ATTRIBUTION = "© Overture Maps Foundation; includes data from OpenStreetMap contributors and other sources."

def build_snapshot(report):
    if report.get("collection", {}).get("license") != LICENSE:
        raise ValueError("Expected reviewed ODbL-1.0 license.")
    release = report.get("release")
    if not isinstance(release, str) or not release:
        raise ValueError("Pinned release is required.")
    audits = report.get("features")
    if not isinstance(audits, list) or not audits:
        raise ValueError("Road inventory is empty.")
    features, seen, kinds = [], set(), set()
    for item in sorted(audits, key=lambda row: str(row.get("id") or "")):
        fid = item.get("id")
        if not isinstance(fid, str) or not fid or fid in seen:
            raise ValueError("Road IDs must be non-empty and unique.")
        seen.add(fid)
        geometry = item.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") not in ("LineString", "MultiLineString"):
            raise ValueError("Road geometry must be a line.")
        lines = [geometry.get("coordinates")] if geometry["type"] == "LineString" else geometry.get("coordinates")
        if not isinstance(lines, list) or not lines:
            raise ValueError("Road geometry has no coordinate paths.")
        for line in lines:
            if not isinstance(line, list) or len(line) < 2:
                raise ValueError("Every centerline needs at least two positions.")
            for point in line:
                if not isinstance(point, (list, tuple)) or len(point) < 2 or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) for v in point[:2]
                ):
                    raise ValueError("Road coordinates must be numeric longitude/latitude pairs.")
        kinds.add(geometry["type"])
        properties = {
            "name": item.get("name"), "road_class": item.get("class") or "unknown",
            "road_subclass": item.get("subclass"), "width_rules": item.get("widthRules"),
            "road_flags": item.get("roadFlags"), "sources": item.get("sources") or [],
            "connectors": item.get("connectors") or [], "source_provider": PROVIDER,
            "source_release": release,
        }
        features.append({"type": "Feature", "id": fid, "properties": properties, "geometry": geometry})
    collection = {"type": "FeatureCollection", "features": features}
    payload = json.dumps(collection, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode() + b"\n"
    manifest = {
        "schema_version": 1, "dataset": "stl-overture-downtown-road-segments",
        "provider": PROVIDER, "release": release, "source_schema_version": report.get("schemaVersion"),
        "license": LICENSE, "license_url": LICENSE_URL, "attribution": ATTRIBUTION,
        "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)", "aoi_wgs84": report.get("aoiWgs84"),
        "feature_type": "transportation/segment subtype=road", "feature_count": len(features),
        "feature_id_sha256": hashlib.sha256("\n".join(sorted(seen)).encode()).hexdigest(),
        "geometry_types": sorted(kinds), "geojson_sha256": hashlib.sha256(payload).hexdigest(),
        "limitations": report.get("limitations", []),
    }
    return collection, manifest

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    collection, manifest = build_snapshot(json.loads(Path(args.input).read_text(encoding="utf-8")))
    payload = json.dumps(collection, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode() + b"\n"
    manifest["geojson_sha256"] = hashlib.sha256(payload).hexdigest()
    for path in (args.output, args.manifest):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_bytes(payload)
    Path(args.manifest).write_text(json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
