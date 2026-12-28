#!/usr/bin/env python3
"""Validate and measure pre-baked spatial tile package candidates.

This tool does not bake geometry or claim browser/GPU performance. It measures
package manifests and axis-aligned camera-window request estimates only.
"""
from __future__ import annotations
import argparse, gzip, hashlib, json, math
from pathlib import Path
from typing import Any

def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

def _bounds(value: Any, label: str) -> tuple[float, ...]:
    if not isinstance(value, list) or len(value) != 6 or not all(_finite(v) for v in value):
        raise ValueError(f"{label}: bounds must be six finite numbers [minX,minY,minZ,maxX,maxY,maxZ]")
    result = tuple(float(v) for v in value)
    if any(result[i] >= result[i + 3] for i in range(3)):
        raise ValueError(f"{label}: each minimum bound must be less than its maximum")
    return result

def _intersects(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return all(a[i] <= b[i + 3] and a[i + 3] >= b[i] for i in range(3))

def _content_path(root: Path, raw: Any) -> Path:
    if not isinstance(raw, str) or not raw:
        raise ValueError("tile content must be a non-empty relative path")
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"unsafe tile content path: {raw}")
    base, resolved = root.resolve(), (root / path).resolve()
    if resolved != base and base not in resolved.parents:
        raise ValueError(f"tile content escapes package root: {raw}")
    if not resolved.is_file():
        raise ValueError(f"tile content file does not exist: {raw}")
    return resolved

def inspect_manifest(manifest_path: Path) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("manifest schema_version must be 1")
    candidate = data.get("candidate")
    if candidate not in ("ogc-3d-tiles", "custom-index"):
        raise ValueError("candidate must be 'ogc-3d-tiles' or 'custom-index'")
    snapshot = data.get("source_snapshot_sha256")
    if not isinstance(snapshot, str) or len(snapshot) != 64 or any(c not in "0123456789abcdef" for c in snapshot.lower()):
        raise ValueError("source_snapshot_sha256 must be a 64-character hexadecimal SHA-256")
    expected = data.get("expected_feature_ids")
    if not isinstance(expected, list) or not expected or any(not isinstance(v, str) or not v for v in expected):
        raise ValueError("expected_feature_ids must be a non-empty list of non-empty strings")
    if len(set(expected)) != len(expected):
        raise ValueError("expected_feature_ids contains duplicates")
    tiles = data.get("tiles")
    if not isinstance(tiles, list) or not tiles:
        raise ValueError("tiles must be a non-empty list")
    tile_ids, feature_ids, metrics = set(), set(), []
    raw_total = gzip_total = 0
    for tile in tiles:
        if not isinstance(tile, dict):
            raise ValueError("each tile must be an object")
        tile_id = tile.get("id")
        if not isinstance(tile_id, str) or not tile_id or tile_id in tile_ids:
            raise ValueError("tile IDs must be unique non-empty strings")
        tile_ids.add(tile_id)
        bounds = _bounds(tile.get("bounds"), f"tile {tile_id}")
        ids = tile.get("feature_ids")
        if not isinstance(ids, list) or any(not isinstance(v, str) or not v for v in ids):
            raise ValueError(f"tile {tile_id}: feature_ids must be a list of non-empty strings")
        if len(set(ids)) != len(ids):
            raise ValueError(f"tile {tile_id}: duplicate feature IDs")
        overlap = feature_ids.intersection(ids)
        if overlap:
            raise ValueError(f"features assigned to multiple tiles: {sorted(overlap)}")
        feature_ids.update(ids)
        payload = _content_path(manifest_path.parent, tile.get("content")).read_bytes()
        if not payload:
            raise ValueError(f"tile {tile_id}: content payload is empty")
        compressed = gzip.compress(payload, mtime=0)
        raw_size, compressed_size = len(payload), len(compressed)
        raw_total += raw_size
        gzip_total += compressed_size
        metrics.append({"id": tile_id, "feature_count": len(ids), "raw_bytes": raw_size,
                        "gzip_bytes": compressed_size, "sha256": hashlib.sha256(payload).hexdigest(),
                        "bounds": list(bounds)})
    missing, unexpected = set(expected) - feature_ids, feature_ids - set(expected)
    if missing or unexpected:
        raise ValueError(f"feature conservation failed; missing={sorted(missing)}, unexpected={sorted(unexpected)}")
    scenarios = data.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("scenarios must be a non-empty list")
    scenario_ids, scenario_metrics = set(), []
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            raise ValueError("each scenario must be an object")
        sid = scenario.get("id")
        if not isinstance(sid, str) or not sid or sid in scenario_ids:
            raise ValueError("scenario IDs must be unique non-empty strings")
        scenario_ids.add(sid)
        view = _bounds(scenario.get("bounds"), f"scenario {sid}")
        visible = [t for t in metrics if _intersects(tuple(t["bounds"]), view)]
        scenario_metrics.append({"id": sid, "bounds": list(view), "estimated_requests": len(visible),
            "estimated_raw_bytes": sum(t["raw_bytes"] for t in visible),
            "estimated_gzip_bytes": sum(t["gzip_bytes"] for t in visible),
            "visible_tile_ids": [t["id"] for t in visible]})
    return {"report_schema_version": 1, "candidate": candidate, "source_snapshot_sha256": snapshot.lower(),
        "tile_count": len(metrics), "feature_count": len(expected),\n        "feature_id_sha256": hashlib.sha256("\\n".join(sorted(expected)).encode("utf-8")).hexdigest(), "total_raw_bytes": raw_total,
        "total_gzip_bytes": gzip_total, "largest_tile_raw_bytes": max(t["raw_bytes"] for t in metrics),
        "largest_tile_gzip_bytes": max(t["gzip_bytes"] for t in metrics), "tiles": metrics,
        "scenarios": scenario_metrics,
        "limitations": ["AABB intersections estimate requests; they are not view-frustum visibility.",
        "gzip sizes are local deterministic estimates, not measured HTTP transfer sizes.",
        "No browser fetch/decode, GPU, memory, frame-time, cache, or reliability metrics are measured.",
        "Payload bytes are opaque; glTF and 3D Tiles conformance require separate validators."]}

def compare_reports(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    if left.get("source_snapshot_sha256") != right.get("source_snapshot_sha256"):
        raise ValueError("candidate reports use different source snapshots")
    if left.get("feature_count") != right.get("feature_count"):
        raise ValueError("candidate reports have different feature counts")
    a, b = {s["id"]: s for s in left["scenarios"]}, {s["id"]: s for s in right["scenarios"]}
    if a.keys() != b.keys():
        raise ValueError("candidate reports use different scenario IDs")
    return {"comparison_schema_version": 1, "source_snapshot_sha256": left["source_snapshot_sha256"],
        "candidates": [left["candidate"], right["candidate"]],
        "totals": {left["candidate"]: {"tiles": left["tile_count"], "raw_bytes": left["total_raw_bytes"], "gzip_bytes": left["total_gzip_bytes"]},
                   right["candidate"]: {"tiles": right["tile_count"], "raw_bytes": right["total_raw_bytes"], "gzip_bytes": right["total_gzip_bytes"]}},
        "scenarios": [{"id": key, left["candidate"]: a[key], right["candidate"]: b[key]} for key in sorted(a)],
        "limitations": ["Valid only for equivalent payload fidelity and the same immutable feature snapshot.",
                       "AABB request estimates are not browser view-frustum measurements.",
                       "Physical-browser tests are required for latency, memory, rendering, and resilience."]}

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("REPORT_A", "REPORT_B"))
    args = parser.parse_args()
    if args.compare:
        result = compare_reports(*(json.loads(p.read_text(encoding="utf-8")) for p in args.compare))
    elif args.manifest and args.output:
        result = inspect_manifest(args.manifest)
    else:
        parser.error("provide --manifest and --output, or --compare REPORT_A REPORT_B")
    if args.output and not args.compare:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
