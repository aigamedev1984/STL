#!/usr/bin/env python3
"""Build a clearly provisional, local-metre display layer from pinned Overture buildings.

This is a renderer preview product, not the canonical STL world dataset. It uses
the Library of Congress HAER site locator only as a temporary display anchor;
that locator is not the surveyed midpoint between the Arch legs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

PREVIEW_ANCHOR = {
    "longitude": -90.184914,
    "latitude": 38.624523,
    "name": "Gateway Arch site-level locator",
    "source": "Library of Congress HAER MO-40",
    "source_url": "https://www.loc.gov/item/mo1124/",
    "limitation": "Site locator only; not the Gateway Arch leg-midpoint survey origin.",
}
TARGET_CRS = "EPSG:6344"
MAX_DISPLAY_HEIGHT_M = 150.0


class PreviewBuildError(ValueError):
    """Raised when a provisional preview layer cannot be built safely."""


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise PreviewBuildError(f"{label} must be a finite number")
    return float(value)


def _transform_position(position: Any, transformer: Any, anchor_e: float, anchor_n: float) -> list[float]:
    if not isinstance(position, (list, tuple)) or len(position) < 2:
        raise PreviewBuildError("source geometry positions must contain longitude and latitude")
    lon = _finite(position[0], "longitude")
    lat = _finite(position[1], "latitude")
    if not -180 <= lon <= 180 or not -90 <= lat <= 90:
        raise PreviewBuildError("source longitude/latitude is outside valid geographic bounds")
    try:
        east, north = transformer.transform(lon, lat, errcheck=True)
    except Exception as exc:
        raise PreviewBuildError(f"coordinate transformation failed: {exc}") from exc
    east, north = _finite(east, "projected easting"), _finite(north, "projected northing")
    return [east - anchor_e, north - anchor_n]


def _walk_coordinates(value: Any, depth: int, transformer: Transformer, anchor_e: float, anchor_n: float) -> Any:
    if depth == 0:
        return _transform_position(value, transformer, anchor_e, anchor_n)
    if not isinstance(value, list) or not value:
        raise PreviewBuildError("geometry coordinate arrays must be non-empty")
    return [_walk_coordinates(child, depth - 1, transformer, anchor_e, anchor_n) for child in value]


def _geometry(geometry: Any, transformer: Transformer, anchor_e: float, anchor_n: float) -> dict:
    if not isinstance(geometry, dict):
        raise PreviewBuildError("building geometry is required")
    depths = {"Polygon": 2, "MultiPolygon": 3}
    kind = geometry.get("type")
    if kind not in depths:
        raise PreviewBuildError("only Polygon and MultiPolygon building geometry is supported")
    coordinates = _walk_coordinates(geometry.get("coordinates"), depths[kind], transformer, anchor_e, anchor_n)
    polygons = [coordinates] if kind == "Polygon" else coordinates
    for polygon in polygons:
        if not polygon or any(len(ring) < 4 or ring[0] != ring[-1] for ring in polygon):
            raise PreviewBuildError("building polygon rings must be closed and contain at least four positions")
    return {"type": kind, "coordinates": coordinates}


def build_preview_layer(collection: dict, source_manifest: dict) -> dict:
    try:
        import pyproj
        from pyproj import CRS, Transformer
    except ImportError as exc:
        raise PreviewBuildError("install pyproj==3.8.0 to build the geographic preview layer") from exc
    if collection.get("type") != "FeatureCollection" or not isinstance(collection.get("features"), list):
        raise PreviewBuildError("input must be a GeoJSON FeatureCollection")
    if source_manifest.get("license") != "ODbL-1.0":
        raise PreviewBuildError("expected the reviewed Overture ODbL-1.0 source license")
    release = source_manifest.get("release")
    if not isinstance(release, str) or not release:
        raise PreviewBuildError("pinned source release is required")

    source_crs = CRS.from_user_input("OGC:CRS84")
    target_crs = CRS.from_user_input(TARGET_CRS)
    transformer = Transformer.from_crs(source_crs, target_crs, always_xy=True, allow_ballpark=False, only_best=True)
    if not transformer.description or "ballpark" in transformer.description.lower():
        raise PreviewBuildError("a non-ballpark coordinate operation is required")
    anchor_e, anchor_n = transformer.transform(
        PREVIEW_ANCHOR["longitude"], PREVIEW_ANCHOR["latitude"], errcheck=True
    )
    anchor_e, anchor_n = _finite(anchor_e, "preview anchor easting"), _finite(anchor_n, "preview anchor northing")

    features = []
    seen = set()
    tagged_count = 0
    quarantined_count = 0
    for item in sorted(collection["features"], key=lambda feature: str(feature.get("id", ""))):
        feature_id = item.get("id")
        if not isinstance(feature_id, str) or not feature_id or feature_id in seen:
            raise PreviewBuildError("building IDs must be non-empty and unique")
        seen.add(feature_id)
        properties = item.get("properties") or {}
        geometry = _geometry(item.get("geometry"), transformer, anchor_e, anchor_n)
        raw_height = properties.get("height_m")
        display_height = None
        height_status = "unknown"
        if raw_height is not None:
            try:
                candidate = _finite(raw_height, f"{feature_id}.height_m")
            except PreviewBuildError:
                candidate = math.nan
            if math.isfinite(candidate) and 1.0 <= candidate <= MAX_DISPLAY_HEIGHT_M:
                display_height = candidate
                height_status = "source_tagged_unvalidated"
                tagged_count += 1
            else:
                height_status = "quarantined_outlier"
                quarantined_count += 1
        features.append({
            "id": feature_id,
            "geometry": geometry,
            "height_m": display_height,
            "height_status": height_status,
            "raw_height_m": raw_height,
            "num_floors": properties.get("num_floors"),
            "roof_shape": properties.get("roof_shape"),
            "subtype": properties.get("subtype"),
            "sources": properties.get("sources") or [],
        })

    canonical = json.dumps(features, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    accuracy = transformer.accuracy
    return {
        "type": "STLPreviewBuildingLayer",
        "schema_version": "0.1.0",
        "feature_count": len(features),
        "height_tagged_count": tagged_count,
        "height_unknown_count": sum(1 for item in features if item["height_status"] == "unknown"),
        "height_quarantined_count": quarantined_count,
        "coordinate_reference": {"source": "OGC:CRS84", "projected": TARGET_CRS, "units": "metres", "axis_order": ["east", "north"]},
        "preview_frame": {
            "anchor": PREVIEW_ANCHOR,
            "anchor_projected_m": [anchor_e, anchor_n],
            "operation": transformer.description,
            "operation_accuracy_m": None if accuracy is None or accuracy < 0 else float(accuracy),
            "pyproj_version": pyproj.__version__,
            "status": "temporary-display-frame-not-production-world-origin",
        },
        "source": {
            "provider": source_manifest.get("provider"),
            "release": release,
            "schema_version": source_manifest.get("schema_version_source"),
            "license": source_manifest.get("license"),
            "license_url": source_manifest.get("license_url"),
            "attribution": source_manifest.get("attribution"),
            "source_url": source_manifest.get("source_url"),
            "source_geojson_sha256": source_manifest.get("geojson_sha256"),
        },
        "height_policy": "Only explicit 1–150 m source tags are extruded. They are unvalidated display values, not accepted building heights. Missing heights remain footprints; outliers are quarantined.",
        "geometry_policy": "Original Overture polygons are transformed to the temporary local frame without clipping, repair, simplification, or topology edits.",
        "feature_payload_sha256": hashlib.sha256(canonical).hexdigest(),
        "features": features,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Overture GeoJSON FeatureCollection")
    parser.add_argument("--manifest", required=True, help="Overture source manifest")
    parser.add_argument("--output", required=True, help="Runtime preview JSON output")
    args = parser.parse_args()
    collection = json.loads(Path(args.input).read_text(encoding="utf-8"))
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    result = build_preview_layer(collection, manifest)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("feature_count", "height_tagged_count", "height_unknown_count", "height_quarantined_count", "feature_payload_sha256")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
