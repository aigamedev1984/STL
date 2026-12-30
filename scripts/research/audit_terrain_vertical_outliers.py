#!/usr/bin/env python3
"""Correlate large OPR/preview vertical residual clusters with nearby OSM context.

Research-only diagnostic. It preserves OSM identity and tags, uses the same
pinned NADCON5 transform as the terrain pipeline, and never changes terrain.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely.affinity import translate
from shapely.geometry import box, shape
from shapely.ops import transform as transform_geometry, unary_union

from scripts.research.audit_preview_terrain_nodata import DEFAULT_HEADER
from scripts.world.coordinate_transform import build_transform

CONTEXT_TAG_KEYS = {
    "railway", "highway", "bridge", "tunnel", "layer", "man_made",
    "barrier", "natural", "landuse", "waterway", "building", "embankment",
    "cutting", "service", "construction", "covered", "location",
}
WINDOW_RADIUS_M = 30.0
FEATURE_SEARCH_DISTANCE_M = 35.0
MAX_FEATURES_PER_WINDOW = 150


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_osm_export(osm_dir: Path) -> tuple[dict[str, Path], dict[str, Any]]:
    manifest_path = osm_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    paths = {
        "features": osm_dir / "features.geojsonl.gz",
        "relations": osm_dir / "relations.geojsonl.gz",
    }
    for key, path in paths.items():
        expected = manifest["assets"][key]["compressed_sha256"]
        if _sha256(path) != expected:
            raise ValueError(f"OSM export checksum mismatch for {key}")
    return paths, {
        "manifest_sha256": _sha256(manifest_path),
        "source_manifest": manifest.get("source"),
        "asset_hashes": {
            key: manifest["assets"][key]["compressed_sha256"] for key in paths
        },
    }


def _review_windows(report_path: Path) -> list[dict[str, Any]]:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    outliers = (
        report.get("vertical_overlap_comparison_source_minus_preview", {})
        .get("largest_land_residual_outliers", [])
    )
    if not outliers:
        raise ValueError("vertical audit report contains no land residual outliers")
    boxes = [
        box(
            float(item["local_east_m"]) - WINDOW_RADIUS_M,
            float(item["local_north_m"]) - WINDOW_RADIUS_M,
            float(item["local_east_m"]) + WINDOW_RADIUS_M,
            float(item["local_north_m"]) + WINDOW_RADIUS_M,
        )
        for item in outliers[:20]
    ]
    merged = unary_union(boxes)
    clusters = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    clusters.sort(key=lambda item: (item.bounds[0], item.bounds[1]))
    windows = []
    for index, geometry in enumerate(clusters, start=1):
        matching = [
            item for item in outliers[:20]
            if geometry.covers(
                __import__("shapely").geometry.Point(
                    float(item["local_east_m"]), float(item["local_north_m"])
                )
            )
        ]
        windows.append({
            "id": f"vertical_residual_cluster_{index}",
            "geometry": geometry,
            "bounds_local_m": list(geometry.bounds),
            "outlier_count": len(matching),
            "residual_min_m": min(float(item["residual_source_minus_preview_m"]) for item in matching),
            "residual_max_m": max(float(item["residual_source_minus_preview_m"]) for item in matching),
            "outlier_points_local_m": [
                [float(item["local_east_m"]), float(item["local_north_m"])]
                for item in matching
            ],
        })
    return windows


def audit_vertical_outliers(
    osm_export_dir: Path,
    grid_dir: Path,
    vertical_report_path: Path,
    preview_header_path: Path = DEFAULT_HEADER,
    max_distance_m: float = FEATURE_SEARCH_DISTANCE_M,
) -> dict[str, Any]:
    header = json.loads(preview_header_path.read_text(encoding="utf-8"))
    frame = header["preview_frame"]
    anchor_e = float(frame["anchor_easting"])
    anchor_n = float(frame["anchor_northing"])
    windows = _review_windows(vertical_report_path)
    paths, provenance = _load_osm_export(osm_export_dir)
    transformer = build_transform("OGC:CRS84", grid_dir=grid_dir)

    results = []
    seen: set[str] = set()
    for window in windows:
        matches = []
        for key in ("features", "relations"):
            with gzip.open(paths[key], "rt", encoding="utf-8") as source:
                for line in source:
                    feature = json.loads(line)
                    feature_id = str(feature.get("id", ""))
                    if not feature_id or feature_id in seen:
                        continue
                    geometry_json = feature.get("geometry")
                    if not geometry_json:
                        continue
                    tags = (feature.get("properties") or {}).get("tags") or {}
                    if not isinstance(tags, dict) or not any(tag in CONTEXT_TAG_KEYS for tag in tags):
                        continue
                    try:
                        projected = transform_geometry(transformer.transform, shape(geometry_json))
                    except Exception:
                        continue
                    local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
                    if local.is_empty:
                        continue
                    distance = float(local.distance(window["geometry"]))
                    if distance > max_distance_m:
                        continue
                    seen.add(feature_id)
                    matches.append({
                        "feature_id": feature_id,
                        "source_object_id": (feature.get("properties") or {}).get("source_object_id"),
                        "geometry_type": local.geom_type,
                        "distance_to_review_window_m": distance,
                        "tags": {key: tags[key] for key in sorted(tags) if key in CONTEXT_TAG_KEYS},
                        "bounds_local_m": list(local.bounds),
                    })
        matches.sort(key=lambda item: (item["distance_to_review_window_m"], item["feature_id"]))
        results.append({
            "id": window["id"],
            "bounds_local_m": window["bounds_local_m"],
            "outlier_count": window["outlier_count"],
            "residual_range_m": [window["residual_min_m"], window["residual_max_m"]],
            "outlier_points_local_m": window["outlier_points_local_m"],
            "nearby_feature_count": len(matches),
            "features_truncated": len(matches) > MAX_FEATURES_PER_WINDOW,
            "features": matches[:MAX_FEATURES_PER_WINDOW],
        })

    return {
        "schema_version": "1.0.0",
        "status": "completed",
        "research_only": True,
        "source": {
            "name": "OpenStreetMap citywide export snapshot",
            "license": "ODbL-1.0",
            "export_provenance": provenance,
            "coordinate_operation": getattr(transformer, "description", None),
            "transform_accuracy_m": getattr(transformer, "accuracy", None),
        },
        "vertical_audit_report_sha256": _sha256(vertical_report_path),
        "preview_header_sha256": _sha256(preview_header_path),
        "anchor_projected_m": [anchor_e, anchor_n],
        "window_radius_m": WINDOW_RADIUS_M,
        "feature_search_distance_m": max_distance_m,
        "windows": results,
        "interpretation": [
            "Nearby OSM tags are contextual clues, not surveyed proof of the cause of an elevation residual.",
            "Absence of an OSM feature does not establish that no wall, tunnel, railway structure, or terrain change exists.",
            "No terrain values or production assets are modified.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm-export-dir", type=Path, required=True)
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--vertical-report", type=Path, default=Path("artifacts/terrain-water-grade-audit.json"))
    parser.add_argument("--preview-header", type=Path, default=DEFAULT_HEADER)
    parser.add_argument("--max-distance-m", type=float, default=FEATURE_SEARCH_DISTANCE_M)
    parser.add_argument("--report", type=Path, default=Path("artifacts/terrain-vertical-outlier-context.json"))
    args = parser.parse_args()
    result = audit_vertical_outliers(
        args.osm_export_dir, args.grid_dir, args.vertical_report,
        args.preview_header, args.max_distance_m,
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    args.report.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
