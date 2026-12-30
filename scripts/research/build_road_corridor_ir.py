#!/usr/bin/env python3
"""Build a deterministic, provenance-preserving road corridor intermediate representation.

This is an offline Stage 2 compiler input product. It does not union corridors,
triangulate surfaces, or change browser/runtime road assets.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import pyproj
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from shapely.affinity import translate
from shapely.geometry import LineString, MultiLineString, shape
from shapely.ops import transform as geometry_transform

from scripts.world.compile_citywide_microsoft_building_tiles import _transformer
from scripts.world.coordinate_transform import PROJECT_CRS, build_transform
from scripts.world.build_preview_terrain import ANCHOR
from scripts.world.compile_citywide_osm_road_tiles import _road_width_m

SCHEMA_VERSION = "1.0.0"
SOURCE_LICENSE = "ODbL-1.0"
SOURCE_PROVIDER = "OpenStreetMap contributors"
NODE_POSITION_TOLERANCE_M = 0.05

class RoadCorridorIRError(ValueError):
    """Raised when a source snapshot cannot be converted without ambiguity loss."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_asset(root: Path, relative: str) -> Path:
    path = Path(relative)
    if not relative or path.is_absolute() or ".." in path.parts:
        raise RoadCorridorIRError("source asset path must be a safe relative path")
    resolved_root = root.resolve()
    resolved = (resolved_root / path).resolve()
    if not resolved.is_relative_to(resolved_root):
        raise RoadCorridorIRError("source asset path escapes the source directory")
    return resolved


def _read_manifest(source_dir: Path) -> tuple[dict[str, Any], Path]:
    try:
        manifest = json.loads((source_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RoadCorridorIRError(f"cannot read source manifest: {error}") from error
    if manifest.get("license") != SOURCE_LICENSE or manifest.get("provider") != SOURCE_PROVIDER:
        raise RoadCorridorIRError("road corridor IR requires the OpenStreetMap ODbL-1.0 source")
    if manifest.get("coordinate_reference_system") != "OGC:CRS84 (longitude, latitude)":
        raise RoadCorridorIRError("source coordinates must be declared as OGC:CRS84")
    descriptor = (manifest.get("assets") or {}).get("features") or {}
    path = _safe_asset(source_dir, descriptor.get("path", ""))
    if not path.is_file():
        raise RoadCorridorIRError("source feature asset is missing")
    compressed = path.read_bytes()
    if _sha256(compressed) != descriptor.get("compressed_sha256"):
        raise RoadCorridorIRError("source feature asset checksum mismatch")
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
                    raise RoadCorridorIRError(f"invalid feature JSON at line {line_number}") from error
                if not isinstance(feature, dict):
                    raise RoadCorridorIRError(f"feature at line {line_number} is not an object")
                count += 1
                yield feature
    except (OSError, EOFError) as error:
        raise RoadCorridorIRError(f"cannot decompress source features: {error}") from error
    if count != expected_count:
        raise RoadCorridorIRError(f"source feature count mismatch: expected {expected_count}, read {count}")


def _grade_value(tags: dict[str, Any]) -> dict[str, Any]:
    raw_layer = tags.get("layer", "0")
    try:
        layer_number = int(str(raw_layer).strip())
        if str(layer_number) != str(raw_layer).strip() and str(raw_layer).strip() not in {f"+{layer_number}", f"{layer_number}.0"}:
            raise ValueError("non-integral layer")
        if not -10 <= layer_number <= 10:
            raise ValueError("layer outside supported OSM range")
    except (TypeError, ValueError):
        layer_number = None

    def flag(value: Any, positive_values: set[str]) -> str:
        if value is None:
            return "unknown"
        normalized = str(value).strip().lower()
        if normalized in {"", "no", "false", "0"}:
            return "no"
        if normalized in positive_values:
            return "yes"
        return "unknown"

    bridge = flag(
        tags.get("bridge", "no"),
        {"yes", "true", "1", "viaduct", "aqueduct", "movable", "covered", "building_passage", "boardwalk", "suspension", "cantilever", "trestle", "low_water_crossing"},
    )
    tunnel = flag(
        tags.get("tunnel", "no"),
        {"yes", "true", "1", "covered", "building_passage", "culvert", "avalanche_protector", "flooded"},
    )
    if bridge == "unknown" or tunnel == "unknown" or layer_number is None or (bridge == "yes" and tunnel == "yes"):
        classification = "ambiguous"
    elif bridge == "yes":
        classification = "bridge"
    elif tunnel == "yes":
        classification = "tunnel"
    elif layer_number == 0:
        classification = "ground"
    else:
        classification = "layer"
    signature = {"layer": layer_number, "bridge": bridge, "tunnel": tunnel}
    key = f"layer={layer_number if layer_number is not None else '?'}|bridge={bridge}|tunnel={tunnel}"
    return {"signature": signature, "key": key, "classification": classification}


def _operational_status(tags: dict[str, Any]) -> str:
    highway = str(tags.get("highway", "")).strip().lower()
    if highway in {"proposed", "construction", "planned"} or tags.get("construction"):
        return "non_operational"
    return "operational_or_unspecified"


def _width_evidence(tags: dict[str, Any]) -> dict[str, Any]:
    raw = tags.get("width")
    if isinstance(raw, str):
        value = raw.strip().lower().replace("meters", "m").replace("metres", "m")
        try:
            parsed = float(value[:-2].strip()) * 0.3048 if value.endswith("ft") else (
                float(value[:-1].strip()) * 0.3048 if value.endswith("'") else float(value.removesuffix("m").strip())
            )
            if math.isfinite(parsed) and 0.5 <= parsed <= 40:
                return {"width_m": parsed, "method": "explicit_width_tag", "source_value": raw, "confidence": "source_tag"}
        except ValueError:
            pass
    lanes = tags.get("lanes")
    if isinstance(lanes, str):
        try:
            count = float(lanes.split(";")[0].strip())
            if math.isfinite(count) and 1 <= count <= 12:
                return {"width_m": count * 3.2, "method": "lane_count_estimate", "source_value": lanes, "confidence": "derived_estimate"}
        except ValueError:
            pass
    return {
        "width_m": _road_width_m(tags),
        "method": "highway_class_default",
        "source_value": str(tags.get("highway", "unknown")),
        "confidence": "low_confidence_default",
    }


def _line_coordinates(geometry: Any) -> list[tuple[float, float]]:
    parts = list(geometry.geoms) if isinstance(geometry, MultiLineString) else [geometry]
    return [(float(x), float(y)) for part in parts for x, y, *_ in part.coords]


def _write_gzip(path: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    payload = b"".join(_canonical(record) + b"\n" for record in records)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            stream.write(payload)
    compressed = path.read_bytes()
    return {
        "path": path.name,
        "compression": "gzip",
        "bytes": len(compressed),
        "sha256": _sha256(compressed),
        "uncompressed_bytes": len(payload),
        "uncompressed_sha256": _sha256(payload),
        "record_count": len(records),
    }


def build_road_corridor_ir(source_dir: Path, output_dir: Path, *, grid_dir: Path | None = None) -> dict[str, Any]:
    source_dir = source_dir.resolve()
    output_dir = output_dir.resolve()
    source_manifest, feature_path = _read_manifest(source_dir)
    feature_count = int((source_manifest.get("assets") or {}).get("features", {}).get("feature_count", -1))
    configured_grid_dir = grid_dir or (Path(os.environ["STL_NADCON5_GRID_DIR"]) if os.environ.get("STL_NADCON5_GRID_DIR") else None)
    if configured_grid_dir is not None:
        try:
            transformer, _ = build_transform("OGC:CRS84", grid_dir=str(configured_grid_dir))
            anchor_e, anchor_n = transformer.transform(ANCHOR["longitude"], ANCHOR["latitude"], errcheck=True)
        except Exception as error:
            raise RoadCorridorIRError(f"pinned NADCON5 CRS84 to EPSG:6344 operation unavailable: {error}") from error
        transform_mode = "pinned_nadcon5_shared_coordinate_operation"
        grid_manifest_path = Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json"
        grid_manifest_sha256 = _sha256(grid_manifest_path.read_bytes())
        grid_directory = str(configured_grid_dir.resolve())
    else:
        # Unit-test/legacy compatibility only. The production CLI requires --grid-dir.
        transformer, anchor_e, anchor_n = _transformer()
        transform_mode = "legacy_unpinned_test_compatibility"
        grid_manifest_sha256 = None
        grid_directory = None
    if not transformer.description or "ballpark" in transformer.description.casefold():
        raise RoadCorridorIRError("CRS84 to EPSG:6344 requires a non-ballpark coordinate operation")
    if not all(math.isfinite(value) for value in (anchor_e, anchor_n)):
        raise RoadCorridorIRError("projected preview anchor is non-finite")
    transform_accuracy = transformer.accuracy
    if configured_grid_dir is not None and (
        transform_accuracy is None or not math.isfinite(transform_accuracy) or transform_accuracy < 0 or transform_accuracy > 5.0
    ):
        raise RoadCorridorIRError("pinned CRS84 to EPSG:6344 operation accuracy is unknown or exceeds 5.0 m")

    corridors: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    node_refs: dict[int, list[dict[str, Any]]] = defaultdict(list)
    node_positions: dict[int, tuple[float, float]] = {}
    feature_scan_count = 0
    network_line_count = 0
    duplicate_way_ids = set()
    seen_way_ids: set[str] = set()
    max_node_spread = 0.0
    quarantine_reasons: Counter[str] = Counter()
    road_class_counts: Counter[str] = Counter()
    width_method_counts: Counter[str] = Counter()

    for feature in _iter_features(feature_path, feature_count):
        feature_scan_count += 1
        properties = feature.get("properties") or {}
        if properties.get("source_object_type") != "way" or properties.get("geometry_role") != "line" or "transportation" not in (properties.get("layers") or []):
            continue
        tags = properties.get("tags") or {}
        if not isinstance(tags.get("highway"), str) or not tags["highway"]:
            continue
        network_line_count += 1
        object_id = properties.get("source_object_id")
        if not isinstance(object_id, str) or not object_id.isdigit():
            quarantined.append({"source_feature_id": feature.get("id"), "source_object_id": str(object_id), "reason": "invalid_source_way_identity"})
            quarantine_reasons["invalid_source_way_identity"] += 1
            continue
        way_id = f"osm:way:{object_id}"
        node_ids = properties.get("way_node_ids")
        if properties.get("way_node_alignment") is not True or not isinstance(node_ids, list) or len(node_ids) < 2 or any(isinstance(value, bool) or not isinstance(value, int) for value in node_ids):
            quarantined.append({"source_feature_id": feature.get("id"), "source_way_id": way_id, "reason": "missing_or_unaligned_node_sequence"})
            quarantine_reasons["missing_or_unaligned_node_sequence"] += 1
            continue
        try:
            geometry = shape(feature.get("geometry") or {})
            if geometry.is_empty or not geometry.is_valid or geometry.geom_type != "LineString":
                raise ValueError("unsupported_or_invalid_line_geometry")
            coordinates = _line_coordinates(geometry)
            if len(coordinates) != len(node_ids):
                raise ValueError("node_coordinate_count_mismatch")
            projected = geometry_transform(transformer.transform, geometry)
            local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
            local_coordinates = _line_coordinates(local)
            if len(local_coordinates) != len(node_ids) or any(not math.isfinite(value) for point in local_coordinates for value in point):
                raise ValueError("projected_node_alignment_or_coordinate_failure")
        except Exception as error:
            reason = str(error) if str(error) in {
                "unsupported_or_invalid_line_geometry", "node_coordinate_count_mismatch",
                "projected_node_alignment_or_coordinate_failure",
            } else "geometry_projection_failure"
            quarantined.append({"source_feature_id": feature.get("id"), "source_way_id": way_id, "reason": reason})
            quarantine_reasons[reason] += 1
            continue

        if way_id in seen_way_ids:
            duplicate_way_ids.add(way_id)
            continue
        seen_way_ids.add(way_id)
        width = _width_evidence(tags)
        grade = _grade_value(tags)
        road_class_counts[tags["highway"]] += 1
        width_method_counts[width["method"]] += 1
        record = {
            "corridor_id": way_id,
            "source": {
                "provider": SOURCE_PROVIDER,
                "license": SOURCE_LICENSE,
                "object_type": "way",
                "object_id": object_id,
                "version": properties.get("source_version"),
                "timestamp": properties.get("source_timestamp"),
                "snapshot_sha256": source_manifest.get("source", {}).get("sha256"),
            },
            "geometry": {
                "type": "LineString",
                "coordinate_reference": "EPSG:6344-local-preview-frame",
                "coordinates": [[x, y] for x, y in local_coordinates],
            },
            "node_ids": node_ids,
            "road_class": tags["highway"],
            "operational_status": _operational_status(tags),
            "width": width,
            "grade": grade,
            "semantics": dict(sorted(tags.items())),
            "topology": {
                "start_node_id": node_ids[0],
                "end_node_id": node_ids[-1],
                "closed_way": node_ids[0] == node_ids[-1],
                "node_count": len(node_ids),
            },
        }
        corridors.append(record)
        for node_index, node_id in enumerate(node_ids):
            position = local_coordinates[node_index]
            prior = node_positions.get(node_id)
            if prior is not None:
                spread = math.hypot(position[0] - prior[0], position[1] - prior[1])
                max_node_spread = max(max_node_spread, spread)
                if spread > NODE_POSITION_TOLERANCE_M:
                    raise RoadCorridorIRError(f"shared OSM node {node_id} differs by {spread:.6f} m")
            else:
                node_positions[node_id] = position
            arms = []
            if node_index > 0:
                neighbor = local_coordinates[node_index - 1]
                length = math.hypot(neighbor[0] - position[0], neighbor[1] - position[1])
                if length > 1e-6:
                    arms.append({"neighbor_node_id": node_ids[node_index - 1], "direction": "toward_previous", "vector_local_m": [neighbor[0] - position[0], neighbor[1] - position[1]], "length_m": length})
            if node_index + 1 < len(node_ids):
                neighbor = local_coordinates[node_index + 1]
                length = math.hypot(neighbor[0] - position[0], neighbor[1] - position[1])
                if length > 1e-6:
                    arms.append({"neighbor_node_id": node_ids[node_index + 1], "direction": "toward_next", "vector_local_m": [neighbor[0] - position[0], neighbor[1] - position[1]], "length_m": length})
            node_refs[node_id].append({
                "corridor_id": way_id,
                "node_index": node_index,
                "grade": grade,
                "arms": arms,
            })

    if duplicate_way_ids:
        raise RoadCorridorIRError(f"duplicate aligned highway way identities: {len(duplicate_way_ids)}")
    if not corridors:
        raise RoadCorridorIRError("no aligned highway corridors could be compiled")
    if max_node_spread > NODE_POSITION_TOLERANCE_M:
        raise RoadCorridorIRError("shared node coordinate consistency exceeds tolerance")

    junctions = []
    cross_grade_node_count = 0
    shared_node_count = 0
    for node_id in sorted(node_refs):
        references = node_refs[node_id]
        unique_ways = {item["corridor_id"] for item in references}
        if len(unique_ways) < 2:
            continue
        shared_node_count += 1
        by_grade: dict[str, list[dict[str, Any]]] = defaultdict(list)
        grade_classes: dict[str, str] = {}
        for reference in references:
            key = reference["grade"]["key"]
            by_grade[key].append(reference)
            grade_classes[key] = reference["grade"]["classification"]
        cross_grade = len(by_grade) > 1
        if cross_grade:
            cross_grade_node_count += 1
        groups = []
        for grade_key in sorted(by_grade):
            members = by_grade[grade_key]
            member_way_ids = sorted({item["corridor_id"] for item in members})
            classification = grade_classes[grade_key]
            if classification == "ambiguous":
                connection = "ambiguous_grade_do_not_union"
            elif len(by_grade) > 1 and len(member_way_ids) < 2:
                connection = "grade_conflict_do_not_union"
            elif len(member_way_ids) >= 2:
                connection = "same_grade_connection_candidate"
            else:
                connection = "single_way_grade_group"
            groups.append({
                "grade_group_key": grade_key,
                "grade_classification": classification,
                "connection_status": connection,
                "corridor_ids": member_way_ids,
                "arms": sorted(
                    [
                        {
                            "corridor_id": item["corridor_id"],
                            "node_index": item["node_index"],
                            **arm,
                        }
                        for item in members for arm in item["arms"]
                    ],
                    key=lambda arm: (arm["corridor_id"], arm["node_index"], arm["direction"]),
                ),
            })
        junctions.append({
            "junction_id": f"osm:node:{node_id}",
            "source_node_id": node_id,
            "position_local_m": list(node_positions[node_id]),
            "distinct_corridor_count": len(unique_ways),
            "cross_grade_shared_node": cross_grade,
            "grade_groups": groups,
        })

    grade_class_counts = Counter(
        group["grade_classification"]
        for junction in junctions for group in junction["grade_groups"]
    )
    connection_status_counts = Counter(
        group["connection_status"]
        for junction in junctions for group in junction["grade_groups"]
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    corridors.sort(key=lambda item: item["corridor_id"])
    quarantined.sort(key=lambda item: (item.get("source_way_id", ""), item["reason"]))
    junctions.sort(key=lambda item: item["source_node_id"])
    corridor_asset = _write_gzip(output_dir / "corridors.jsonl.gz", corridors)
    junction_asset = _write_gzip(output_dir / "junctions.jsonl.gz", junctions)
    quarantine_asset = _write_gzip(output_dir / "quarantine.jsonl.gz", quarantined)

    manifest = {
        "type": "STLRoadCorridorIR",
        "schema_version": SCHEMA_VERSION,
        "compiler": "scripts/research/build_road_corridor_ir.py",
        "coordinate_reference": {
            "source": "OGC:CRS84",
            "projected": PROJECT_CRS,
            "units": "metres",
            "axis_order": ["east", "north"],
            "frame": "temporary-simulation-frame-not-production-world-origin",
            "anchor_projected_m": [anchor_e, anchor_n],
            "transform": {
                "mode": transform_mode,
                "operation": transformer.description,
                "operation_accuracy_m": None if transform_accuracy is None or transform_accuracy < 0 else float(transform_accuracy),
                "grid_directory": grid_directory,
                "grid_manifest_sha256": grid_manifest_sha256,
                "pyproj_version": pyproj.__version__,
                "proj_version": pyproj.proj_version_str,
            },
        },
        "source": {
            "provider": SOURCE_PROVIDER,
            "license": SOURCE_LICENSE,
            "source_url": source_manifest.get("source", {}).get("url"),
            "downloaded_at_utc": source_manifest.get("source", {}).get("downloaded_at_utc"),
            "pbf_sha256": source_manifest.get("source", {}).get("sha256"),
            "extract_sha256": source_manifest.get("extract", {}).get("sha256"),
            "feature_asset_sha256": (source_manifest.get("assets") or {}).get("features", {}).get("compressed_sha256"),
        },
        "policy": {
            "node_position_tolerance_m": NODE_POSITION_TOLERANCE_M,
            "grade_rule": "only explicit, compatible grade signatures become same-grade connection candidates; ambiguous signatures are never union candidates",
            "width_rule": "explicit width tag, else lane-count estimate, else documented highway-class default",
            "centerline_policy": "source-derived coordinates; no geometric snapping or centerline movement",
        },
        "summary": {
            "feature_count_scanned": feature_scan_count,
            "transportation_highway_line_count": network_line_count,
            "aligned_corridor_count": len(corridors),
            "quarantined_count": len(quarantined),
            "quarantine_reasons": dict(sorted(quarantine_reasons.items())),
            "corridor_road_class_counts": dict(sorted(road_class_counts.items())),
            "corridor_width_method_counts": dict(sorted(width_method_counts.items())),
            "junction_grade_class_counts": dict(sorted(grade_class_counts.items())),
            "junction_connection_status_counts": dict(sorted(connection_status_counts.items())),
            "ambiguous_grade_group_count": grade_class_counts["ambiguous"],
            "shared_node_count": shared_node_count,
            "cross_grade_shared_node_count": cross_grade_node_count,
            "junction_group_count": sum(len(item["grade_groups"]) for item in junctions),
            "max_shared_node_position_spread_m": max_node_spread,
        },
        "assets": {
            "corridors": corridor_asset,
            "junctions": junction_asset,
            "quarantine": quarantine_asset,
        },
    }
    manifest_bytes = _canonical(manifest) + b"\n"
    manifest["manifest_sha256"] = _sha256(manifest_bytes)
    (output_dir / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    return {"status": "passed", "manifest": manifest}


def validate_road_corridor_ir(output_dir: Path) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("type") != "STLRoadCorridorIR" or manifest.get("schema_version") != SCHEMA_VERSION:
        raise RoadCorridorIRError("unsupported road corridor IR schema")
    expected_manifest_hash = manifest.pop("manifest_sha256", None)
    if not isinstance(expected_manifest_hash, str) or _sha256(_canonical(manifest) + b"\n") != expected_manifest_hash:
        raise RoadCorridorIRError("road corridor IR manifest checksum mismatch")
    verified_records = {}
    for name, descriptor in manifest.get("assets", {}).items():
        path = _safe_asset(output_dir, descriptor["path"])
        compressed = path.read_bytes()
        if len(compressed) != descriptor["bytes"] or _sha256(compressed) != descriptor["sha256"]:
            raise RoadCorridorIRError(f"{name} compressed asset integrity failure")
        raw = gzip.decompress(compressed)
        if len(raw) != descriptor["uncompressed_bytes"] or _sha256(raw) != descriptor["uncompressed_sha256"]:
            raise RoadCorridorIRError(f"{name} uncompressed asset integrity failure")
        records = [json.loads(line) for line in raw.splitlines() if line]
        if len(records) != descriptor["record_count"]:
            raise RoadCorridorIRError(f"{name} record count mismatch")
        verified_records[name] = records
    corridor_ids = {item["corridor_id"] for item in verified_records.get("corridors", [])}
    if len(corridor_ids) != len(verified_records.get("corridors", [])):
        raise RoadCorridorIRError("corridor IDs are not unique")
    for junction in verified_records.get("junctions", []):
        if not isinstance(junction.get("source_node_id"), int) or not junction.get("grade_groups"):
            raise RoadCorridorIRError("junction record is missing its source node or grade groups")
        for group in junction["grade_groups"]:
            ids = group.get("corridor_ids", [])
            if any(corridor_id not in corridor_ids for corridor_id in ids):
                raise RoadCorridorIRError("junction references an unknown corridor")
            status = group.get("connection_status")
            if group.get("grade_classification") == "ambiguous" and status != "ambiguous_grade_do_not_union":
                raise RoadCorridorIRError("ambiguous grade group was incorrectly marked joinable")
            if (
                junction.get("cross_grade_shared_node")
                and len(ids) == 1
                and group.get("grade_classification") != "ambiguous"
                and status != "grade_conflict_do_not_union"
            ):
                raise RoadCorridorIRError("single-way cross-grade group was not quarantined from union")
            if status == "same_grade_connection_candidate" and (len(ids) < 2 or group.get("grade_classification") == "ambiguous"):
                raise RoadCorridorIRError("invalid same-grade connection candidate")
    return {"status": "passed", "schema_version": SCHEMA_VERSION, "summary": manifest["summary"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--grid-dir", type=Path, required=True, help="Checksum-verified pinned NADCON5 grid directory")
    args = parser.parse_args()
    result = build_road_corridor_ir(args.input_dir, args.output_dir, grid_dir=args.grid_dir)
    print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False))
    print(json.dumps(validate_road_corridor_ir(args.output_dir), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
