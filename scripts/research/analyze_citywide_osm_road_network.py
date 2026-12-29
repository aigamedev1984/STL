#!/usr/bin/env python3
"""Analyze OSM road-network coverage and node topology from a validated snapshot.

This is a QA report, not a route planner. Connectivity is inferred only from
shared OSM way-node IDs; visual crossings without shared IDs are not connected.
"""
from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from pyproj import Geod

GEOD = Geod(ellps="WGS84")
NETWORK_LAYERS = {"transportation"}
MOTOR_VEHICLE_HIGHWAY_CLASSES = {
    "living_street", "motorway", "motorway_link", "primary", "primary_link",
    "road", "residential", "secondary", "secondary_link", "service", "tertiary",
    "tertiary_link", "track", "trunk", "trunk_link", "unclassified",
}
NON_MOTOR_HIGHWAY_CLASSES = {
    "bridleway", "corridor", "cycleway", "elevator", "footway", "path",
    "pedestrian", "platform", "services", "steps", "trailhead",
}
NON_OPERATIONAL_HIGHWAY_CLASSES = {"construction", "proposed"}


class NetworkAnalysisError(ValueError):
    """Raised when a network snapshot cannot be analyzed safely."""


class DisjointSet:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}
        self.size: dict[int, int] = {}

    def add(self, value: int) -> None:
        if value not in self.parent:
            self.parent[value] = value
            self.size[value] = 1

    def find(self, value: int) -> int:
        self.add(value)
        root = value
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[value] != value:
            parent = self.parent[value]
            self.parent[value] = root
            value = parent
        return root

    def union(self, left: int, right: int) -> None:
        a, b = self.find(left), self.find(right)
        if a == b:
            return
        if self.size[a] < self.size[b]:
            a, b = b, a
        self.parent[b] = a
        self.size[a] += self.size[b]

    def component_sizes(self) -> list[int]:
        counts = Counter(self.find(value) for value in self.parent)
        return sorted(counts.values(), reverse=True)


def _read_jsonl_gzip(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as error:
                raise NetworkAnalysisError(f"{path.name}:{line_number}: invalid JSON") from error


def _line_parts(geometry: dict[str, Any]) -> list[list[list[float]]]:
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if kind == "LineString":
        return [coordinates]
    if kind == "MultiLineString":
        return coordinates
    raise NetworkAnalysisError(f"network geometry must be LineString or MultiLineString, got {kind!r}")


def _length_metres(geometry: dict[str, Any]) -> float:
    total = 0.0
    for part in _line_parts(geometry):
        if len(part) < 2:
            raise NetworkAnalysisError("network line contains fewer than two coordinates")
        lon = [float(point[0]) for point in part]
        lat = [float(point[1]) for point in part]
        total += abs(float(GEOD.line_length(lon, lat)))
    return total


def analyze_snapshot(input_dir: Path) -> dict[str, Any]:
    manifest_path = input_dir / "manifest.json"
    if not manifest_path.is_file():
        raise NetworkAnalysisError("manifest.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("license") != "ODbL-1.0":
        raise NetworkAnalysisError("expected ODbL-1.0 OSM source snapshot")
    assets = manifest.get("assets") or {}
    feature_asset = assets.get("features") or {}
    relation_asset = assets.get("relations") or {}
    if not feature_asset.get("path") or not relation_asset.get("path"):
        raise NetworkAnalysisError("feature or relation asset reference is missing")
    feature_path = input_dir / feature_asset["path"]
    relation_path = input_dir / relation_asset["path"]
    if not feature_path.is_file() or not relation_path.is_file():
        raise NetworkAnalysisError("feature or relation asset is missing")

    node_graph = DisjointSet()
    way_graph = DisjointSet()
    node_neighbors: dict[int, set[int]] = defaultdict(set)
    first_way_at_node: dict[int, str] = {}
    road_class_counts = Counter()
    road_class_lengths = Counter()
    boundary_counts = Counter()
    surface_counts = Counter()
    named_count = 0
    ref_count = 0
    one_way_count = 0
    restricted_access_count = 0
    road_way_count = 0
    vehicle_way_count = 0
    pedestrian_way_count = 0
    non_operational_way_count = 0
    other_highway_way_count = 0
    total_length_m = 0.0
    vehicle_length_m = 0.0
    segment_reference_count = 0
    unique_segments: set[tuple[int, int]] = set()
    duplicate_segment_references = 0
    vertex_reference_count = 0

    for feature in _read_jsonl_gzip(feature_path):
        properties = feature.get("properties") or {}
        tags = properties.get("tags") or {}
        if properties.get("source_object_type") != "way":
            continue
        if properties.get("geometry_role") != "line" or "transportation" not in (properties.get("layers") or []):
            continue
        if not isinstance(tags.get("highway"), str) or not tags["highway"]:
            continue

        way_id = properties.get("source_object_id")
        node_ids = properties.get("way_node_ids")
        geometry = feature.get("geometry")
        if not isinstance(way_id, str) or not way_id.isdigit():
            raise NetworkAnalysisError("road way has invalid stable source identity")
        if not isinstance(node_ids, list) or len(node_ids) < 2:
            raise NetworkAnalysisError(f"road way {way_id} has fewer than two source node IDs")
        if any(isinstance(value, bool) or not isinstance(value, int) for value in node_ids):
            raise NetworkAnalysisError(f"road way {way_id} contains invalid node IDs")
        if properties.get("way_node_alignment") is not True:
            raise NetworkAnalysisError(f"road way {way_id} node IDs are not aligned to geometry")
        parts = _line_parts(geometry)
        coordinate_count = sum(len(part) for part in parts)
        if coordinate_count != len(node_ids):
            raise NetworkAnalysisError(f"road way {way_id} node/coordinate counts differ")

        highway = tags["highway"]
        length_m = _length_metres(geometry)
        road_way_count += 1
        total_length_m += length_m
        road_class_counts[highway] += 1
        road_class_lengths[highway] += length_m
        boundary_counts[properties.get("boundary_relation", "unknown")] += 1
        surface = tags.get("surface")
        if surface:
            surface_counts[surface] += 1
        named_count += int(bool(tags.get("name") or tags.get("official_name") or tags.get("ref")))
        ref_count += int(bool(tags.get("ref")))
        one_way_count += int(tags.get("oneway") in {"yes", "1", "true", "-1"})
        restricted_access_count += int(any(
            key in tags for key in ("access", "vehicle", "motor_vehicle", "foot", "bicycle")
        ))

        if highway in MOTOR_VEHICLE_HIGHWAY_CLASSES:
            vehicle_way_count += 1
            vehicle_length_m += length_m
        elif highway in NON_MOTOR_HIGHWAY_CLASSES:
            pedestrian_way_count += 1
        elif highway in NON_OPERATIONAL_HIGHWAY_CLASSES:
            non_operational_way_count += 1
        else:
            other_highway_way_count += 1

        way_graph.add(int(way_id))
        vertex_reference_count += len(node_ids)
        for node_id in node_ids:
            node_graph.add(node_id)
            previous_way = first_way_at_node.setdefault(node_id, way_id)
            if previous_way != way_id:
                way_graph.union(int(previous_way), int(way_id))

        for left, right in zip(node_ids, node_ids[1:]):
            if left == right:
                continue
            edge = (left, right) if left < right else (right, left)
            segment_reference_count += 1
            if edge in unique_segments:
                duplicate_segment_references += 1
            unique_segments.add(edge)
            node_neighbors[left].add(right)
            node_neighbors[right].add(left)
            node_graph.union(left, right)

    if road_way_count == 0:
        raise NetworkAnalysisError("snapshot contains no OSM highway line ways")

    degree_histogram = Counter(len(node_neighbors[node_id]) for node_id in node_graph.parent)
    node_components = node_graph.component_sizes()
    way_components = way_graph.component_sizes()

    relation_counts = Counter()
    incomplete_relation_counts = Counter()
    relation_member_counts = Counter()
    for relation in _read_jsonl_gzip(relation_path):
        relation_type = relation.get("relation_type")
        relation_counts[relation_type] += 1
        relation_member_counts[relation_type] += len(relation.get("members") or [])
        if relation.get("member_reference_complete") is not True:
            incomplete_relation_counts[relation_type] += 1

    osmium = manifest.get("osmium_export") or {}
    source_network_way_count = int(osmium.get("network_way_count", 0))
    if source_network_way_count < road_way_count:
        raise NetworkAnalysisError("analyzed highway ways exceed source network way count")

    return {
        "type": "STLCitywideOSMRoadNetworkQA",
        "schema_version": "1.0.0",
        "status": "passed",
        "source_pbf_sha256": (manifest.get("source") or {}).get("sha256"),
        "extract_sha256": (manifest.get("extract") or {}).get("sha256"),
        "boundary_geoid": (manifest.get("boundary") or {}).get("geoid"),
        "context_margin_m": (manifest.get("boundary") or {}).get("context_margin_m"),
        "source_network_way_count": source_network_way_count,
        "highway_way_count": road_way_count,
        "motor_vehicle_class_way_count": vehicle_way_count,
        "non_motor_highway_way_count": pedestrian_way_count,
        "non_operational_highway_way_count": non_operational_way_count,
        "other_highway_way_count": other_highway_way_count,
        "unique_osm_road_node_count": len(node_graph.parent),
        "road_node_reference_count": vertex_reference_count,
        "unique_road_segment_count": len(unique_segments),
        "road_segment_reference_count": segment_reference_count,
        "duplicate_segment_reference_count": duplicate_segment_references,
        "total_highway_length_km": round(total_length_m / 1000.0, 3),
        "motor_vehicle_class_length_km": round(vehicle_length_m / 1000.0, 3),
        "road_class_way_counts": dict(sorted(road_class_counts.items())),
        "road_class_length_km": {
            key: round(value / 1000.0, 3) for key, value in sorted(road_class_lengths.items())
        },
        "boundary_relation_way_counts": dict(sorted(boundary_counts.items())),
        "surface_tag_way_counts": dict(sorted(surface_counts.items())),
        "named_or_referenced_way_count": named_count,
        "ref_tag_way_count": ref_count,
        "oneway_tag_way_count": one_way_count,
        "access_tag_way_count": restricted_access_count,
        "road_node_degree_histogram": {
            str(key): degree_histogram[key] for key in sorted(degree_histogram)
        },
        "degree_one_endpoint_candidate_count": degree_histogram[1],
        "degree_three_or_more_junction_candidate_count": sum(
            count for degree, count in degree_histogram.items() if degree >= 3
        ),
        "road_node_component_count": len(node_components),
        "largest_road_node_component_size": max(node_components, default=0),
        "road_node_component_sizes_top_20": node_components[:20],
        "road_way_component_count": len(way_components),
        "largest_road_way_component_size": max(way_components, default=0),
        "road_way_component_sizes_top_20": way_components[:20],
        "relation_counts": dict(sorted(relation_counts.items())),
        "incomplete_relation_counts": dict(sorted(incomplete_relation_counts.items())),
        "relation_member_counts": dict(sorted(relation_member_counts.items())),
        "limitations": [
            "OSM highway tags and geometry are community-contributed map data, not surveyed truth.",
            "Connectivity is derived from shared OSM way-node IDs; visually crossing lines without a shared node are not connected.",
            "Node degree is a topology indicator, not a guaranteed physical intersection: grade separation, access, direction, and turn restrictions require separate interpretation.",
            "Connected components describe this selected city-plus-context snapshot; extract boundaries and missing source links can create apparent endpoints.",
            "Motor-vehicle class counts use OSM highway classification only and do not guarantee legal vehicle access; access tags are preserved for later interpretation.",
            "Construction and proposed highway classes are reported separately and are not counted as existing motor-vehicle streets.",
            "The undirected topology report does not evaluate one-way direction, vehicle/pedestrian access, legal turns, routing costs, or navigability.",
            "Lengths are geodesic lengths of full retained source ways, including portions beyond the city boundary for ways that cross the selected area.",
            "The report is QA only and does not replace source geometry or the canonical projected runtime road asset."
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = analyze_snapshot(args.input_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "limitations"}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
