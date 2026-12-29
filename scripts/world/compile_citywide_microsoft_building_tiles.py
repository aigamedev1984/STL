#!/usr/bin/env python3
"""Compile Microsoft citywide footprints into deterministic local-frame building tiles.

This is a provisional simulation package, not the canonical production world bake.
The temporary HAER locator is an explicit display anchor; changing it later is a
translation-only rebuild. Microsoft ML heights remain low-confidence estimates.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from pyproj import CRS, Transformer
from shapely.affinity import translate
from shapely.geometry import mapping, shape
from shapely.ops import transform as geometry_transform

PREVIEW_ANCHOR = {
    "longitude": -90.184914,
    "latitude": 38.624523,
    "name": "Gateway Arch site-level locator",
    "source": "Library of Congress HAER MO-40",
    "source_url": "https://www.loc.gov/item/mo1124/",
    "limitation": "Temporary simulation anchor only; not the surveyed Gateway Arch leg-midpoint origin.",
}
TARGET_CRS = "EPSG:6344"
SOURCE_CRS = "OGC:CRS84"
DEFAULT_TILE_SIZE_M = 1000.0
MAX_DISPLAY_HEIGHT_M = 150.0


class CitywideBuildingTileError(ValueError):
    """Raised when source snapshots cannot produce a trustworthy tile package."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideBuildingTileError(f"cannot read {path}: {error}") from error
    if not isinstance(value, dict):
        raise CitywideBuildingTileError(f"{path} must contain a JSON object")
    return value


def _read_verified_jsonl(root: Path, asset: dict[str, Any]) -> list[dict[str, Any]]:
    relative = asset.get("path")
    expected = asset.get("compressed_sha256")
    if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise CitywideBuildingTileError("source asset path is unsafe")
    path = root / relative
    raw = path.read_bytes()
    if _sha256(raw) != expected:
        raise CitywideBuildingTileError(f"source checksum mismatch: {relative}")
    records: list[dict[str, Any]] = []
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise CitywideBuildingTileError(f"{relative}:{line_number} is not an object")
                records.append(item)
    except (OSError, EOFError, json.JSONDecodeError) as error:
        raise CitywideBuildingTileError(f"cannot decode {relative}: {error}") from error
    if len(records) != asset.get("feature_count"):
        raise CitywideBuildingTileError(f"source feature count mismatch: {relative}")
    return records


def _write_deterministic_gzip(path: Path, payload: bytes) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            stream.write(payload)
    compressed = path.read_bytes()
    return {
        "file": path.name,
        "sha256": _sha256(compressed),
        "bytes": len(compressed),
        "uncompressed_bytes": len(payload),
        "uncompressed_sha256": _sha256(payload),
        "media_type": "application/gzip",
        "compression": "gzip",
    }


def _height(properties: dict[str, Any]) -> tuple[float | None, str]:
    value = properties.get("height_m")
    if value is None:
        return None, "unknown"
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None, "quarantined_outlier"
    value = float(value)
    if value < 1.0 or value > MAX_DISPLAY_HEIGHT_M:
        return None, "quarantined_outlier"
    return value, "imagery_ml_estimate"


def _transformer() -> tuple[Transformer, float, float]:
    transformer = Transformer.from_crs(
        CRS.from_user_input(SOURCE_CRS),
        CRS.from_user_input(TARGET_CRS),
        always_xy=True,
        allow_ballpark=False,
        only_best=True,
    )
    if not transformer.description or "ballpark" in transformer.description.casefold():
        raise CitywideBuildingTileError("CRS84 to EPSG:6344 requires a non-ballpark coordinate operation")
    anchor_e, anchor_n = transformer.transform(
        PREVIEW_ANCHOR["longitude"], PREVIEW_ANCHOR["latitude"], errcheck=True
    )
    if not all(math.isfinite(value) for value in (anchor_e, anchor_n)):
        raise CitywideBuildingTileError("preview anchor projection is non-finite")
    return transformer, float(anchor_e), float(anchor_n)


def _feature_record(
    feature: dict[str, Any],
    semantic: dict[str, Any] | None,
    transformer: Transformer,
    anchor_e: float,
    anchor_n: float,
    tile_size_m: float,
) -> tuple[dict[str, Any], tuple[int, int], list[float]]:
    feature_id = feature.get("id")
    properties = feature.get("properties") or {}
    if not isinstance(feature_id, str) or not feature_id.startswith("microsoft:global:"):
        raise CitywideBuildingTileError("Microsoft feature must have a stable microsoft:global ID")
    geometry_data = feature.get("geometry")
    if not isinstance(geometry_data, dict):
        raise CitywideBuildingTileError(f"{feature_id} has no geometry")
    try:
        source_geometry = shape(geometry_data)
        if source_geometry.is_empty or not source_geometry.is_valid:
            raise CitywideBuildingTileError(f"{feature_id} has invalid source geometry")
        if source_geometry.geom_type not in {"Polygon", "MultiPolygon"}:
            raise CitywideBuildingTileError(f"{feature_id} has unsupported geometry type")
        projected = geometry_transform(transformer.transform, source_geometry)
        if projected.is_empty or not projected.is_valid:
            raise CitywideBuildingTileError(f"{feature_id} became invalid after projection")
        local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
        representative = local.representative_point()
        tile_x = math.floor(representative.x / tile_size_m)
        tile_y = math.floor(representative.y / tile_size_m)
        bounds = [float(value) for value in local.bounds]
        if not all(math.isfinite(value) for value in bounds):
            raise CitywideBuildingTileError(f"{feature_id} has non-finite local bounds")
    except CitywideBuildingTileError:
        raise
    except Exception as error:
        raise CitywideBuildingTileError(f"{feature_id} geometry conversion failed: {error}") from error

    height_m, height_status = _height(properties)
    semantic = semantic or {}
    semantic_class = semantic.get("semantic_class", "unknown")
    if semantic_class not in {"residential", "non_residential", "ancillary", "unclassified", "unknown"}:
        semantic_class = "unknown"
    source = {
        "provider": properties.get("source_provider", "Microsoft Global ML Building Footprints"),
        "dataset": properties.get("source_collection", "building_footprints"),
        "release": properties.get("source_release"),
        "source_id": properties.get("source_feature_id"),
        "source_tile_quadkey": properties.get("source_tile_quadkey"),
        "license": properties.get("source_license", "CDLA-Permissive-2.0"),
        "capture_date": properties.get("capture_date"),
    }
    record = {
        "id": feature_id,
        "geometry": mapping(local),
        "height": {
            "metres": height_m,
            "method": "imagery_ml_estimate" if height_status == "imagery_ml_estimate" else "unknown",
            "confidence": "low" if height_status == "imagery_ml_estimate" else "unknown",
            "review_state": "unreviewed",
            **({"method_version": "microsoft-global-ml-footprints-2026-11-12"} if height_status == "imagery_ml_estimate" else {}),
        },
        "height_status": height_status,
        "semantic": {
            "class": semantic_class,
            "residential_landuse_context": bool(semantic.get("residential_landuse_context", False)),
            "source": "OpenStreetMap" if semantic.get("osm_building_semantic_match") else None,
            "osm_match": semantic.get("osm_building_semantic_match"),
        },
        "boundary_relation": properties.get("boundary_relation"),
        "provenance": source,
    }
    return record, (tile_x, tile_y), bounds


def compile_citywide_tiles(
    microsoft_features: list[dict[str, Any]],
    semantic_records: list[dict[str, Any]],
    output_dir: Path,
    tile_size_m: float = DEFAULT_TILE_SIZE_M,
) -> dict[str, Any]:
    if isinstance(tile_size_m, bool) or not isinstance(tile_size_m, (int, float)) or not math.isfinite(tile_size_m) or tile_size_m < 250:
        raise CitywideBuildingTileError("tile size must be finite and at least 250 m")
    if not microsoft_features:
        raise CitywideBuildingTileError("Microsoft source snapshot is empty")
    semantic_by_id: dict[str, dict[str, Any]] = {}
    for row in semantic_records:
        key = row.get("microsoft_feature_id")
        if not isinstance(key, str) or key in semantic_by_id:
            raise CitywideBuildingTileError("semantic sidecar IDs must be unique non-empty strings")
        semantic_by_id[key] = row
    if set(semantic_by_id) != {feature.get("id") for feature in microsoft_features}:
        raise CitywideBuildingTileError("semantic sidecar must contain exactly one row per Microsoft footprint")

    transformer, anchor_e, anchor_n = _transformer()
    tile_features: dict[tuple[int, int], list[dict[str, Any]]] = {}
    tile_bounds: dict[tuple[int, int], list[float]] = {}
    height_counts = Counter()
    semantic_counts = Counter()
    context_counts = Counter()
    seen: set[str] = set()
    for feature in microsoft_features:
        feature_id = feature.get("id")
        if feature_id in seen:
            raise CitywideBuildingTileError(f"duplicate Microsoft feature ID: {feature_id}")
        seen.add(feature_id)
        record, tile, bounds = _feature_record(
            feature, semantic_by_id.get(feature_id), transformer, anchor_e, anchor_n, float(tile_size_m)
        )
        tile_features.setdefault(tile, []).append(record)
        existing = tile_bounds.get(tile)
        if existing is None:
            tile_bounds[tile] = [
                tile[0] * float(tile_size_m), tile[1] * float(tile_size_m),
                (tile[0] + 1) * float(tile_size_m), (tile[1] + 1) * float(tile_size_m),
            ]
        height_counts[record["height"]["method"]] += 1
        semantic_counts[record["semantic"]["class"]] += 1
        if record["semantic"]["residential_landuse_context"]:
            context_counts["residential_landuse_context"] += 1

    output_dir.mkdir(parents=True, exist_ok=True)
    tile_index = []
    for tile in sorted(tile_features):
        tx, ty = tile
        tile_id = f"preview-buildings/{tx}/{ty}"
        features = sorted(tile_features[tile], key=lambda item: item["id"])
        payload_obj = {
            "type": "STLPreviewBuildingTile",
            "schema_version": "1.0.0",
            "tile_id": tile_id,
            "tile_size_m": float(tile_size_m),
            "preview_frame": {
                "status": "temporary-simulation-frame-not-production-world-origin",
                "anchor": PREVIEW_ANCHOR,
                "anchor_projected_m": [anchor_e, anchor_n],
                "projected_crs": TARGET_CRS,
                "axis_order": ["east", "north"],
            },
            "feature_count": len(features),
            "features": features,
        }
        payload = (json.dumps(payload_obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        asset = _write_deterministic_gzip(output_dir / "tiles" / f"{tx}_{ty}.json.gz", payload)
        tile_index.append({
            "tile_id": tile_id,
            "tile_x": tx,
            "tile_y": ty,
            "bounds_local_m": tile_bounds[tile],
            "feature_count": len(features),
            "asset": asset,
        })

    raw_index = {
        "type": "STLPreviewBuildingTileIndex",
        "schema_version": "1.0.0",
        "tile_size_m": float(tile_size_m),
        "coordinate_reference": {"projected": TARGET_CRS, "units": "metres", "axis_order": ["east", "north"]},
        "preview_frame": {
            "status": "temporary-simulation-frame-not-production-world-origin",
            "anchor": PREVIEW_ANCHOR,
            "anchor_projected_m": [anchor_e, anchor_n],
            "operation": transformer.description,
            "operation_accuracy_m": None if transformer.accuracy is None or transformer.accuracy < 0 else float(transformer.accuracy),
        },
        "source": {
            "provider": "Microsoft Global ML Building Footprints",
            "release": "2026-11-12",
            "license": "CDLA-Permissive-2.0",
            "attribution": "Microsoft Global ML Building Footprints; Bing Maps imagery contributors",
            "feature_count": len(microsoft_features),
        },
        "semantic_source": {
            "provider": "OpenStreetMap contributors",
            "license": "ODbL-1.0",
            "attribution": "© OpenStreetMap contributors",
            "policy": "Explicit building tags transfer only through mutual unique best matches with IoU >= 0.8; residential landuse remains neighborhood context only.",
        },
        "summary": {
            "feature_count": len(microsoft_features),
            "tile_count": len(tile_index),
            "height_method_counts": dict(sorted(height_counts.items())),
            "semantic_class_counts": dict(sorted(semantic_counts.items())),
            "residential_landuse_context_count": context_counts["residential_landuse_context"],
            "compressed_tile_bytes": sum(tile["asset"]["bytes"] for tile in tile_index),
            "uncompressed_tile_bytes": sum(tile["asset"]["uncompressed_bytes"] for tile in tile_index),
        },
        "tiles": tile_index,
    }
    index_payload = (json.dumps(raw_index, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    index_path = output_dir / "building-tile-index.json"
    index_path.write_bytes(index_payload)
    raw_index["index_sha256"] = _sha256(index_payload)
    (output_dir / "manifest.json").write_text(
        json.dumps(raw_index, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return raw_index


def build_from_snapshots(microsoft_dir: Path, semantic_dir: Path, output_dir: Path, tile_size_m: float) -> dict[str, Any]:
    microsoft_manifest = _read_json(microsoft_dir / "manifest.json")
    semantic_manifest = _read_json(semantic_dir / "manifest.json")
    if microsoft_manifest.get("license") != "CDLA-Permissive-2.0" or microsoft_manifest.get("coordinate_reference_system") != "EPSG:4326":
        raise CitywideBuildingTileError("Microsoft snapshot license or CRS does not match the reviewed source contract")
    if semantic_manifest.get("license") != "ODbL-1.0" or semantic_manifest.get("geometry_included") is not False:
        raise CitywideBuildingTileError("OSM semantic sidecar must be geometry-free ODbL-1.0")
    microsoft = _read_verified_jsonl(microsoft_dir, microsoft_manifest["assets"]["buildings"])
    semantic = _read_verified_jsonl(semantic_dir, semantic_manifest["assets"]["semantic_context"])
    result = compile_citywide_tiles(microsoft, semantic, output_dir, tile_size_m)
    result["source_snapshots"] = {
        "microsoft_manifest_sha256": _sha256((microsoft_dir / "manifest.json").read_bytes()),
        "semantic_manifest_sha256": _sha256((semantic_dir / "manifest.json").read_bytes()),
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--microsoft-dir", type=Path, required=True)
    parser.add_argument("--semantic-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tile-size-m", type=float, default=DEFAULT_TILE_SIZE_M)
    args = parser.parse_args()
    result = build_from_snapshots(args.microsoft_dir, args.semantic_dir, args.output_dir, args.tile_size_m)
    print(json.dumps(result["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
