#!/usr/bin/env python3
"""Compile OSM highway ways into deterministic 500 m road tiles and topology sidecars.

Road render fragments and the source node graph are separate assets. Geometry is
projected into the same provisional EPSG:6344 frame as the citywide building
tiles; the full source way is clipped only after projection, so adjacent tile
fragments share exact source-derived seam coordinates.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

from pyproj import CRS
from shapely.affinity import translate
from shapely.geometry import GeometryCollection, LineString, MultiLineString, box, mapping, shape
from shapely import transform as geometry_transform

from scripts.world.compile_citywide_microsoft_building_tiles import (
    DEFAULT_TILE_SIZE_M, PREVIEW_ANCHOR, TARGET_CRS, _transformer,
)

SOURCE_PROVIDER = "OpenStreetMap contributors"
SOURCE_LICENSE = "ODbL-1.0"
SCHEMA_VERSION = "1.0.0"
NODE_POSITION_TOLERANCE_M = 0.05
TAG_KEYS = (
    "name", "name:en", "official_name", "ref", "highway", "surface", "smoothness",
    "lanes", "width", "maxspeed", "oneway", "access", "vehicle", "motor_vehicle",
    "foot", "bicycle", "bridge", "tunnel", "layer", "junction", "sidewalk",
    "cycleway", "lit", "service", "construction", "destination", "turn:lanes",
)


class CitywideRoadTileError(ValueError):
    """Raised when OSM roads cannot be compiled without losing source fidelity."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _safe_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative:
        raise CitywideRoadTileError("asset path must be a non-empty relative path")
    path = PurePosixPath(relative)
    if path.is_absolute() or "\\" in relative or any(part in {"", ".", ".."} for part in path.parts):
        raise CitywideRoadTileError("asset path must not be absolute or contain traversal")
    resolved_root = root.resolve()
    resolved = (resolved_root / relative).resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as error:
        raise CitywideRoadTileError("asset path escapes package directory") from error
    return resolved


def _read_source_manifest(source_dir: Path) -> dict[str, Any]:
    try:
        manifest = json.loads((source_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideRoadTileError(f"cannot read OSM source manifest: {error}") from error
    if manifest.get("license") != SOURCE_LICENSE or manifest.get("provider") != SOURCE_PROVIDER:
        raise CitywideRoadTileError("expected OpenStreetMap source with ODbL-1.0 license")
    return manifest


def _iter_source_features(source_dir: Path, manifest: dict[str, Any]):
    asset = (manifest.get("assets") or {}).get("features") or {}
    relative = asset.get("path")
    path = _safe_path(source_dir, relative)
    compressed = path.read_bytes()
    if _sha256(compressed) != asset.get("compressed_sha256"):
        raise CitywideRoadTileError("OSM feature source compressed SHA-256 mismatch")
    count = 0
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    feature = json.loads(line)
                except json.JSONDecodeError as error:
                    raise CitywideRoadTileError(f"invalid source feature JSON at line {line_number}") from error
                if not isinstance(feature, dict):
                    raise CitywideRoadTileError(f"source feature at line {line_number} is not an object")
                count += 1
                yield feature
    except (OSError, EOFError) as error:
        raise CitywideRoadTileError(f"cannot decompress OSM source features: {error}") from error
    if count != asset.get("feature_count"):
        raise CitywideRoadTileError("OSM source feature count differs from its manifest")


def _line_components(geometry: Any) -> list[LineString]:
    if geometry.is_empty:
        return []
    if isinstance(geometry, LineString):
        return [geometry] if geometry.length > 1e-6 else []
    if isinstance(geometry, MultiLineString):
        return [part for part in geometry.geoms if part.length > 1e-6]
    if isinstance(geometry, GeometryCollection) or hasattr(geometry, "geoms"):
        result: list[LineString] = []
        for part in geometry.geoms:
            result.extend(_line_components(part))
        return result
    return []


def _line_coordinates(geometry: Any) -> list[tuple[float, float]]:
    parts = list(geometry.geoms) if isinstance(geometry, MultiLineString) else [geometry]
    return [(float(x), float(y)) for part in parts for x, y, *_ in part.coords]


def _write_gzip(path: Path, payload: bytes) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=9) as compressed:
            compressed.write(payload)
    data = path.read_bytes()
    return {
        "file": path.name,
        "sha256": _sha256(data),
        "bytes": len(data),
        "uncompressed_bytes": len(payload),
        "uncompressed_sha256": _sha256(payload),
        "compression": "gzip",
        "media_type": "application/gzip",
    }


def _write_jsonl_gzip(path: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    payload = b"".join(_canonical(record) + b"\n" for record in records)
    return _write_gzip(path, payload)


def _road_width_m(tags: dict[str, Any]) -> float:
    width = tags.get("width")
    if isinstance(width, str):
        value = width.strip().lower().replace("meters", "m").replace("metres", "m")
        try:
            if value.endswith("ft"):
                parsed = float(value[:-2].strip()) * 0.3048
            elif value.endswith("'"):
                parsed = float(value[:-1].strip()) * 0.3048
            else:
                parsed = float(value.removesuffix("m").strip())
            if math.isfinite(parsed) and 0.5 <= parsed <= 40:
                return parsed
        except ValueError:
            pass
    lanes = tags.get("lanes")
    if isinstance(lanes, str):
        try:
            parsed_lanes = float(lanes.split(";")[0].strip())
            if math.isfinite(parsed_lanes) and 1 <= parsed_lanes <= 12:
                return parsed_lanes * 3.2
        except ValueError:
            pass
    defaults = {
        "motorway": 10.0, "trunk": 8.0, "primary": 7.0, "secondary": 6.0,
        "tertiary": 5.0, "residential": 4.0, "living_street": 3.5,
        "unclassified": 3.5, "service": 2.8, "footway": 1.8,
        "cycleway": 2.0, "path": 1.6, "track": 2.2,
    }
    return defaults.get(str(tags.get("highway", "")), 3.0)



def _convex_hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Return a deterministic counter-clockwise convex hull without duplicate points."""
    ordered = sorted(set((round(x, 6), round(y, 6)) for x, y in points))
    if len(ordered) < 3:
        return []
    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower: list[tuple[float, float]] = []
    for point in ordered:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 1e-8:
            lower.pop()
        lower.append(point)
    upper: list[tuple[float, float]] = []
    for point in reversed(ordered):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 1e-8:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def _polygon_area(points: list[tuple[float, float]]) -> float:
    return abs(sum(
        points[index][0] * points[(index + 1) % len(points)][1]
        - points[(index + 1) % len(points)][0] * points[index][1]
        for index in range(len(points))
    )) * 0.5 if len(points) >= 3 else 0.0


def _junction_class(references: list[dict[str, Any]]) -> str:
    priority = {
        "motorway": 10, "trunk": 9, "primary": 8, "secondary": 7,
        "tertiary": 6, "residential": 5, "unclassified": 4,
        "living_street": 3, "service": 2, "footway": 1,
    }
    return max(references, key=lambda item: (priority.get(item["road_class"], 0), item["road_class"]))["road_class"]


def compile_citywide_road_tiles(
    source_dir: Path,
    output_dir: Path,
    tile_size_m: float = DEFAULT_TILE_SIZE_M,
) -> dict[str, Any]:
    if isinstance(tile_size_m, bool) or not isinstance(tile_size_m, (int, float)) or not math.isfinite(tile_size_m) or tile_size_m < 250:
        raise CitywideRoadTileError("tile size must be finite and at least 250 metres")
    source_dir = source_dir.resolve()
    source_manifest = _read_source_manifest(source_dir)
    transformer, anchor_e, anchor_n = _transformer()
    if not transformer.description or "ballpark" in transformer.description.casefold():
        raise CitywideRoadTileError("CRS84 to EPSG:6344 must use a non-ballpark coordinate operation")

    tile_features: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    tile_way_ids: dict[tuple[int, int], set[str]] = defaultdict(set)
    feature_catalog: list[dict[str, Any]] = []
    topology_ways: list[dict[str, Any]] = []
    node_positions: dict[int, tuple[float, float]] = {}
    node_observations: Counter[int] = Counter()
    node_road_references: dict[int, list[dict[str, Any]]] = defaultdict(list)
    class_counts: Counter[str] = Counter()
    boundary_counts: Counter[str] = Counter()
    seen_way_ids: set[str] = set()
    fragment_count = 0
    road_way_count = 0
    maximum_node_spread = 0.0
    tile_size = float(tile_size_m)

    for feature in _iter_source_features(source_dir, source_manifest):
        properties = feature.get("properties") or {}
        tags = properties.get("tags") or {}
        if properties.get("source_object_type") != "way" or properties.get("geometry_role") != "line":
            continue
        if "transportation" not in (properties.get("layers") or []) or not isinstance(tags.get("highway"), str) or not tags["highway"]:
            continue

        object_id = properties.get("source_object_id")
        source_way_id = f"osm:way:{object_id}"
        if not isinstance(object_id, str) or not object_id.isdigit() or source_way_id in seen_way_ids:
            raise CitywideRoadTileError("highway ways require unique numeric OSM way identities")
        seen_way_ids.add(source_way_id)
        node_ids = properties.get("way_node_ids")
        if not isinstance(node_ids, list) or len(node_ids) < 2 or any(
            isinstance(value, bool) or not isinstance(value, int) for value in node_ids
        ) or properties.get("way_node_alignment") is not True:
            raise CitywideRoadTileError(f"{source_way_id} has invalid or unaligned source node IDs")

        try:
            source_geometry = shape(feature.get("geometry") or {})
            if source_geometry.is_empty or not source_geometry.is_valid or source_geometry.geom_type not in {"LineString", "MultiLineString"}:
                raise CitywideRoadTileError(f"{source_way_id} has invalid highway line geometry")
            source_coordinates = _line_coordinates(source_geometry)
            if len(source_coordinates) != len(node_ids):
                raise CitywideRoadTileError(f"{source_way_id} node IDs do not match source coordinate count")
            projected = geometry_transform(source_geometry, transformer.transform, interleaved=False)
            local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
            if local.is_empty or not local.is_valid:
                raise CitywideRoadTileError(f"{source_way_id} became invalid after projection")
        except CitywideRoadTileError:
            raise
        except Exception as error:
            raise CitywideRoadTileError(f"{source_way_id} geometry transform failed: {error}") from error

        local_coordinates = _line_coordinates(local)
        if len(local_coordinates) != len(node_ids):
            raise CitywideRoadTileError(f"{source_way_id} projected node coordinates lost alignment")
        road_reference = {
            "way_id": source_way_id,
            "road_class": tags["highway"],
            "width_m": _road_width_m(tags),
            "layer": str(tags.get("layer", "0")),
            "bridge": str(tags.get("bridge", "no")).lower(),
            "tunnel": str(tags.get("tunnel", "no")).lower(),
        }
        for node_index, (node_id, position) in enumerate(zip(node_ids, local_coordinates)):
            arm_vectors: list[tuple[float, float]] = []
            if node_index > 0:
                previous = local_coordinates[node_index - 1]
                arm_vectors.append((previous[0] - position[0], previous[1] - position[1]))
            if node_index + 1 < len(local_coordinates):
                following = local_coordinates[node_index + 1]
                arm_vectors.append((following[0] - position[0], following[1] - position[1]))
            node_road_references[node_id].append({**road_reference, "arm_vectors": arm_vectors})
            previous = node_positions.get(node_id)
            if previous is not None:
                spread = math.hypot(position[0] - previous[0], position[1] - previous[1])
                maximum_node_spread = max(maximum_node_spread, spread)
                if spread > NODE_POSITION_TOLERANCE_M:
                    raise CitywideRoadTileError(f"shared OSM node {node_id} has inconsistent projected positions ({spread:.6f} m)")
            else:
                node_positions[node_id] = position
            node_observations[node_id] += 1

        midpoint = local.interpolate(local.length * 0.5)
        owner_x = math.floor(midpoint.x / tile_size)
        owner_y = math.floor(midpoint.y / tile_size)
        owner_tile_id = f"preview-roads/{owner_x}/{owner_y}"
        min_x, min_y, max_x, max_y = local.bounds
        tile_x_min = math.floor(min_x / tile_size)
        tile_y_min = math.floor(min_y / tile_size)
        tile_x_max = math.floor(math.nextafter(max_x, -math.inf) / tile_size) if max_x > min_x else tile_x_min
        tile_y_max = math.floor(math.nextafter(max_y, -math.inf) / tile_size) if max_y > min_y else tile_y_min

        feature_tile_ids: list[str] = []
        feature_fragment_count = 0
        for tile_x in range(tile_x_min, tile_x_max + 1):
            for tile_y in range(tile_y_min, tile_y_max + 1):
                bounds = (
                    tile_x * tile_size, tile_y * tile_size,
                    (tile_x + 1) * tile_size, (tile_y + 1) * tile_size,
                )
                clipped = local.intersection(box(*bounds))
                parts = sorted(
                    _line_components(clipped),
                    key=lambda part: (tuple(round(value, 9) for value in part.bounds), part.wkb_hex),
                )
                if not parts:
                    continue
                tile_id = f"preview-roads/{tile_x}/{tile_y}"
                feature_tile_ids.append(tile_id)
                tile_way_ids[(tile_x, tile_y)].add(source_way_id)
                for part_index, part in enumerate(parts):
                    fragment_id = f"{source_way_id}:fragment:{tile_x}:{tile_y}:{part_index}"
                    tile_features[(tile_x, tile_y)].append({
                        "id": fragment_id,
                        "source_way_id": source_way_id,
                        "source_object_id": object_id,
                        "geometry": mapping(part),
                        "road_class": tags["highway"],
                        "name": tags.get("name") or tags.get("name:en"),
                        "ref": tags.get("ref"),
                        "surface": tags.get("surface"),
                        "lanes": tags.get("lanes"),
                        "width": tags.get("width"),
                        "maxspeed": tags.get("maxspeed"),
                        "oneway": tags.get("oneway"),
                        "access": tags.get("access"),
                        "motor_vehicle": tags.get("motor_vehicle"),
                        "bridge": tags.get("bridge"),
                        "tunnel": tags.get("tunnel"),
                        "layer": tags.get("layer"),
                        "junction": tags.get("junction"),
                        "boundary_relation": properties.get("boundary_relation"),
                        "owner_tile_id": owner_tile_id,
                    })
                    feature_fragment_count += 1
                    fragment_count += 1

        if owner_tile_id not in feature_tile_ids:
            raise CitywideRoadTileError(f"{source_way_id} canonical owner tile does not contain a geometry fragment")
        feature_catalog.append({
            "id": source_way_id,
            "source_object_id": object_id,
            "owner_tile_id": owner_tile_id,
            "tile_ids": sorted(set(feature_tile_ids)),
            "fragment_count": feature_fragment_count,
            "road_class": tags["highway"],
            "boundary_relation": properties.get("boundary_relation"),
        })
        topology_ways.append({
            "id": source_way_id,
            "source_object_id": object_id,
            "node_ids": node_ids,
            "tags": {key: tags[key] for key in TAG_KEYS if key in tags},
            "source_version": properties.get("source_version"),
            "source_timestamp": properties.get("source_timestamp"),
            "boundary_relation": properties.get("boundary_relation"),
        })
        class_counts[tags["highway"]] += 1
        boundary_counts[properties.get("boundary_relation", "unknown")] += 1
        road_way_count += 1

    if road_way_count == 0 or not tile_features or not node_positions:
        raise CitywideRoadTileError("OSM snapshot contains no compilable highway line geometry")
    if maximum_node_spread > NODE_POSITION_TOLERANCE_M:
        raise CitywideRoadTileError("shared OSM node position consistency exceeds tolerance")

    output_dir.mkdir(parents=True, exist_ok=True)
    tile_root = output_dir / "tiles"
    topology_root = output_dir / "topology"
    tile_root.mkdir(parents=True, exist_ok=True)
    topology_root.mkdir(parents=True, exist_ok=True)
    for stale in tile_root.glob("*.json.gz"):
        stale.unlink()

    tile_junctions: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    junction_count = 0
    for node_id, references in node_road_references.items():
        distinct = {item["way_id"]: item for item in references}
        if len(distinct) < 2:
            continue
        refs = list(distinct.values())
        levels = {(item["layer"], item["bridge"], item["tunnel"]) for item in refs}
        # Do not join grade-separated roads or bridge/tunnel transitions.
        if len(levels) != 1:
            continue
        east, north = node_positions[node_id]
        edge_points: list[tuple[float, float]] = []
        for reference in refs:
            half_width = reference["width_m"] * 0.5
            for dx, dy in reference["arm_vectors"]:
                length = math.hypot(dx, dy)
                if length < 1e-4:
                    continue
                normal_east, normal_north = dy / length, -dx / length
                edge_points.append((east + normal_east * half_width, north + normal_north * half_width))
                edge_points.append((east - normal_east * half_width, north - normal_north * half_width))
        hull = _convex_hull(edge_points)
        if len(hull) < 3 or _polygon_area(hull) < 0.15:
            continue
        if max(math.hypot(x - east, y - north) for x, y in hull) > 30:
            continue
        tile_x, tile_y = math.floor(east / tile_size), math.floor(north / tile_size)
        tile_junctions[(tile_x, tile_y)].append({
            "id": f"osm:junction:{node_id}",
            "position_local_m": [east, north],
            "polygon_local_m": [[x, y] for x, y in hull],
            "road_class": _junction_class(refs),
            "source_node_id": node_id,
            "connecting_way_count": len(refs),
        })
        junction_count += 1

    tiles: list[dict[str, Any]] = []
    compressed_geometry_bytes = 0
    uncompressed_geometry_bytes = 0
    max_tile_fragment_count = 0
    max_tile_way_count = 0
    owner_counts = Counter(item["owner_tile_id"] for item in feature_catalog)

    for tile_x, tile_y in sorted(tile_features):
        tile_id = f"preview-roads/{tile_x}/{tile_y}"
        bounds = [
            tile_x * tile_size, tile_y * tile_size,
            (tile_x + 1) * tile_size, (tile_y + 1) * tile_size,
        ]
        features = sorted(tile_features[(tile_x, tile_y)], key=lambda item: item["id"])
        tile_classes = Counter(item["road_class"] for item in features)
        payload = {
            "type": "STLPreviewRoadTile",
            "schema_version": SCHEMA_VERSION,
            "tile_id": tile_id,
            "tile_size_m": tile_size,
            "bounds_local_m": bounds,
            "preview_frame": {
                "status": "temporary-simulation-frame-not-production-world-origin",
                "anchor": PREVIEW_ANCHOR,
                "anchor_projected_m": [anchor_e, anchor_n],
                "projected_crs": TARGET_CRS,
                "axis_order": ["east", "north"],
            },
            "feature_count": len(features),
            "source_way_count": len(tile_way_ids[(tile_x, tile_y)]),
            "features": features,
            "junctions": sorted(tile_junctions.get((tile_x, tile_y), []), key=lambda item: item["id"]),
        }
        raw = _canonical(payload) + b"\n"
        asset = _write_gzip(tile_root / f"roads_{tile_x}_{tile_y}.json.gz", raw)
        asset["file"] = f"tiles/{asset['file']}"
        compressed_geometry_bytes += asset["bytes"]
        uncompressed_geometry_bytes += asset["uncompressed_bytes"]
        max_tile_fragment_count = max(max_tile_fragment_count, len(features))
        max_tile_way_count = max(max_tile_way_count, len(tile_way_ids[(tile_x, tile_y)]))
        tiles.append({
            "tile_id": tile_id,
            "tile_x": tile_x,
            "tile_y": tile_y,
            "bounds_local_m": bounds,
            "source_way_count": len(tile_way_ids[(tile_x, tile_y)]),
            "fragment_count": len(features),
            "owned_feature_count": owner_counts[tile_id],
            "class_fragment_counts": dict(sorted(tile_classes.items())),
            "geometry_asset": asset,
        })

    nodes = [
        {"id": node_id, "position_local_m": [position[0], position[1]], "observation_count": node_observations[node_id]}
        for node_id, position in sorted(node_positions.items())
    ]
    ways = sorted(topology_ways, key=lambda item: int(item["source_object_id"]))
    catalog = sorted(feature_catalog, key=lambda item: item["id"])
    nodes_asset = _write_jsonl_gzip(topology_root / "nodes.jsonl.gz", nodes)
    ways_asset = _write_jsonl_gzip(topology_root / "ways.jsonl.gz", ways)
    catalog_asset = _write_jsonl_gzip(topology_root / "feature-catalog.jsonl.gz", catalog)
    nodes_asset["file"] = "topology/" + nodes_asset["file"]
    ways_asset["file"] = "topology/" + ways_asset["file"]
    catalog_asset["file"] = "topology/" + catalog_asset["file"]
    feature_ids_sha = _sha256(("".join(item["id"] + "\n" for item in catalog)).encode("utf-8"))

    index = {
        "type": "STLPreviewRoadTileIndex",
        "schema_version": SCHEMA_VERSION,
        "tile_size_m": tile_size,
        "coordinate_reference": {
            "source": "OGC:CRS84",
            "projected": TARGET_CRS,
            "units": "metres",
            "axis_order": ["east", "north"],
        },
        "tile_grid": {
            "grid_id": "epsg6344-preview-anchor-500m-v1",
            "origin_local_m": [0.0, 0.0],
            "bounds_policy": "minimum-inclusive-maximum-exclusive",
        },
        "preview_frame": {
            "status": "temporary-simulation-frame-not-production-world-origin",
            "anchor": PREVIEW_ANCHOR,
            "anchor_projected_m": [anchor_e, anchor_n],
            "operation": transformer.description,
            "operation_accuracy_m": None if transformer.accuracy is None or transformer.accuracy < 0 else float(transformer.accuracy),
        },
        "source": {
            "provider": SOURCE_PROVIDER,
            "dataset": "Geofabrik Missouri PBF snapshot",
            "source_url": source_manifest["source"]["url"],
            "last_modified": source_manifest["source"]["last_modified"],
            "source_pbf_sha256": source_manifest["source"]["sha256"],
            "extract_sha256": source_manifest["extract"]["sha256"],
            "license": SOURCE_LICENSE,
            "attribution": "© OpenStreetMap contributors",
            "boundary_geoid": source_manifest["boundary"]["geoid"],
            "context_margin_m": source_manifest["boundary"]["context_margin_m"],
            "boundary_relation_uncertainty_m": source_manifest["boundary"]["boundary_relation_uncertainty_m"],
        },
        "ownership": {
            "method": "whole_way_length_midpoint",
            "version": "1.0.0",
            "note": "Each original OSM way has one canonical owner tile; clipped geometry fragments may appear in multiple tiles.",
        },
        "geometry_policy": {
            "method": "project-then-clip-to-local-tile-grid",
            "simplification": "none",
            "seam_policy": "All fragments derive from the same full projected source way; original OSM node IDs and projected node positions are preserved in separate topology assets.",
        },
        "summary": {
            "source_way_count": road_way_count,
            "unique_osm_node_count": len(nodes),
            "tile_count": len(tiles),
            "fragment_count": fragment_count,
            "junction_count": junction_count,
            "feature_catalog_sha256": feature_ids_sha,
            "max_tile_fragment_count": max_tile_fragment_count,
            "max_tile_source_way_count": max_tile_way_count,
            "road_class_way_counts": dict(sorted(class_counts.items())),
            "boundary_relation_way_counts": dict(sorted(boundary_counts.items())),
            "compressed_geometry_bytes": compressed_geometry_bytes,
            "uncompressed_geometry_bytes": uncompressed_geometry_bytes,
            "maximum_shared_node_position_spread_m": maximum_node_spread,
        },
        "assets": {
            "topology_nodes": nodes_asset,
            "topology_ways": ways_asset,
            "feature_catalog": catalog_asset,
        },
        "tiles": tiles,
    }
    index_bytes = _canonical(index) + b"\n"
    index_sha = _sha256(index_bytes)
    (output_dir / "road-tile-index.json").write_bytes(index_bytes)
    manifest = dict(index)
    manifest["index_sha256"] = index_sha
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return {
        "status": "passed",
        "source_way_count": road_way_count,
        "unique_osm_node_count": len(nodes),
        "tile_count": len(tiles),
        "fragment_count": fragment_count,
        "junction_count": junction_count,
        "compressed_geometry_bytes": compressed_geometry_bytes,
        "topology_nodes_compressed_bytes": nodes_asset["bytes"],
        "topology_ways_compressed_bytes": ways_asset["bytes"],
        "feature_catalog_compressed_bytes": catalog_asset["bytes"],
        "index_bytes": len(index_bytes),
        "index_sha256": index_sha,
        "max_tile_fragment_count": max_tile_fragment_count,
        "max_tile_source_way_count": max_tile_way_count,
        "maximum_shared_node_position_spread_m": maximum_node_spread,
    }


def _read_verified_asset(package_dir: Path, descriptor: dict[str, Any], label: str) -> bytes:
    path = _safe_path(package_dir, descriptor.get("file"))
    compressed = path.read_bytes()
    if len(compressed) != descriptor.get("bytes") or _sha256(compressed) != descriptor.get("sha256"):
        raise CitywideRoadTileError(f"{label} compressed byte count or SHA-256 mismatch")
    if descriptor.get("compression") != "gzip":
        raise CitywideRoadTileError(f"{label} must use gzip compression")
    try:
        raw = gzip.decompress(compressed)
    except (OSError, EOFError) as error:
        raise CitywideRoadTileError(f"{label} gzip decompression failed") from error
    if len(raw) != descriptor.get("uncompressed_bytes") or _sha256(raw) != descriptor.get("uncompressed_sha256"):
        raise CitywideRoadTileError(f"{label} uncompressed byte count or SHA-256 mismatch")
    return raw


def validate_citywide_road_tile_package(package_dir: Path, source_dir: Path | None = None) -> dict[str, Any]:
    package_dir = package_dir.resolve()
    try:
        manifest = json.loads((package_dir / "manifest.json").read_text(encoding="utf-8"))
        index_bytes = (package_dir / "road-tile-index.json").read_bytes()
        index = json.loads(index_bytes)
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideRoadTileError(f"cannot read road tile manifest/index: {error}") from error
    if manifest.get("type") != "STLPreviewRoadTileIndex" or manifest.get("schema_version") != SCHEMA_VERSION:
        raise CitywideRoadTileError("unsupported citywide road tile manifest")
    if index.get("type") != manifest.get("type") or index.get("schema_version") != manifest.get("schema_version"):
        raise CitywideRoadTileError("road tile index type/schema differs from manifest")
    if _sha256(index_bytes) != manifest.get("index_sha256"):
        raise CitywideRoadTileError("road tile index SHA-256 differs from manifest")
    if index.get("tiles") != manifest.get("tiles") or index.get("assets") != manifest.get("assets"):
        raise CitywideRoadTileError("road tile manifest/index contents disagree")
    if manifest.get("source", {}).get("license") != SOURCE_LICENSE:
        raise CitywideRoadTileError("road tile source license is not ODbL-1.0")
    if manifest.get("coordinate_reference", {}).get("projected") != TARGET_CRS:
        raise CitywideRoadTileError("road tile projected CRS must be EPSG:6344")
    if manifest.get("preview_frame", {}).get("anchor") != PREVIEW_ANCHOR:
        raise CitywideRoadTileError("road tile preview anchor differs from the shared building/terrain frame")

    assets = manifest.get("assets") or {}
    nodes_raw = _read_verified_asset(package_dir, assets.get("topology_nodes") or {}, "topology nodes")
    ways_raw = _read_verified_asset(package_dir, assets.get("topology_ways") or {}, "topology ways")
    catalog_raw = _read_verified_asset(package_dir, assets.get("feature_catalog") or {}, "feature catalog")
    nodes: dict[int, list[float]] = {}
    for line in nodes_raw.splitlines():
        record = json.loads(line)
        node_id = record.get("id")
        position = record.get("position_local_m")
        if isinstance(node_id, bool) or not isinstance(node_id, int) or node_id in nodes:
            raise CitywideRoadTileError("topology node IDs must be unique integers")
        if not isinstance(position, list) or len(position) != 2 or any(
            isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in position
        ):
            raise CitywideRoadTileError(f"topology node {node_id} has an invalid local position")
        nodes[node_id] = [float(position[0]), float(position[1])]

    ways: dict[str, dict[str, Any]] = {}
    for line in ways_raw.splitlines():
        record = json.loads(line)
        way_id = record.get("id")
        node_ids = record.get("node_ids")
        if not isinstance(way_id, str) or way_id in ways or not isinstance(node_ids, list) or len(node_ids) < 2:
            raise CitywideRoadTileError("topology ways require unique IDs and ordered node references")
        if any(isinstance(node_id, bool) or not isinstance(node_id, int) or node_id not in nodes for node_id in node_ids):
            raise CitywideRoadTileError(f"{way_id} references a missing/invalid topology node")
        ways[way_id] = record

    catalog: dict[str, dict[str, Any]] = {}
    for line in catalog_raw.splitlines():
        record = json.loads(line)
        feature_id = record.get("id")
        if not isinstance(feature_id, str) or feature_id in catalog:
            raise CitywideRoadTileError("feature catalog IDs must be unique non-empty strings")
        catalog[feature_id] = record
    if set(catalog) != set(ways):
        raise CitywideRoadTileError("feature catalog IDs do not match topology way IDs")
    catalog_ids_sha = _sha256(("".join(feature_id + "\n" for feature_id in sorted(catalog))).encode("utf-8"))
    if catalog_ids_sha != (manifest.get("summary") or {}).get("feature_catalog_sha256"):
        raise CitywideRoadTileError("feature catalog ID fingerprint differs from manifest")

    tile_by_id: dict[str, dict[str, Any]] = {}
    fragment_ids: set[str] = set()
    junction_ids: set[str] = set()
    fragments_by_way: Counter[str] = Counter()
    tiles_by_way: dict[str, set[str]] = defaultdict(set)
    owner_by_way: dict[str, str] = {}
    owner_counts = Counter(record.get("owner_tile_id") for record in catalog.values())
    for tile in manifest.get("tiles") or []:
        tile_id = tile.get("tile_id")
        if not isinstance(tile_id, str) or tile_id in tile_by_id:
            raise CitywideRoadTileError("tile IDs must be unique non-empty strings")
        tile_by_id[tile_id] = tile
        raw = _read_verified_asset(package_dir, tile.get("geometry_asset") or {}, tile_id)
        payload = json.loads(raw)
        if payload.get("type") != "STLPreviewRoadTile" or payload.get("schema_version") != SCHEMA_VERSION:
            raise CitywideRoadTileError(f"{tile_id} payload type/schema is invalid")
        if payload.get("tile_id") != tile_id or payload.get("bounds_local_m") != tile.get("bounds_local_m"):
            raise CitywideRoadTileError(f"{tile_id} payload identity/bounds mismatch")
        if payload.get("source_way_count") != tile.get("source_way_count"):
            raise CitywideRoadTileError(f"{tile_id} source way count differs from its index")
        if not isinstance(payload.get("features"), list) or len(payload["features"]) != tile.get("fragment_count"):
            raise CitywideRoadTileError(f"{tile_id} fragment count mismatch")
        west, south, east, north = tile["bounds_local_m"]
        source_way_ids: set[str] = set()
        for fragment in payload["features"]:
            fragment_id = fragment.get("id")
            source_way_id = fragment.get("source_way_id")
            if not isinstance(fragment_id, str) or fragment_id in fragment_ids:
                raise CitywideRoadTileError("road fragment IDs must be globally unique")
            fragment_ids.add(fragment_id)
            if source_way_id not in catalog:
                raise CitywideRoadTileError(f"{tile_id} fragment references unknown source way")
            geometry = shape(fragment.get("geometry") or {})
            if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in {"LineString", "MultiLineString"}:
                raise CitywideRoadTileError(f"{tile_id} contains invalid road fragment geometry")
            min_x, min_y, max_x, max_y = geometry.bounds
            epsilon = 1e-6
            if min_x < west - epsilon or min_y < south - epsilon or max_x > east + epsilon or max_y > north + epsilon:
                raise CitywideRoadTileError(f"{tile_id} contains geometry outside its tile bounds")
            source_way_ids.add(source_way_id)
            fragments_by_way[source_way_id] += 1
            tiles_by_way[source_way_id].add(tile_id)
            owner_by_way[source_way_id] = fragment.get("owner_tile_id")
        junctions = payload.get("junctions", [])
        if not isinstance(junctions, list):
            raise CitywideRoadTileError(f"{tile_id} junction metadata must be a list")
        for junction in junctions:
            if not isinstance(junction, dict):
                raise CitywideRoadTileError(f"{tile_id} contains a non-object road junction record")
            junction_id = junction.get("id")
            position = junction.get("position_local_m")
            polygon = junction.get("polygon_local_m")
            radius = junction.get("radius_m")
            valid_polygon = (
                isinstance(polygon, list) and 3 <= len(polygon) <= 16
                and all(
                    isinstance(point, list) and len(point) == 2
                    and all(not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value) for value in point)
                    and west - 30 <= point[0] <= east + 30 and south - 30 <= point[1] <= north + 30
                    for point in polygon
                )
            )
            valid_legacy_circle = (
                polygon is None and not isinstance(radius, bool)
                and isinstance(radius, (int, float)) and math.isfinite(radius) and 1 <= radius <= 40
            )
            if (
                not isinstance(junction_id, str) or not junction_id.startswith("osm:junction:")
                or junction_id in junction_ids
                or not isinstance(position, list) or len(position) != 2
                or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in position)
                or not (west - 1e-6 <= position[0] <= east + 1e-6 and south - 1e-6 <= position[1] <= north + 1e-6)
                or not (valid_polygon or valid_legacy_circle)
                or not isinstance(junction.get("road_class"), str)
                or isinstance(junction.get("source_node_id"), bool) or not isinstance(junction.get("source_node_id"), int)
                or junction_id != f"osm:junction:{junction['source_node_id']}"
                or isinstance(junction.get("connecting_way_count"), bool) or not isinstance(junction.get("connecting_way_count"), int)
                or junction["connecting_way_count"] < 2
            ):
                raise CitywideRoadTileError(f"{tile_id} contains invalid or duplicate road junction metadata")
            junction_ids.add(junction_id)
        if len(source_way_ids) != tile.get("source_way_count"):
            raise CitywideRoadTileError(f"{tile_id} source way count mismatch")
        if owner_counts[tile_id] != tile.get("owned_feature_count"):
            raise CitywideRoadTileError(f"{tile_id} canonical owner feature count mismatch")

    if set(fragments_by_way) != set(catalog):
        raise CitywideRoadTileError("road geometry fragments do not cover every source way")
    for feature_id, record in catalog.items():
        if fragments_by_way[feature_id] != record.get("fragment_count"):
            raise CitywideRoadTileError(f"{feature_id} fragment count differs from feature catalog")
        if tiles_by_way[feature_id] != set(record.get("tile_ids") or []):
            raise CitywideRoadTileError(f"{feature_id} tile coverage differs from feature catalog")
        if owner_by_way[feature_id] != record.get("owner_tile_id") or record.get("owner_tile_id") not in tiles_by_way[feature_id]:
            raise CitywideRoadTileError(f"{feature_id} canonical owner tile is missing or inconsistent")

    summary = manifest.get("summary") or {}
    if len(ways) != summary.get("source_way_count") or len(nodes) != summary.get("unique_osm_node_count"):
        raise CitywideRoadTileError("road topology counts differ from package summary")
    if len(tile_by_id) != summary.get("tile_count") or len(fragment_ids) != summary.get("fragment_count"):
        raise CitywideRoadTileError("road tile/fragment counts differ from package summary")
    if len(junction_ids) != summary.get("junction_count", 0):
        raise CitywideRoadTileError("road junction count differs from package summary")

    if source_dir is not None:
        source_manifest = _read_source_manifest(source_dir)
        if source_manifest.get("source", {}).get("sha256") != manifest.get("source", {}).get("source_pbf_sha256"):
            raise CitywideRoadTileError("road package source PBF hash differs from source snapshot")
        if source_manifest.get("extract", {}).get("sha256") != manifest.get("source", {}).get("extract_sha256"):
            raise CitywideRoadTileError("road package extract hash differs from source snapshot")
        source_ids = set()
        source_transformer, source_anchor_e, source_anchor_n = _transformer()
        for feature in _iter_source_features(source_dir, source_manifest):
            properties = feature.get("properties") or {}
            tags = properties.get("tags") or {}
            if properties.get("source_object_type") != "way" or properties.get("geometry_role") != "line" or "transportation" not in (properties.get("layers") or []) or not tags.get("highway"):
                continue
            source_way_id = f"osm:way:{properties.get('source_object_id')}"
            source_ids.add(source_way_id)
            if source_way_id not in ways or source_way_id not in catalog:
                raise CitywideRoadTileError(f"source highway way {source_way_id} is missing from topology/catalog")
            if ways[source_way_id].get("node_ids") != properties.get("way_node_ids"):
                raise CitywideRoadTileError(f"{source_way_id} source node ID sequence differs from topology sidecar")
            if catalog[source_way_id].get("source_object_id") != properties.get("source_object_id"):
                raise CitywideRoadTileError(f"{source_way_id} source object identity differs from feature catalog")
            source_geometry = shape(feature.get("geometry") or {})
            local_geometry = translate(
                geometry_transform(source_geometry, source_transformer.transform, interleaved=False),
                xoff=-source_anchor_e, yoff=-source_anchor_n,
            )
            projected_nodes = _line_coordinates(local_geometry)
            node_ids = properties.get("way_node_ids") or []
            if len(projected_nodes) != len(node_ids):
                raise CitywideRoadTileError(f"{source_way_id} projected node alignment changed")
            for node_id, position in zip(node_ids, projected_nodes):
                packaged_position = nodes.get(node_id)
                if packaged_position is None or math.hypot(
                    position[0] - packaged_position[0], position[1] - packaged_position[1]
                ) > NODE_POSITION_TOLERANCE_M:
                    raise CitywideRoadTileError(f"{source_way_id} projected node {node_id} differs from topology sidecar")
        if source_ids != set(catalog):
            raise CitywideRoadTileError("road tile package does not preserve every source highway way")

    return {
        "status": "passed",
        "source_way_count": len(ways),
        "unique_osm_node_count": len(nodes),
        "tile_count": len(tile_by_id),
        "fragment_count": len(fragment_ids),
        "junction_count": len(junction_ids),
        "topology_node_reference_count": sum(len(record["node_ids"]) for record in ways.values()),
        "maximum_shared_node_position_spread_m": summary.get("maximum_shared_node_position_spread_m"),
        "source_snapshot_verified": source_dir is not None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True, help="Validated citywide OSM export directory")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tile-size-m", type=float, default=DEFAULT_TILE_SIZE_M)
    args = parser.parse_args()
    report = compile_citywide_road_tiles(args.input_dir, args.output_dir, args.tile_size_m)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
