#!/usr/bin/env python3
"""Identify explicit OSM bridges and road spans crossing mapped water.

The output is a separate semantic inventory. Source road ways and water features
remain unchanged; inferred spans are exact intersections of projected road
centerlines with the same mapped/buffered water geometry used by the water layer.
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

from pyproj import CRS
from shapely import STRtree, transform as shapely_transform
from shapely.affinity import translate
from shapely.geometry import GeometryCollection, LineString, MultiLineString, mapping, shape
from shapely.ops import linemerge

from scripts.world.compile_citywide_microsoft_building_tiles import _transformer
from scripts.world.compile_citywide_osm_road_tiles import _iter_source_features, _read_source_manifest
from scripts.world.compile_citywide_osm_water_tiles import classify_water

SCHEMA_VERSION = "1.0.0"
DEFAULT_TILE_SIZE_M = 500.0
BRIDGE_TRUE_VALUES = {"yes", "true", "1", "viaduct", "aqueduct", "movable", "covered", "boardwalk", "cantilever", "trestle"}
WATER_LINE_WIDTHS_M = {"river": 12.0, "canal": 8.0, "stream": 2.0, "drainage": 1.5}


class CitywideBridgeError(ValueError):
    """Raised when bridge evidence cannot be compiled without losing provenance."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _line_parts(geometry: Any) -> list[LineString]:
    if geometry.is_empty:
        return []
    if isinstance(geometry, LineString):
        return [geometry] if geometry.length > 1e-4 else []
    if isinstance(geometry, MultiLineString):
        return [part for part in geometry.geoms if part.length > 1e-4]
    if isinstance(geometry, GeometryCollection) or hasattr(geometry, "geoms"):
        return [line for part in geometry.geoms for line in _line_parts(part)]
    return []


def _water_geometry(feature: dict[str, Any], transformer: Any, anchor_e: float, anchor_n: float):
    props = feature.get("properties") or {}
    tags = props.get("tags") or {}
    role = props.get("geometry_role")
    category = classify_water(tags, role)
    if category is None:
        return None, None, None
    source_id = props.get("source_feature_id") or feature.get("id")
    if not isinstance(source_id, str) or not source_id.startswith("osm:"):
        raise CitywideBridgeError("water feature lacks a stable OSM source identity")
    geometry = shape(feature.get("geometry") or {})
    if geometry.is_empty or not geometry.is_valid:
        raise CitywideBridgeError(f"{source_id} has invalid water geometry")
    projected = shapely_transform(geometry, transformer.transform, interleaved=False)
    if role == "line":
        raw = str(tags.get("width") or "").strip().lower().replace("meters", "").replace("meter", "").replace("m", "").strip()
        try:
            width = float(raw) if raw else float("nan")
        except ValueError:
            width = float("nan")
        width = width if math.isfinite(width) and 0.5 <= width <= 500 else WATER_LINE_WIDTHS_M[category]
        projected = projected.buffer(width / 2, cap_style="round", join_style="round")
    elif projected.geom_type not in {"Polygon", "MultiPolygon"}:
        raise CitywideBridgeError(f"{source_id} area geometry is not polygonal")
    local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
    if local.is_empty or not local.is_valid:
        raise CitywideBridgeError(f"{source_id} water geometry became invalid")
    return source_id, category, local


def identify_bridge_records(road_records: list[dict[str, Any]], water_records: list[tuple[str, str, Any]]) -> list[dict[str, Any]]:
    """Return exact bridge ways/spans, with explicit OSM tags taking precedence."""
    geometries = [record[2] for record in water_records]
    tree = STRtree(geometries) if geometries else None
    output: list[dict[str, Any]] = []
    for road in road_records:
        way_id = road["way_id"]
        tags = road["tags"]
        bridge_value = str(tags.get("bridge") or "no").strip().casefold()
        tunnel_value = str(tags.get("tunnel") or "no").strip().casefold()
        if bridge_value in BRIDGE_TRUE_VALUES:
            output.append({
                "id": f"{way_id}:bridge:explicit",
                "source_way_id": way_id,
                "source_object_id": road["source_object_id"],
                "classification": "explicit_osm_bridge",
                "confidence": "source_tagged",
                "bridge_tag": tags.get("bridge"),
                "layer": tags.get("layer"),
                "name": tags.get("name") or tags.get("name:en"),
                "highway": tags.get("highway"),
                "water_source_ids": [],
                "geometry": mapping(road["geometry"]),
                "length_m": float(road["geometry"].length),
                "source": "OpenStreetMap contributors",
            })
            continue
        if tunnel_value not in {"", "no", "false", "0"} or tree is None:
            continue
        hits: dict[str, list[Any]] = {}
        for index in tree.query(road["geometry"]):
            water_id, category, water_geometry = water_records[int(index)]
            if not road["geometry"].intersects(water_geometry):
                continue
            crossing = road["geometry"].intersection(water_geometry)
            parts = _line_parts(crossing)
            length = sum(part.length for part in parts)
            if length < 1.0:
                continue
            hits.setdefault(water_id, []).extend(parts)
        if not hits:
            continue
        all_parts = [part for key in sorted(hits) for part in hits[key]]
        from shapely.geometry import MultiLineString
        merged = MultiLineString(all_parts) if len(all_parts) > 1 else all_parts[0]
        water_ids = sorted(hits)
        output.append({
            "id": f"{way_id}:bridge:water-crossing",
            "source_way_id": way_id,
            "source_object_id": road["source_object_id"],
            "classification": "inferred_water_crossing",
            "confidence": "geometric_candidate",
            "bridge_tag": tags.get("bridge"),
            "layer": tags.get("layer"),
            "name": tags.get("name") or tags.get("name:en"),
            "highway": tags.get("highway"),
            "water_source_ids": water_ids,
            "geometry": mapping(merged),
            "length_m": float(merged.length),
            "source": "OSM road centerline intersecting mapped OSM water surface",
        })
    return sorted(output, key=lambda item: (item["source_way_id"], item["classification"], item["id"]))



VEHICLE_HIGHWAYS = {"motorway","motorway_link","trunk","trunk_link","primary","primary_link","secondary","secondary_link","tertiary","tertiary_link","unclassified","residential","living_street","service","road","track"}
MINOR_HIGHWAYS = {"footway","cycleway","path","pedestrian","bridleway"}
RENDERABLE_HIGHWAYS = VEHICLE_HIGHWAYS | MINOR_HIGHWAYS

def apply_bridge_renderability_policy(records: list[dict[str, Any]]) -> dict[str, int]:
    """Group source ways into physical bridge structures without discarding provenance."""
    counts = Counter()
    for record in records:
        highway = record.get("highway")
        renderable, reason = True, "independent_bridge_way"
        if highway == "steps":
            renderable, reason = False, "steps_are_access_geometry_not_a_separate_bridge_deck"
        elif highway in {"construction", "proposed"}:
            renderable, reason = False, "not_an_existing_operational_road"
        elif highway not in RENDERABLE_HIGHWAYS:
            renderable, reason = False, "unsupported_highway_class"
        record["renderable"], record["render_reason"] = renderable, reason

    def source_line(record: dict[str, Any]) -> Any:
        return shape(record.get("render_geometry") or record["geometry"])

    # OSM frequently splits one continuous named bridge road into several ways
    # at ordinary routing nodes. Join only endpoint-connected, collinear ways
    # with matching bridge semantics; never join parallel carriageways.
    vehicle = [r for r in records if r.get("renderable") and r.get("highway") in VEHICLE_HIGHWAYS]
    adjacency: dict[str, set[str]] = {r["source_way_id"]: set() for r in vehicle}
    by_id = {r["source_way_id"]: r for r in vehicle}
    lines = {r["source_way_id"]: shape(r["geometry"]) for r in vehicle}
    for i, first in enumerate(vehicle):
        a = lines[first["source_way_id"]]
        if a.geom_type != "LineString" or len(a.coords) < 2:
            continue
        for second in vehicle[i + 1:]:
            if not first.get("name") or first.get("name") != second.get("name"):
                continue
            if any(first.get(key) != second.get(key) for key in ("highway", "layer", "bridge_tag", "classification")):
                continue
            b = lines[second["source_way_id"]]
            if b.geom_type != "LineString" or len(b.coords) < 2:
                continue
            endpoints_a = [a.coords[0], a.coords[-1]]
            endpoints_b = [b.coords[0], b.coords[-1]]
            pairs = [(math.dist(x, y), x, y) for x in endpoints_a for y in endpoints_b]
            distance, endpoint_a, endpoint_b = min(pairs, key=lambda item: item[0])
            if distance > 0.75:
                continue
            # A bridge road may curve, but a sharp turn is a junction/branch,
            # not a continuation of the same deck.
            va = (a.coords[-1][0] - a.coords[0][0], a.coords[-1][1] - a.coords[0][1])
            vb = (b.coords[-1][0] - b.coords[0][0], b.coords[-1][1] - b.coords[0][1])
            denom = math.hypot(*va) * math.hypot(*vb)
            if denom <= 1e-9 or abs((va[0] * vb[0] + va[1] * vb[1]) / denom) < 0.94:
                continue
            adjacency[first["source_way_id"]].add(second["source_way_id"])
            adjacency[second["source_way_id"]].add(first["source_way_id"])

    visited: set[str] = set()
    for way_id in sorted(adjacency):
        if way_id in visited or not adjacency[way_id]:
            continue
        component: set[str] = set()
        stack = [way_id]
        while stack:
            current = stack.pop()
            if current in component:
                continue
            component.add(current)
            stack.extend(adjacency[current] - component)
        visited.update(component)
        # Do not collapse junctions or branching networks into one bridge deck.
        if len(component) < 2 or any(len(adjacency[item] & component) > 2 for item in component):
            continue
        members = [by_id[item] for item in sorted(component)]
        merged = linemerge(MultiLineString([list(lines[item].coords) for item in sorted(component)]))
        if merged.geom_type != "LineString":
            continue
        representative = members[0]
        representative["render_geometry"] = mapping(merged)
        representative["render_component_way_ids"] = sorted(component)
        for member in members[1:]:
            member["renderable"] = False
            member["render_reason"] = "contiguous_segment_of_same_road_bridge"

    # Use the complete joined road alignment when absorbing parallel footways.
    # A 15 m corridor covers roadside sidewalks on broad bridges without
    # suppressing standalone paths that merely happen to be nearby.
    vehicle = [(r, source_line(r)) for r in records if r.get("renderable") and r.get("highway") in VEHICLE_HIGHWAYS]
    tree = STRtree([g for _, g in vehicle]) if vehicle else None
    for record in records:
        highway = record.get("highway")
        if not record.get("renderable") or highway not in MINOR_HIGHWAYS or tree is None:
            continue
        geometry = source_line(record)
        for index in tree.query(geometry.buffer(15.0)):
            road_record, road_geometry = vehicle[int(index)]
            if road_record["source_way_id"] == record["source_way_id"] or geometry.distance(road_geometry) > 15.0:
                continue
            ratio = geometry.intersection(road_geometry.buffer(15.0)).length / max(geometry.length, 1e-6)
            if ratio >= 0.55:
                record["renderable"] = False
                record["render_reason"] = "parallel_path_component_of_nearby_road_bridge"
                break

    for record in records:
        highway = record.get("highway")
        if record.get("renderable") and highway in MINOR_HIGHWAYS:
            record["render_width_m"] = {
                "footway": 2.0, "path": 2.0, "cycleway": 2.5,
                "pedestrian": 3.0, "bridleway": 2.5,
            }.get(highway, 2.0)

    # Collapse near-identical same-name vehicle ways (e.g. duplicated carriageway
    # fragments) into one structure. Widely separated carriageways remain two.
    vehicle_widths = {
        "motorway": 11.5, "motorway_link": 11.5, "trunk": 10.0, "trunk_link": 10.0,
        "primary": 9.0, "primary_link": 9.0, "secondary": 8.0, "secondary_link": 8.0,
        "tertiary": 7.0, "tertiary_link": 7.0, "residential": 6.0,
        "unclassified": 6.0, "road": 6.0, "living_street": 4.5,
        "service": 4.5, "track": 3.5,
    }
    vehicle_candidates = [r for r in records if r.get("renderable") and r.get("highway") in VEHICLE_HIGHWAYS]
    vehicle_candidates.sort(key=lambda r: (-float(r.get("length_m", 0)), r["source_way_id"]))
    vehicle_representatives: list[tuple[dict[str, Any], Any]] = []
    for record in vehicle_candidates:
        geometry = source_line(record)
        name = record.get("name")
        duplicate_of = None
        duplicate_distance = 0.0
        for representative, representative_geometry in vehicle_representatives:
            same_name = bool(name) and name == representative.get("name")
            distance = geometry.distance(representative_geometry)
            if distance > 3.0 or (not same_name and distance > 1.0):
                continue
            coverage_a = geometry.intersection(representative_geometry.buffer(2.0)).length / max(geometry.length, 1e-6)
            coverage_b = representative_geometry.intersection(geometry.buffer(2.0)).length / max(representative_geometry.length, 1e-6)
            threshold = 0.55 if same_name else 0.9
            if max(coverage_a, coverage_b) >= threshold:
                duplicate_of, duplicate_distance = representative, distance
                break
        if duplicate_of is None:
            vehicle_representatives.append((record, geometry))
        else:
            base_width = vehicle_widths.get(duplicate_of.get("highway"), 6.0)
            duplicate_of["render_width_m"] = max(
                duplicate_of.get("render_width_m", base_width),
                base_width + 2.0 * duplicate_distance,
            )
            record["renderable"] = False
            record["render_reason"] = "duplicate_parallel_vehicle_way_same_bridge_structure"

    # Keep the existing named pedestrian-bridge consolidation for standalone paths.
    minor = [r for r in records if r.get("renderable") and r.get("highway") in MINOR_HIGHWAYS]
    minor.sort(key=lambda r: (-float(r.get("length_m", 0)), r["source_way_id"]))
    representatives: list[tuple[dict[str, Any], Any]] = []
    for record in minor:
        geometry = source_line(record)
        name = record.get("name")
        duplicate_of = None
        duplicate_distance = 0.0
        for representative, representative_geometry in representatives:
            if not name or name != representative.get("name"):
                continue
            distance = geometry.distance(representative_geometry)
            if distance > 4.0:
                continue
            coverage_a = geometry.intersection(representative_geometry.buffer(3.0)).length / max(geometry.length, 1e-6)
            coverage_b = representative_geometry.intersection(geometry.buffer(3.0)).length / max(representative_geometry.length, 1e-6)
            if max(coverage_a, coverage_b) >= 0.1:
                duplicate_of, duplicate_distance = representative, distance
                break
        if duplicate_of is None:
            representatives.append((record, geometry))
        else:
            base_width = {
                "footway": 2.0, "path": 2.0, "cycleway": 2.5,
                "pedestrian": 3.0, "bridleway": 2.5,
            }.get(duplicate_of.get("highway"), 2.0)
            duplicate_of["render_width_m"] = max(
                duplicate_of.get("render_width_m", base_width),
                base_width + 2.0 * duplicate_distance,
            )
            record["renderable"] = False
            record["render_reason"] = "parallel_component_of_same_named_pedestrian_bridge"
    for record in records:
        counts["renderable" if record.get("renderable") else "suppressed"] += 1
    return dict(counts)

def compile_bridge_inventory(source_dir: Path, output_dir: Path, tile_size_m: float = DEFAULT_TILE_SIZE_M) -> dict[str, Any]:
    if not math.isfinite(tile_size_m) or tile_size_m < 250:
        raise CitywideBridgeError("tile size must be finite and at least 250 m")
    manifest = _read_source_manifest(source_dir)
    transformer, anchor_e, anchor_n = _transformer()
    if not transformer.description or "ballpark" in transformer.description.casefold():
        raise CitywideBridgeError("bridge compilation requires a non-ballpark EPSG:6344 transformation")
    roads: list[dict[str, Any]] = []
    waters: list[tuple[str, str, Any]] = []
    seen_roads: set[str] = set()
    seen_waters: set[str] = set()
    for feature in _iter_source_features(source_dir, manifest):
        props = feature.get("properties") or {}
        tags = props.get("tags") or {}
        role = props.get("geometry_role")
        if props.get("source_object_type") == "way" and role == "line" and "transportation" in (props.get("layers") or []) and isinstance(tags.get("highway"), str):
            object_id = props.get("source_object_id")
            way_id = f"osm:way:{object_id}"
            if not isinstance(object_id, str) or not object_id.isdigit() or way_id in seen_roads:
                raise CitywideBridgeError("road ways must have unique numeric OSM IDs")
            seen_roads.add(way_id)
            source_geometry = shape(feature.get("geometry") or {})
            if source_geometry.is_empty or not source_geometry.is_valid or source_geometry.geom_type not in {"LineString", "MultiLineString"}:
                raise CitywideBridgeError(f"{way_id} has invalid line geometry")
            local = translate(shapely_transform(source_geometry, transformer.transform, interleaved=False), xoff=-anchor_e, yoff=-anchor_n)
            roads.append({"way_id": way_id, "source_object_id": object_id, "tags": tags, "geometry": local})
        if role in {"area", "line"}:
            water_id, category, geometry = _water_geometry(feature, transformer, anchor_e, anchor_n)
            if water_id:
                if water_id in seen_waters:
                    raise CitywideBridgeError(f"duplicate water identity {water_id}")
                seen_waters.add(water_id)
                waters.append((water_id, category, geometry))
    records = identify_bridge_records(roads, waters)
    render_counts = apply_bridge_renderability_policy(records)
    counts = Counter(record["classification"] for record in records)
    output_dir.mkdir(parents=True, exist_ok=True)
    records_path = output_dir / "bridge-inventory.jsonl.gz"
    raw = b"".join(_canonical(record) + b"\n" for record in records)
    with records_path.open("wb") as stream:
        with gzip.GzipFile(fileobj=stream, mode="wb", filename="", mtime=0, compresslevel=9) as compressed:
            compressed.write(raw)
    compressed_bytes = records_path.read_bytes()
    source_sha = str((manifest.get("source") or {}).get("sha256") or "")
    index = {
        "type": "STLCitywideBridgeInventory",
        "schema_version": SCHEMA_VERSION,
        "tile_size_m": float(tile_size_m),
        "coordinate_reference": {"projected": "EPSG:6344", "units": "metres", "axis_order": ["east", "north"]},
        "preview_frame": {"status": "temporary-simulation-frame-not-production-world-origin", "anchor_projected_m": [anchor_e, anchor_n]},
        "source": {"provider": "OpenStreetMap contributors", "license": "ODbL-1.0", "source_snapshot_sha256": source_sha},
        "asset": {"file": records_path.name, "sha256": _sha256(compressed_bytes), "bytes": len(compressed_bytes), "uncompressed_sha256": _sha256(raw), "uncompressed_bytes": len(raw), "compression": "gzip"},
        "summary": {
            "scanned_road_way_count": len(roads),
            "scanned_water_feature_count": len(waters),
            "bridge_record_count": len(records),
            "explicit_osm_bridge_count": counts["explicit_osm_bridge"],
            "inferred_water_crossing_count": counts["inferred_water_crossing"],
            "unique_source_way_count": len({record["source_way_id"] for record in records}),
            "candidate_policy": "Inferred records are geometric candidates, not claims that a bridge structure is independently source-verified. They represent only the road centerline portion intersecting mapped water geometry; source road ways and tags remain unchanged.",
            "renderable_bridge_way_count": render_counts.get("renderable", 0),
            "suppressed_duplicate_or_non_operational_way_count": render_counts.get("suppressed", 0),
        },
    }
    index_bytes = (json.dumps(index, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    (output_dir / "manifest.json").write_bytes(index_bytes)
    return index


def validate_bridge_inventory(root: Path) -> dict[str, Any]:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("type") != "STLCitywideBridgeInventory" or manifest.get("schema_version") != SCHEMA_VERSION:
        raise CitywideBridgeError("unsupported bridge inventory schema")
    asset = manifest.get("asset") or {}
    path = root / asset.get("file", "")
    compressed = path.read_bytes()
    if _sha256(compressed) != asset.get("sha256") or len(compressed) != asset.get("bytes"):
        raise CitywideBridgeError("bridge inventory compressed checksum mismatch")
    with gzip.open(path, "rb") as stream:
        raw = stream.read()
    if _sha256(raw) != asset.get("uncompressed_sha256") or len(raw) != asset.get("uncompressed_bytes"):
        raise CitywideBridgeError("bridge inventory decompressed checksum mismatch")
    records = [json.loads(line) for line in raw.splitlines() if line]
    if len(records) != manifest["summary"]["bridge_record_count"]:
        raise CitywideBridgeError("bridge inventory record count mismatch")
    ids: set[str] = set()
    for record in records:
        if record.get("id") in ids or not str(record.get("source_way_id", "")).startswith("osm:way:"):
            raise CitywideBridgeError("duplicate or invalid bridge identity")
        ids.add(record["id"])
        if record.get("classification") not in {"explicit_osm_bridge", "inferred_water_crossing"}:
            raise CitywideBridgeError("unknown bridge classification")
        if not isinstance(record.get("water_source_ids"), list) or not record.get("geometry"):
            raise CitywideBridgeError("bridge record lacks geometry or water provenance")
        geometry = shape(record["geometry"])
        if geometry.is_empty or not geometry.is_valid or not math.isfinite(record.get("length_m", float("nan"))) or record["length_m"] <= 0:
            raise CitywideBridgeError("bridge record has invalid geometry or length")
        if record["classification"] == "inferred_water_crossing" and not record["water_source_ids"]:
            raise CitywideBridgeError("inferred crossing lacks water source evidence")
    return {"bridge_record_count": len(records), "summary": manifest["summary"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tile-size-m", type=float, default=DEFAULT_TILE_SIZE_M)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    result = validate_bridge_inventory(args.output_dir) if args.validate_only else compile_bridge_inventory(args.input_dir, args.output_dir, args.tile_size_m)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
