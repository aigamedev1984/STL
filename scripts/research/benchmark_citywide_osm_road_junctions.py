#!/usr/bin/env python3
"""Benchmark same-grade road corridor unions on the current citywide OSM export.

The sampler preserves source way/node identities, separates grade keys before
geometry construction, and writes aggregate metrics only. It never modifies
the source export or production road assets.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from shapely.affinity import translate
from shapely.geometry import LineString, shape
from shapely.ops import substring, transform as geometry_transform

from scripts.research.benchmark_road_surface_geometry import benchmark_fixture
from scripts.world.compile_citywide_osm_road_tiles import _road_width_m, _transformer


class CitywideRoadBenchmarkError(ValueError):
    """Raised when a citywide OSM export cannot be sampled safely."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _asset_path(root: Path, relative: str) -> Path:
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise CitywideRoadBenchmarkError("feature asset path must stay inside the export directory")
    resolved_root = root.resolve()
    resolved = (resolved_root / path).resolve()
    if not resolved.is_relative_to(resolved_root):
        raise CitywideRoadBenchmarkError("feature asset path escapes the export directory")
    return resolved


def _read_manifest(input_dir: Path) -> tuple[dict[str, Any], Path]:
    try:
        manifest = json.loads((input_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CitywideRoadBenchmarkError(f"cannot read OSM export manifest: {error}") from error
    if manifest.get("license") != "ODbL-1.0":
        raise CitywideRoadBenchmarkError("citywide OSM export must retain ODbL-1.0 provenance")
    if manifest.get("coordinate_reference_system") != "OGC:CRS84 (longitude, latitude)":
        raise CitywideRoadBenchmarkError("citywide OSM export must use its declared CRS84 coordinates")
    asset = (manifest.get("assets") or {}).get("features") or {}
    path = _asset_path(input_dir, asset.get("path", ""))
    if not path.is_file() or _sha256_file(path) != asset.get("compressed_sha256"):
        raise CitywideRoadBenchmarkError("citywide OSM feature asset is missing or fails its compressed checksum")
    return manifest, path


def _iter_features(path: Path, expected_count: int):
    count = 0
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    feature = json.loads(line)
                except json.JSONDecodeError as error:
                    raise CitywideRoadBenchmarkError(f"invalid OSM feature JSON at line {line_number}") from error
                count += 1
                yield feature
    except (OSError, EOFError) as error:
        raise CitywideRoadBenchmarkError(f"cannot decompress OSM feature asset: {error}") from error
    if count != expected_count:
        raise CitywideRoadBenchmarkError(
            f"OSM feature count mismatch: expected {expected_count}, read {count}"
        )


def _grade_key(tags: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(tags.get("layer", "0")),
        str(tags.get("bridge", "no")).strip().lower(),
        str(tags.get("tunnel", "no")).strip().lower(),
    )


def _grade_label(key: tuple[str, str, str]) -> str:
    layer, bridge, tunnel = key
    if bridge not in {"", "no", "false", "0"}:
        return f"bridge-layer-{layer}"
    if tunnel not in {"", "no", "false", "0"}:
        return f"tunnel-layer-{layer}"
    if layer not in {"", "0"}:
        return f"layer-{layer}"
    return "ground"


def _degree_bucket(way_count: int) -> str:
    return "3" if way_count == 3 else "4" if way_count == 4 else "5+"


def _class_bucket(classes: set[str]) -> str:
    return next(iter(classes)) if len(classes) == 1 else "mixed"


def _stable_order(node_id: int, grade: tuple[str, str, str]) -> str:
    return hashlib.sha256(f"{node_id}|{grade[0]}|{grade[1]}|{grade[2]}".encode()).hexdigest()


def _arm_vectors(line: LineString, node_index: int) -> list[tuple[float, float]]:
    coords = list(line.coords)
    if node_index >= len(coords):
        return []
    center = coords[node_index]
    vectors = []
    if node_index > 0:
        previous = coords[node_index - 1]
        vectors.append((previous[0] - center[0], previous[1] - center[1]))
    if node_index + 1 < len(coords):
        following = coords[node_index + 1]
        vectors.append((following[0] - center[0], following[1] - center[1]))
    return [vector for vector in vectors if math.hypot(*vector) > 0.01]


def _minimum_arm_angle(vectors: list[tuple[float, float]]) -> float:
    angles = []
    for index, left in enumerate(vectors):
        left_length = math.hypot(*left)
        for right in vectors[index + 1:]:
            right_length = math.hypot(*right)
            cosine = (left[0] * right[0] + left[1] * right[1]) / (left_length * right_length)
            angles.append(math.degrees(math.acos(max(-1.0, min(1.0, cosine)))))
    return min(angles) if angles else 180.0


def _angle_bucket(angle: float) -> str:
    return "acute-under-30" if angle < 30.0 else "oblique-30-to-60" if angle < 60.0 else "60-or-more"


def _node_position_spread(positions: list[tuple[float, float]]) -> float:
    return max(
        (math.hypot(left[0] - right[0], left[1] - right[1])
         for index, left in enumerate(positions) for right in positions[index + 1:]),
        default=0.0,
    )


def _select_candidate_pool(
    node_refs: dict[int, list[tuple[str, int]]],
    way_meta: dict[str, dict[str, Any]],
    maximum_candidates: int,
) -> tuple[list[dict[str, Any]], int]:
    coarse: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    multi_grade_nodes = 0
    for node_id, references in node_refs.items():
        by_grade: dict[tuple[str, str, str], dict[str, int]] = defaultdict(dict)
        for way_id, node_index in references:
            grade = way_meta[way_id]["grade"]
            by_grade[grade].setdefault(way_id, node_index)
        if len(by_grade) > 1:
            multi_grade_nodes += 1
        for grade, ways in by_grade.items():
            if len(ways) < 3:
                continue
            classes = {way_meta[way_id]["road_class"] for way_id in ways}
            group = {
                "node_id": node_id,
                "grade": grade,
                "ways": sorted(ways.items()),
                "way_count": len(ways),
                "arm_count": sum(
                    2 if 0 < node_index < len(way_meta[way_id]["node_ids"]) - 1 else 1
                    for way_id, node_index in ways.items()
                ),
                "classes": sorted(classes),
                "degree_bucket": _degree_bucket(len(ways)),
                "class_bucket": _class_bucket(classes),
                "grade_label": _grade_label(grade),
            }
            bucket = (group["degree_bucket"], group["class_bucket"], group["grade_label"])
            coarse[bucket].append(group)

    if not coarse:
        raise CitywideRoadBenchmarkError("citywide OSM export has no same-grade nodes shared by three or more highway ways")

    bucket_count = max(1, len(coarse))
    per_bucket = max(4, math.ceil(maximum_candidates / bucket_count))
    pool = []
    for bucket in sorted(coarse):
        ordered = sorted(coarse[bucket], key=lambda item: _stable_order(item["node_id"], item["grade"]))
        pool.extend(ordered[:per_bucket])
    pool = sorted(pool, key=lambda item: _stable_order(item["node_id"], item["grade"]))[:maximum_candidates]
    return pool, multi_grade_nodes


def _load_projected_ways(
    path: Path,
    expected_count: int,
    selected_way_ids: set[str],
) -> dict[str, LineString]:
    transformer, anchor_e, anchor_n = _transformer()
    if not transformer.description or "ballpark" in transformer.description.casefold():
        raise CitywideRoadBenchmarkError("CRS84 to EPSG:6344 requires a non-ballpark coordinate operation")
    result: dict[str, LineString] = {}
    for feature in _iter_features(path, expected_count):
        properties = feature.get("properties") or {}
        # A single OSM way can be exported into more than one semantic layer or
        # geometry role. Only the aligned transportation line is the network
        # geometry used by the source-node index; ignore sibling feature records.
        if (
            properties.get("source_object_type") != "way"
            or properties.get("geometry_role") != "line"
            or "transportation" not in (properties.get("layers") or [])
            or properties.get("way_node_alignment") is not True
        ):
            continue
        object_id = properties.get("source_object_id")
        if not isinstance(object_id, str) or not object_id.isdigit():
            continue
        way_id = f"osm:way:{object_id}"
        if way_id not in selected_way_ids or way_id in result:
            continue
        geometry = shape(feature.get("geometry") or {})
        if geometry.geom_type != "LineString" or not geometry.is_valid:
            raise CitywideRoadBenchmarkError(f"{way_id} has unsupported or invalid line geometry")
        projected = geometry_transform(transformer.transform, geometry)
        local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
        result[way_id] = local
    missing = selected_way_ids - result.keys()
    if missing:
        raise CitywideRoadBenchmarkError(f"selected OSM ways are missing from the feature asset: {len(missing)}")
    return result


def benchmark_citywide_osm_junctions(
    input_dir: Path,
    maximum_samples: int = 64,
    maximum_candidates: int = 512,
    corridor_context_m: float = 100.0,
) -> dict[str, Any]:
    if maximum_samples < 1 or maximum_candidates < maximum_samples or corridor_context_m < 20:
        raise CitywideRoadBenchmarkError("sample and corridor context limits are invalid")
    input_dir = input_dir.resolve()
    manifest, features_path = _read_manifest(input_dir)
    feature_count = int(manifest["assets"]["features"]["feature_count"])

    node_refs: dict[int, list[tuple[str, int]]] = defaultdict(list)
    way_meta: dict[str, dict[str, Any]] = {}
    for feature in _iter_features(features_path, feature_count):
        properties = feature.get("properties") or {}
        tags = properties.get("tags") or {}
        if (
            properties.get("source_object_type") != "way"
            or properties.get("geometry_role") != "line"
            or "transportation" not in (properties.get("layers") or [])
            or not isinstance(tags.get("highway"), str)
        ):
            continue
        object_id = properties.get("source_object_id")
        node_ids = properties.get("way_node_ids")
        way_id = f"osm:way:{object_id}"
        if (
            not isinstance(object_id, str)
            or not object_id.isdigit()
            or not isinstance(node_ids, list)
            or len(node_ids) < 2
            or properties.get("way_node_alignment") is not True
            or any(isinstance(node_id, bool) or not isinstance(node_id, int) for node_id in node_ids)
        ):
            continue
        tags = dict(tags)
        way_meta[way_id] = {
            "node_ids": node_ids,
            "tags": tags,
            "grade": _grade_key(tags),
            "road_class": str(tags["highway"]),
            "width_m": _road_width_m(tags),
            "source_object_id": object_id,
        }
        for node_index, node_id in enumerate(node_ids):
            node_refs[node_id].append((way_id, node_index))

    if not node_refs:
        raise CitywideRoadBenchmarkError("citywide OSM export contains no aligned highway ways")
    candidate_pool, multi_grade_nodes = _select_candidate_pool(
        node_refs, way_meta, maximum_candidates
    )
    selected_way_ids = {way_id for group in candidate_pool for way_id, _ in group["ways"]}
    projected_ways = _load_projected_ways(features_path, feature_count, selected_way_ids)

    measured_candidates = []
    for group in candidate_pool:
        vectors = []
        positions = []
        for way_id, node_index in group["ways"]:
            line = projected_ways[way_id]
            coords = list(line.coords)
            if len(coords) != len(way_meta[way_id]["node_ids"]) or node_index >= len(coords):
                raise CitywideRoadBenchmarkError(f"{way_id} coordinates lost node alignment")
            positions.append((coords[node_index][0], coords[node_index][1]))
            vectors.extend(_arm_vectors(line, node_index))
        spread = _node_position_spread(positions)
        if spread > 0.05:
            raise CitywideRoadBenchmarkError(
                f"OSM node {group['node_id']} has inconsistent projected positions ({spread:.6f} m)"
            )
        measured = dict(group)
        measured["junction_position_spread_m"] = spread
        measured["minimum_arm_angle_deg"] = _minimum_arm_angle(vectors)
        measured["angle_bucket"] = _angle_bucket(measured["minimum_arm_angle_deg"])
        measured_candidates.append(measured)

    stratified: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for candidate in measured_candidates:
        bucket = (
            candidate["degree_bucket"],
            candidate["class_bucket"],
            candidate["grade_label"],
            candidate["angle_bucket"],
        )
        stratified[bucket].append(candidate)

    selected = []
    for bucket in sorted(stratified):
        ordered = sorted(
            stratified[bucket],
            key=lambda item: _stable_order(item["node_id"], item["grade"]),
        )
        selected.extend(ordered[:3])
    if len(selected) < maximum_samples:
        selected_ids = {(item["node_id"], item["grade"]) for item in selected}
        remaining = sorted(
            (item for item in measured_candidates if (item["node_id"], item["grade"]) not in selected_ids),
            key=lambda item: _stable_order(item["node_id"], item["grade"]),
        )
        selected.extend(remaining[: maximum_samples - len(selected)])
    selected = selected[:maximum_samples]

    fixtures = {}
    for group in selected:
        ways = []
        source_way_ids = []
        for way_id, node_index in group["ways"]:
            line = projected_ways[way_id]
            coords = list(line.coords)
            distance_at_node = sum(
                math.hypot(coords[index][0] - coords[index - 1][0], coords[index][1] - coords[index - 1][1])
                for index in range(1, node_index + 1)
            )
            start = max(0.0, distance_at_node - corridor_context_m)
            end = min(line.length, distance_at_node + corridor_context_m)
            local_segment = substring(line, start, end)
            if local_segment.geom_type != "LineString" or local_segment.length <= 1e-6:
                continue
            connector_at = (distance_at_node - start) / local_segment.length
            width = way_meta[way_id]["width_m"]
            ways.append((local_segment, width))
            source_way_ids.append(way_id)
        if len(ways) < 3:
            continue

        fixture_name = f"citywide_node_{group['node_id']}_{group['grade_label']}"
        result = benchmark_fixture(fixture_name, ways)
        result.update({
            "source_node_id": group["node_id"],
            "grade_key": list(group["grade"]),
            "grade_label": group["grade_label"],
            "source_way_ids": sorted(source_way_ids),
            "road_classes": group["classes"],
            "way_count": len(ways),
            "arm_count": group["arm_count"],
            "minimum_arm_angle_deg": round(group["minimum_arm_angle_deg"], 4),
            "angle_bucket": group["angle_bucket"],
            "degree_bucket": group["degree_bucket"],
            "junction_position_spread_m": round(group["junction_position_spread_m"], 8),
            "corridor_context_m": corridor_context_m,
        })
        fixtures[fixture_name] = result

    if not fixtures:
        raise CitywideRoadBenchmarkError("no citywide OSM junction groups survived geometry validation")

    source = manifest.get("source") or {}
    extract = manifest.get("extract") or {}
    grade_counts = Counter(item["grade_label"] for item in selected)
    return {
        "schema_version": "1.0.0",
        "benchmark": "stl-citywide-osm-road-junctions",
        "source": {
            "provider": manifest.get("provider"),
            "license": manifest.get("license"),
            "pbf_url": source.get("url"),
            "pbf_downloaded_at_utc": source.get("downloaded_at_utc"),
            "pbf_sha256": source.get("sha256"),
            "extract_sha256": extract.get("sha256"),
            "feature_asset_sha256": manifest["assets"]["features"]["compressed_sha256"],
            "boundary_geoid": manifest.get("boundary", {}).get("geoid"),
            "coordinate_reference": manifest.get("coordinate_reference_system"),
        },
        "sampling": {
            "feature_count_scanned": feature_count,
            "aligned_highway_way_count": len(way_meta),
            "shared_node_count": len(node_refs),
            "candidate_grade_groups": len(candidate_pool),
            "candidate_pool_limit": maximum_candidates,
            "multi_grade_shared_node_count": multi_grade_nodes,
            "selected_group_count": len(fixtures),
            "maximum_sample_count": maximum_samples,
            "corridor_context_m": corridor_context_m,
            "selected_grade_group_counts": dict(sorted(grade_counts.items())),
        },
        "fixtures": fixtures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--maximum-samples", type=int, default=64)
    parser.add_argument("--maximum-candidates", type=int, default=512)
    parser.add_argument("--corridor-context-m", type=float, default=100.0)
    args = parser.parse_args()
    report = benchmark_citywide_osm_junctions(
        args.input_dir,
        maximum_samples=args.maximum_samples,
        maximum_candidates=args.maximum_candidates,
        corridor_context_m=args.corridor_context_m,
    )
    payload = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
