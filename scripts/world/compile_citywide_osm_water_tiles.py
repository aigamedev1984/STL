#!/usr/bin/env python3
"""Compile the full citywide OSM water inventory into local 500 m runtime tiles."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from pyproj import Transformer
from shapely.affinity import translate
from shapely.geometry import GeometryCollection, LineString, MultiLineString, MultiPolygon, Polygon, box, mapping, shape
from shapely import transform as shapely_transform

from scripts.world.compile_citywide_microsoft_building_tiles import (
    DEFAULT_TILE_SIZE_M, PREVIEW_ANCHOR, TARGET_CRS, _transformer,
)

PROVIDER = "OpenStreetMap contributors"
LICENSE = "ODbL-1.0"
SCHEMA_VERSION = "1.0.0"
CATEGORIES = {"river", "stream", "canal", "drainage", "lake", "pond", "reservoir", "basin", "other_water"}
TAG_KEYS = ("waterway", "water", "landuse", "leisure", "natural", "name", "width", "intermittent", "seasonal", "boat", "access", "operator", "ele")


class CitywideWaterError(ValueError):
    """Raised when water source geometry cannot be compiled safely."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _safe_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative:
        raise CitywideWaterError("source asset path must be non-empty")
    path = PurePosixPath(relative)
    if path.is_absolute() or "\\" in relative or any(part in {"", ".", ".."} for part in path.parts):
        raise CitywideWaterError("source asset path must not contain traversal")
    resolved_root = root.resolve()
    resolved = (resolved_root / relative).resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as error:
        raise CitywideWaterError("source asset escapes its directory") from error
    return resolved


def read_osm_source(source_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        manifest = json.loads((source_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideWaterError(f"cannot read OSM source manifest: {error}") from error
    if manifest.get("provider") != PROVIDER or manifest.get("license") != LICENSE:
        raise CitywideWaterError("expected OSM source with ODbL-1.0 provenance")
    asset = (manifest.get("assets") or {}).get("features") or {}
    path = _safe_path(source_dir, asset.get("path"))
    compressed = path.read_bytes()
    if _sha256(compressed) != asset.get("compressed_sha256"):
        raise CitywideWaterError("OSM source feature archive checksum mismatch")
    features: list[dict[str, Any]] = []
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                feature = json.loads(line)
                if not isinstance(feature, dict):
                    raise CitywideWaterError(f"OSM source line {line_number} is not a feature object")
                features.append(feature)
    except (OSError, EOFError, json.JSONDecodeError) as error:
        raise CitywideWaterError(f"cannot decode OSM source features: {error}") from error
    if len(features) != asset.get("feature_count"):
        raise CitywideWaterError("OSM source feature count differs from its manifest")
    return manifest, features


def classify_water(tags: dict[str, Any], geometry_role: str) -> str | None:
    """Classify explicitly mapped water polygons and waterway lines separately."""
    waterway = str(tags.get("waterway") or "").strip().casefold()
    water = str(tags.get("water") or "").strip().casefold()
    natural = str(tags.get("natural") or "").strip().casefold()
    landuse = str(tags.get("landuse") or "").strip().casefold()
    if geometry_role == "line":
        return {
            "river": "river", "canal": "canal", "stream": "stream",
            "tidal_channel": "river", "drain": "drainage", "ditch": "drainage",
            "fairway": "canal",
        }.get(waterway)
    if geometry_role != "area":
        return None
    if natural == "wetland" or tags.get("wetland"):
        return None
    if str(tags.get("leisure") or "").strip().casefold() == "swimming_pool" or waterway == "dock":
        return "other_water"
    if landuse == "reservoir" or water == "reservoir":
        return "reservoir"
    if landuse == "basin" or water == "basin":
        return "basin"
    if natural != "water" and not water and waterway != "riverbank":
        return None
    if water in {"river", "oxbow"}:
        return "river"
    if water in {"canal", "lock"}:
        return "canal"
    if water in {"pond"}:
        return "pond"
    if water in {"lake"}:
        return "lake"
    if water in {"reservoir"}:
        return "reservoir"
    if water in {"basin"}:
        return "basin"
    if water in {"stream", "ditch"}:
        return "stream" if water == "stream" else "drainage"
    return "other_water"


def _polygon_parts(geometry: Any) -> list[Polygon]:
    if isinstance(geometry, Polygon):
        return [geometry] if not geometry.is_empty and geometry.area > 1e-6 else []
    if isinstance(geometry, MultiPolygon):
        return [part for part in geometry.geoms if not part.is_empty and part.area > 1e-6]
    if isinstance(geometry, GeometryCollection) or hasattr(geometry, "geoms"):
        parts: list[Polygon] = []
        for child in geometry.geoms:
            parts.extend(_polygon_parts(child))
        return parts
    return []


def _write_gzip(path: Path, payload: bytes) -> dict[str, Any]:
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
        "compression": "gzip",
        "media_type": "application/gzip",
    }


def compile_water_tiles(
    features: Iterable[dict[str, Any]],
    output_dir: Path,
    transformer: Transformer,
    anchor_e: float,
    anchor_n: float,
    source_sha256: str,
    tile_size_m: float = DEFAULT_TILE_SIZE_M,
) -> dict[str, Any]:
    if not math.isfinite(tile_size_m) or tile_size_m < 250:
        raise CitywideWaterError("tile size must be finite and at least 250 m")
    if not all(math.isfinite(value) for value in (anchor_e, anchor_n)):
        raise CitywideWaterError("projected preview anchor must be finite")
    if not isinstance(source_sha256, str) or len(source_sha256) != 64:
        raise CitywideWaterError("source snapshot SHA-256 is required")

    features = list(features)
    scanned_role_counts: Counter[str] = Counter(str((feature.get("properties") or {}).get("geometry_role") or "unknown") for feature in features)
    water_tagged_feature_count = sum(
        1 for feature in features
        if isinstance((feature.get("properties") or {}).get("tags"), dict)
        and (
            (feature.get("properties") or {}).get("tags", {}).get("waterway")
            or (feature.get("properties") or {}).get("tags", {}).get("water")
            or (feature.get("properties") or {}).get("tags", {}).get("wetland")
            or (feature.get("properties") or {}).get("tags", {}).get("natural") in {"water", "wetland"}
            or (feature.get("properties") or {}).get("tags", {}).get("landuse") in {"reservoir", "basin"}
            or (feature.get("properties") or {}).get("tags", {}).get("leisure") == "swimming_pool"
        )
    )
    tile_records: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    tile_bounds: dict[tuple[int, int], list[float]] = {}
    source_ids: set[str] = set()
    source_counts: Counter[str] = Counter()
    fragment_counts: Counter[str] = Counter()
    for feature in features:
        properties = feature.get("properties") or {}
        if properties.get("geometry_role") not in {"area", "line"}:
            continue
        tags = properties.get("tags") or {}
        if not isinstance(tags, dict):
            continue
        role = properties.get("geometry_role")
        category = classify_water(tags, role)
        if category is None:
            continue
        source_id = properties.get("source_feature_id") or feature.get("id")
        if not isinstance(source_id, str) or not source_id.startswith("osm:"):
            raise CitywideWaterError("water feature is missing a stable OSM source feature ID")
        if source_id in source_ids:
            raise CitywideWaterError(f"duplicate water source feature: {source_id}")
        source_ids.add(source_id)
        geometry_data = feature.get("geometry")
        if not isinstance(geometry_data, dict):
            raise CitywideWaterError(f"{source_id} has no polygon geometry")
        try:
            source_geometry = shape(geometry_data)
            if source_geometry.is_empty or not source_geometry.is_valid:
                raise CitywideWaterError(f"{source_id} has invalid source geometry")
            projected = shapely_transform(source_geometry, transformer.transform, interleaved=False)
            if projected.is_empty or not projected.is_valid:
                raise CitywideWaterError(f"{source_id} became invalid after projection")
            render_width_m = None
            width_source = None
            if role == "line":
                if projected.geom_type not in {"LineString", "MultiLineString"}:
                    raise CitywideWaterError(f"{source_id} waterway is not linear")
                raw_width = str(tags.get("width") or "").strip().lower().replace("meters", "").replace("meter", "").replace("m", "").strip()
                try:
                    parsed_width = float(raw_width) if raw_width else float("nan")
                except ValueError:
                    parsed_width = float("nan")
                defaults = {"river": 12.0, "canal": 8.0, "stream": 2.0, "drainage": 1.5}
                if math.isfinite(parsed_width) and 0.5 <= parsed_width <= 500.0:
                    render_width_m = parsed_width
                    width_source = "osm_width_tag"
                else:
                    render_width_m = defaults[category]
                    width_source = "cartographic_default_estimate"
                projected = projected.buffer(render_width_m / 2.0, cap_style="round", join_style="round")
            elif projected.geom_type not in {"Polygon", "MultiPolygon"}:
                raise CitywideWaterError(f"{source_id} water area is not polygonal")
            if projected.is_empty or not projected.is_valid:
                raise CitywideWaterError(f"{source_id} water corridor became invalid after buffering")
            local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
        except CitywideWaterError:
            raise
        except Exception as error:
            raise CitywideWaterError(f"{source_id} projection failed: {error}") from error
        west, south, east, north = local.bounds
        min_x = math.floor(west / tile_size_m)
        max_x = math.floor((east - 1e-8) / tile_size_m)
        min_y = math.floor(south / tile_size_m)
        max_y = math.floor((north - 1e-8) / tile_size_m)
        tags_out = {key: str(tags[key]) for key in TAG_KEYS if tags.get(key) is not None}
        source_counts[category] += 1
        for tile_x in range(min_x, max_x + 1):
            for tile_y in range(min_y, max_y + 1):
                bounds = [
                    tile_x * tile_size_m, tile_y * tile_size_m,
                    (tile_x + 1) * tile_size_m, (tile_y + 1) * tile_size_m,
                ]
                clipped = local.intersection(box(*bounds))
                parts = sorted(_polygon_parts(clipped), key=lambda part: (part.bounds, part.area))
                if not parts:
                    continue
                tile = (tile_x, tile_y)
                tile_bounds[tile] = bounds
                for part_index, part in enumerate(parts):
                    if not part.is_valid:
                        raise CitywideWaterError(f"{source_id} produced invalid tile fragment")
                    fragment_id = f"{source_id}@{tile_x}/{tile_y}/{part_index}"
                    tile_records[tile].append({
                        "fragment_id": fragment_id,
                        "source_feature_id": source_id,
                        "category": category,
                        "name": tags_out.get("name"),
                        "tags": tags_out,
                        "render_width_m": render_width_m,
                        "width_source": width_source,
                        "geometry": mapping(part),
                    })
                    fragment_counts[category] += 1

    if not tile_records:
        raise CitywideWaterError("OSM source contains no supported water features")
    output_dir.mkdir(parents=True, exist_ok=True)
    tile_root = output_dir / "tiles"
    tile_root.mkdir(parents=True, exist_ok=True)
    for stale in tile_root.glob("*.json.gz"):
        stale.unlink()

    tiles = []
    for tile_x, tile_y in sorted(tile_records):
        tile_id = f"water/{tile_x}/{tile_y}"
        records = sorted(tile_records[(tile_x, tile_y)], key=lambda row: row["fragment_id"])
        payload = {
            "type": "STLCitywideWaterTile",
            "schema_version": SCHEMA_VERSION,
            "tile_id": tile_id,
            "tile_size_m": float(tile_size_m),
            "preview_frame": {
                "status": "temporary-simulation-frame-not-production-world-origin",
                "anchor_projected_m": [anchor_e, anchor_n],
                "projected_crs": TARGET_CRS,
                "axis_order": ["east", "north"],
            },
            "feature_count": len(records),
            "features": records,
        }
        data = _canonical(payload) + b"\n"
        asset = _write_gzip(tile_root / f"water_{tile_x}_{tile_y}.json.gz", data)
        asset["file"] = f"tiles/{asset['file']}"
        tiles.append({
            "tile_id": tile_id,
            "tile_x": tile_x,
            "tile_y": tile_y,
            "bounds_local_m": tile_bounds[(tile_x, tile_y)],
            "feature_count": len(records),
            "asset": asset,
        })

    index = {
        "type": "STLCitywideWaterTileIndex",
        "schema_version": SCHEMA_VERSION,
        "tile_size_m": float(tile_size_m),
        "coordinate_reference": {"projected": TARGET_CRS, "units": "metres", "axis_order": ["east", "north"]},
        "preview_frame": {
            "status": "temporary-simulation-frame-not-production-world-origin",
            "anchor_projected_m": [anchor_e, anchor_n],
            "operation": transformer.description,
            "operation_accuracy_m": None if transformer.accuracy is None or transformer.accuracy < 0 else float(transformer.accuracy),
        },
        "source": {
            "provider": PROVIDER,
            "license": LICENSE,
            "attribution": "© OpenStreetMap contributors",
            "source_snapshot_sha256": source_sha256,
            "tag_policy": "Mapped water polygons are retained as source geometry; waterway centerlines are buffered using explicit OSM width where plausible, otherwise a documented cartographic default estimate.",
        },
        "summary": {
            "source_feature_count": len(source_ids),
            "scanned_feature_count": len(features),
            "scanned_geometry_role_counts": dict(sorted(scanned_role_counts.items())),
            "water_tagged_feature_count": water_tagged_feature_count,
            "fragment_count": sum(len(rows) for rows in tile_records.values()),
            "tile_count": len(tiles),
            "source_feature_counts_by_category": dict(sorted(source_counts.items())),
            "fragment_counts_by_category": dict(sorted(fragment_counts.items())),
            "compressed_tile_bytes": sum(tile["asset"]["bytes"] for tile in tiles),
        },
        "tiles": tiles,
    }
    index_bytes = (json.dumps(index, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    (output_dir / "water-tile-index.json").write_bytes(index_bytes)
    index["index_sha256"] = _sha256(index_bytes)
    (output_dir / "manifest.json").write_text(
        json.dumps(index, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return index


def validate_water_tiles(root: Path) -> dict[str, Any]:
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        index_path = root / "water-tile-index.json"
        index_bytes = index_path.read_bytes()
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideWaterError(f"cannot read water package index: {error}") from error
    if _sha256(index_bytes) != manifest.get("index_sha256"):
        raise CitywideWaterError("water index checksum mismatch")
    index = json.loads(index_bytes)
    if (
        manifest.get("type") != "STLCitywideWaterTileIndex"
        or manifest.get("schema_version") != SCHEMA_VERSION
        or manifest.get("tiles") != index.get("tiles")
        or manifest.get("summary") != index.get("summary")
        or manifest.get("source", {}).get("license") != LICENSE
        or index.get("source", {}).get("license") != LICENSE
        or index.get("coordinate_reference", {}).get("projected") != TARGET_CRS
        or index.get("preview_frame", {}).get("status") != "temporary-simulation-frame-not-production-world-origin"
    ):
        raise CitywideWaterError("water manifest/index contract is invalid")
    tiles = index.get("tiles")
    if not isinstance(tiles, list) or not tiles or len(tiles) != index["summary"].get("tile_count"):
        raise CitywideWaterError("water tile list is empty or inconsistent")
    seen_tiles: set[str] = set()
    seen_fragments: set[str] = set()
    category_counts: Counter[str] = Counter()
    fragment_count = 0
    for tile in tiles:
        tile_id = tile.get("tile_id")
        if not isinstance(tile_id, str) or tile_id in seen_tiles:
            raise CitywideWaterError("duplicate or invalid water tile ID")
        seen_tiles.add(tile_id)
        asset = tile.get("asset") or {}
        relative = asset.get("file")
        path = _safe_path(root, relative)
        compressed = path.read_bytes()
        if len(compressed) != asset.get("bytes") or _sha256(compressed) != asset.get("sha256"):
            raise CitywideWaterError(f"{tile_id} compressed asset integrity failure")
        try:
            raw = gzip.decompress(compressed)
        except OSError as error:
            raise CitywideWaterError(f"{tile_id} gzip payload is invalid") from error
        if len(raw) != asset.get("uncompressed_bytes") or _sha256(raw) != asset.get("uncompressed_sha256"):
            raise CitywideWaterError(f"{tile_id} uncompressed asset integrity failure")
        payload = json.loads(raw)
        if (
            payload.get("type") != "STLCitywideWaterTile"
            or payload.get("schema_version") != SCHEMA_VERSION
            or payload.get("tile_id") != tile_id
            or payload.get("feature_count") != tile.get("feature_count")
            or len(payload.get("features", [])) != tile.get("feature_count")
        ):
            raise CitywideWaterError(f"{tile_id} payload identity or feature count is invalid")
        bounds = tile.get("bounds_local_m")
        if not isinstance(bounds, list) or len(bounds) != 4 or not all(math.isfinite(value) for value in bounds):
            raise CitywideWaterError(f"{tile_id} has invalid tile bounds")
        for feature in payload["features"]:
            fragment_id = feature.get("fragment_id")
            source_id = feature.get("source_feature_id")
            category = feature.get("category")
            if (
                not isinstance(fragment_id, str) or fragment_id in seen_fragments
                or not isinstance(source_id, str) or not source_id.startswith("osm:")
                or category not in CATEGORIES
                or not isinstance(feature.get("tags"), dict)
                or not isinstance(feature.get("geometry"), dict)
            ):
                raise CitywideWaterError(f"{tile_id} contains an invalid water fragment")
            seen_fragments.add(fragment_id)
            geometry = shape(feature["geometry"])
            if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
                raise CitywideWaterError(f"{fragment_id} has invalid polygon geometry")
            west, south, east, north = geometry.bounds
            if west < bounds[0] - 1e-5 or south < bounds[1] - 1e-5 or east > bounds[2] + 1e-5 or north > bounds[3] + 1e-5:
                raise CitywideWaterError(f"{fragment_id} extends beyond its owning tile")
            category_counts[category] += 1
            fragment_count += 1
    if fragment_count != index["summary"].get("fragment_count"):
        raise CitywideWaterError("water aggregate fragment count mismatch")
    if dict(sorted(category_counts.items())) != index["summary"].get("fragment_counts_by_category"):
        raise CitywideWaterError("water category fragment counts mismatch")
    return {
        "status": "passed",
        "tile_count": len(tiles),
        "fragment_count": fragment_count,
        "source_feature_count": index["summary"]["source_feature_count"],
        "fragment_counts_by_category": dict(sorted(category_counts.items())),
    }


def build_from_source(source_dir: Path, output_dir: Path, tile_size_m: float = DEFAULT_TILE_SIZE_M) -> dict[str, Any]:
    source_manifest, features = read_osm_source(source_dir)
    transformer, anchor_e, anchor_n = _transformer()
    source_hash = str((source_manifest.get("source") or {}).get("sha256") or "")
    return compile_water_tiles(features, output_dir, transformer, anchor_e, anchor_n, source_hash, tile_size_m)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tile-size-m", type=float, default=DEFAULT_TILE_SIZE_M)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.validate_only:
        result = validate_water_tiles(args.output_dir)
    else:
        build_from_source(args.input_dir, args.output_dir, args.tile_size_m)
        result = validate_water_tiles(args.output_dir)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
