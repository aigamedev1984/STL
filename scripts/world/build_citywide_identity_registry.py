#!/usr/bin/env python3
"""Build a reproducible citywide STL persistent-identity registry from a world candidate."""
from __future__ import annotations
import argparse, gzip, hashlib, json, os, re, sys, tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.world.semantic_identity import IdentityError, alias_key, build_identity_registry, validate_identity_registry

class PackageError(ValueError):
    """A world candidate cannot safely be converted to persistent identities."""


class DecompressionBudget:
    """Bound per-asset and aggregate decompressed bytes before JSON parsing."""
    def __init__(self, max_asset_bytes: int = 64 * 1024 * 1024, max_total_bytes: int = 1024 * 1024 * 1024):
        self.max_asset_bytes = max_asset_bytes
        self.max_total_bytes = max_total_bytes
        self.total_bytes = 0

    def read(self, path: Path) -> bytes:
        try:
            with gzip.open(path, "rb") as stream:
                raw = stream.read(self.max_asset_bytes + 1)
        except Exception as exc:
            raise PackageError(f"Unable to decompress {path}: {exc}") from exc
        if len(raw) > self.max_asset_bytes:
            raise PackageError(f"Decompressed asset exceeds per-file limit: {path}")
        if self.total_bytes + len(raw) > self.max_total_bytes:
            raise PackageError("Candidate exceeds aggregate decompression budget.")
        self.total_bytes += len(raw)
        return raw


MAX_TILE_FEATURES = 10000
MAX_RELEASE_ASSETS = 10000
MAX_SINGLE_COMPRESSED_ASSET_BYTES = 128 * 1024 * 1024
MAX_TOTAL_COMPRESSED_ASSET_BYTES = 512 * 1024 * 1024
MAX_TOTAL_SOURCE_FEATURES = 500000


def write_json_atomic(path: Path, value: Any) -> None:
    """Write complete JSON beside the destination, then atomically replace it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
            temporary_path = Path(stream.name)
            json.dump(value, stream, indent=2, sort_keys=True, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PackageError(f"Invalid JSON at {path}: {exc}") from exc


def safe_asset(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise PackageError(f"Invalid asset path: {relative!r}")
    rel = Path(relative)
    if rel.is_absolute() or any(part in {"", ".", ".."} for part in rel.parts):
        raise PackageError(f"Unsafe asset path: {relative}")
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise PackageError(f"Symlink is not permitted in release assets: {relative}")
    path = (root / rel).resolve()
    if root.resolve() not in path.parents:
        raise PackageError(f"Asset escapes release root: {relative}")
    if not path.is_file():
        raise PackageError(f"Missing or non-regular asset: {relative}")
    return path


def verify_release(root: Path, allow_incomplete: bool) -> dict[str, Any]:
    manifest = read_json(root / "world-release.json")
    if manifest.get("type") != "STLStaticWorldRelease" or manifest.get("schema_version") != "1.0.0":
        raise PackageError("Unsupported world-release manifest.")
    if manifest.get("deployable") is not True and not allow_incomplete:
        raise PackageError("Candidate is not deployable; pass --allow-incomplete-candidate for audit/reconciliation only.")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or len(assets) != manifest.get("asset_count") or len(assets) > MAX_RELEASE_ASSETS:
        raise PackageError("Release asset count is invalid or exceeds the configured limit.")
    if sum(asset.get("bytes", 0) for asset in assets if isinstance(asset, dict)) != manifest.get("total_asset_bytes"):
        raise PackageError("Release total asset byte count does not reconcile.")
    if manifest.get("total_asset_bytes", 0) > MAX_TOTAL_COMPRESSED_ASSET_BYTES:
        raise PackageError("Release exceeds total compressed asset byte limit.")
    seen_paths = set()
    for i, asset in enumerate(assets):
        if not isinstance(asset, dict):
            raise PackageError(f"Invalid release asset record {i}.")
        relative = asset.get("path")
        if relative in seen_paths:
            raise PackageError(f"Duplicate release asset path: {relative}")
        seen_paths.add(relative)
        if not isinstance(asset.get("bytes"), int) or asset["bytes"] < 0 or asset["bytes"] > MAX_SINGLE_COMPRESSED_ASSET_BYTES:
            raise PackageError(f"Release asset exceeds compressed byte limits: {relative}")
        if not re.fullmatch(r"[0-9a-f]{64}", str(asset.get("sha256", ""))):
            raise PackageError(f"Invalid release asset SHA-256: {relative}")
        path = safe_asset(root, relative)
        raw = path.read_bytes()
        if len(raw) != asset.get("bytes") or hashlib.sha256(raw).hexdigest() != asset.get("sha256"):
            raise PackageError(f"Release asset integrity mismatch: {asset.get('path')}")
    return manifest


def read_gzip_json(path: Path, budget: DecompressionBudget | None = None) -> Any:
    budget = budget or DecompressionBudget()
    try:
        return json.loads(budget.read(path).decode("utf-8"))
    except PackageError:
        raise
    except Exception as exc:
        raise PackageError(f"Invalid gzip JSON at {path}: {exc}") from exc


def read_jsonl_gzip(path: Path, budget: DecompressionBudget | None = None) -> Iterable[dict[str, Any]]:
    budget = budget or DecompressionBudget()
    try:
        raw = budget.read(path)
        for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
            if not line.strip():
                continue
            if len(line.encode("utf-8")) > 1024 * 1024:
                raise PackageError(f"JSONL record exceeds 1 MiB at {path}:{number}")
            item = json.loads(line)
            if not isinstance(item, dict):
                raise PackageError(f"Expected object at {path}:{number}")
            yield item
    except PackageError:
        raise
    except Exception as exc:
        raise PackageError(f"Invalid gzip JSONL at {path}: {exc}") from exc


def source(provider: str, dataset: str, source_id: str, license_id: str) -> dict[str, str]:
    return {"provider": provider, "dataset": dataset, "source_id": source_id, "license": license_id}


def osm_source_id(raw: str) -> str:
    match = re.fullmatch(r"osm:(node|way|relation):(\d+)", raw)
    if not match:
        raise PackageError(f"Unsupported OSM source feature ID: {raw}")
    return {"node": "n", "way": "w", "relation": "r"}[match.group(1)] + match.group(2)


def load_buildings(root: Path, budget: DecompressionBudget | None = None) -> list[dict[str, Any]]:
    budget = budget or DecompressionBudget()
    index = read_json(root / "citywide-building-tiles/building-tile-index.json")
    result: dict[str, dict[str, Any]] = {}
    for tile in index["tiles"]:
        geometry = read_gzip_json(safe_asset(root / "citywide-building-tiles", tile["geometry_asset"]["file"]), budget)
        semantics = read_gzip_json(safe_asset(root / "citywide-building-tiles", tile["semantic_asset"]["file"]), budget)
        if len(geometry.get("features", [])) > MAX_TILE_FEATURES or len(semantics.get("features", [])) > MAX_TILE_FEATURES:
            raise PackageError("Building tile exceeds feature-count limit.")
        if geometry.get("feature_count") != len(geometry.get("features", [])) or semantics.get("feature_count") != len(semantics.get("features", [])):
            raise PackageError("Building tile feature count mismatch.")
        semantic_by_id = {x.get("microsoft_feature_id"): x for x in semantics["features"]}
        geometry_ids = {x.get("id") for x in geometry["features"]}
        if len(semantic_by_id) != len(semantics["features"]) or set(semantic_by_id) != geometry_ids:
            raise PackageError("Microsoft geometry and semantic sidecar feature sets differ.")
        for feature in geometry["features"]:
            fid, provenance = feature.get("id"), feature.get("provenance")
            if not isinstance(fid, str) or not isinstance(provenance, dict):
                raise PackageError("Building feature is missing ID or provenance.")
            if fid in result:
                raise PackageError(f"Duplicate Microsoft building across tiles: {fid}")
            if fid != f"microsoft:global:{provenance.get('release')}:{provenance.get('source_id')}":
                raise PackageError(f"Microsoft building ID does not match provenance: {fid}")
            result[fid] = {"id": f"building:{fid}", "kind": "building", "provenance": [source(
                provenance["provider"], provenance["dataset"], provenance["source_id"], provenance["license"])]}
    if len(result) != index["summary"]["feature_count"]:
        raise PackageError("Microsoft building count does not reconcile with tile index.")
    return list(result.values())


def load_roads(root: Path, budget: DecompressionBudget | None = None) -> list[dict[str, Any]]:
    budget = budget or DecompressionBudget()
    catalog = root / "citywide-road-tiles/topology/feature-catalog.jsonl.gz"
    result, seen = [], set()
    for item in read_jsonl_gzip(catalog, budget):
        raw_id, source_object_id = item.get("id"), str(item.get("source_object_id", ""))
        if raw_id != f"osm:way:{source_object_id}" or not source_object_id.isdigit():
            raise PackageError(f"Road feature catalog has inconsistent source identity: {raw_id}")
        if raw_id in seen:
            raise PackageError(f"Duplicate road source identity: {raw_id}")
        seen.add(raw_id)
        result.append({"id": f"road:{raw_id}", "kind": "road", "provenance": [source(
            "openstreetmap", "upstream:road", "w" + source_object_id, "ODbL-1.0")]})
    index = read_json(root / "citywide-road-tiles/road-tile-index.json")
    if len(result) != index.get("summary", {}).get("source_way_count"):
        raise PackageError("Road feature catalog count does not reconcile with tile index.")
    return result


def load_fragment_layer(root: Path, folder: str, index_name: str, kind: str, dataset: str, budget: DecompressionBudget | None = None) -> list[dict[str, Any]]:
    budget = budget or DecompressionBudget()
    index = read_json(root / folder / index_name)
    by_source: dict[str, dict[str, Any]] = {}
    fragment_ids, source_metadata = set(), {}
    for tile in index["tiles"]:
        layer = read_gzip_json(safe_asset(root / folder, tile["asset"]["file"]), budget)
        if len(layer.get("features", [])) > MAX_TILE_FEATURES:
            raise PackageError(f"{kind} tile exceeds feature-count limit.")
        if layer.get("feature_count") != len(layer.get("features", [])):
            raise PackageError(f"{kind} tile feature count mismatch: {tile.get('tile_id')}")
        for fragment in layer["features"]:
            fragment_id, source_id = fragment.get("fragment_id"), fragment.get("source_feature_id")
            if not isinstance(fragment_id, str) or not isinstance(source_id, str):
                raise PackageError(f"{kind} fragment missing stable source ID.")
            if fragment_id in fragment_ids:
                raise PackageError(f"Duplicate {kind} fragment ID: {fragment_id}")
            fragment_ids.add(fragment_id)
            signature = (fragment.get("category"), fragment.get("name"), json.dumps(fragment.get("tags", {}), sort_keys=True, ensure_ascii=False))
            if source_id in source_metadata and source_metadata[source_id] != signature:
                raise PackageError(f"Conflicting source metadata across {kind} fragments: {source_id}")
            source_metadata[source_id] = signature
            if source_id not in by_source:
                by_source[source_id] = {"id": f"{kind}:{source_id}", "kind": kind, "provenance": [source(
                    "openstreetmap", dataset, osm_source_id(source_id), "ODbL-1.0")]}
    expected_fragments = index.get("summary", {}).get("fragment_count")
    if expected_fragments is not None and len(fragment_ids) != expected_fragments:
        raise PackageError(f"{kind} fragment count does not reconcile: {len(fragment_ids)} != {expected_fragments}")
    expected = index.get("summary", {}).get("source_feature_count")
    if expected is not None and len(by_source) != expected:
        raise PackageError(f"{kind} unique source count does not reconcile: {len(by_source)} != {expected}")
    return list(by_source.values())


def load_places(root: Path, budget: DecompressionBudget | None = None) -> list[dict[str, Any]]:
    budget = budget or DecompressionBudget()
    folder = root / "citywide-business-semantics"
    index = read_json(folder / "business-tile-index.json")
    result: dict[str, dict[str, Any]] = {}
    source_type_counts = Counter()
    for tile in index["tiles"]:
        data = read_gzip_json(safe_asset(folder, tile["asset"]["file"]), budget)
        if len(data.get("features", [])) > MAX_TILE_FEATURES:
            raise PackageError("Business tile exceeds feature-count limit.")
        if data.get("feature_count") != len(data.get("features", [])):
            raise PackageError("Business tile feature count mismatch.")
        for building in data["features"]:
            for place in building.get("places", []):
                kind, place_id = place.get("source_type"), place.get("place_id")
                if kind == "overture":
                    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", str(place_id), re.I):
                        raise PackageError(f"Invalid Overture place ID: {place_id}")
                    feature = {"id": f"place:overture:{place_id}", "kind": "place", "provenance": [source(
                        "overture maps foundation", "places", place_id, "CDLA-Permissive-2.0")]}
                elif kind == "osm":
                    feature = {"id": f"place:{place_id}", "kind": "place", "provenance": [source(
                        "openstreetmap", "upstream:place", osm_source_id(place_id), "ODbL-1.0")]}
                else:
                    raise PackageError(f"Unsupported business place source type: {kind}")
                if feature["id"] in result:
                    raise PackageError(f"Duplicate assigned place ID: {feature['id']}")
                result[feature["id"]] = feature
                source_type_counts[kind] += 1
    for name in ("unassigned-places.jsonl.gz", "ambiguous-places.jsonl.gz"):
        for place in read_jsonl_gzip(folder / name, budget):
            place_id = place.get("place_id")
            if not isinstance(place_id, str) or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", place_id, re.I):
                raise PackageError(f"Invalid Overture place ID in {name}: {place_id}")
            feature_id = f"place:overture:{place_id}"
            if feature_id in result:
                raise PackageError(f"Duplicate Overture place across assigned/unassigned/ambiguous records: {place_id}")
            result[feature_id] = {"id": feature_id, "kind": "place", "provenance": [source(
                "overture maps foundation", "places", place_id, "CDLA-Permissive-2.0")]}
            source_type_counts["overture"] += 1
    expected_overture = index.get("summary", {}).get("place_count")
    if expected_overture is not None and source_type_counts["overture"] != expected_overture:
        raise PackageError(f"Overture place count does not reconcile: {source_type_counts['overture']} != {expected_overture}")
    if len(result) != source_type_counts["overture"] + source_type_counts["osm"]:
        raise PackageError("Unique place identity count does not reconcile with source-type counts.")
    return list(result.values())


def reconcile_osm_poi_summary(summary: dict[str, Any], actual_materialized_count: int) -> dict[str, Any]:
    """Reconcile source-point candidates separately from materialized place identities."""
    if type(actual_materialized_count) is not int or actual_materialized_count < 0:
        raise PackageError("Invalid actual materialized OSM POI count.")

    def optional_count(key: str) -> int | None:
        value = summary.get(key)
        if value is not None and (type(value) is not int or value < 0):
            raise PackageError(f"Invalid {key} in business summary.")
        return value

    categorized_count = optional_count("osm_poi_categorized_inside_building_count")
    materialized_count = optional_count("osm_poi_materialized_place_count")
    deduplicated_count = optional_count("osm_poi_deduplicated_source_feature_count")

    if materialized_count is None:
        # Older manifests only recorded categorized candidates before materialized-place counts were added.
        # Do not mislabel that legacy comparison as a data-integrity failure.
        return {
            "reported_osm_poi_categorized_inside_building_count": categorized_count,
            "reported_osm_poi_materialized_place_count": None,
            "reported_osm_poi_deduplicated_source_feature_count": deduplicated_count,
            "materialized_osm_poi_place_identity_count": actual_materialized_count,
            "osm_poi_count_difference": None,
            "osm_poi_candidate_to_materialized_difference": None,
            "osm_poi_summary_status": "legacy_materialized_count_not_reported",
        }

    candidate_difference = None
    if categorized_count is not None:
        candidate_difference = categorized_count - materialized_count
        if candidate_difference < 0:
            raise PackageError("Materialized OSM POI count exceeds categorized candidate count.")
        if deduplicated_count is not None and candidate_difference != deduplicated_count:
            raise PackageError("OSM POI candidate, materialized, and deduplicated counts do not reconcile.")

    difference = actual_materialized_count - materialized_count
    return {
        "reported_osm_poi_categorized_inside_building_count": categorized_count,
        "reported_osm_poi_materialized_place_count": materialized_count,
        "reported_osm_poi_deduplicated_source_feature_count": deduplicated_count,
        "materialized_osm_poi_place_identity_count": actual_materialized_count,
        "osm_poi_count_difference": difference,
        "osm_poi_candidate_to_materialized_difference": candidate_difference,
        "osm_poi_summary_status": "matches" if difference == 0 else "unresolved_materialized_place_discrepancy",
    }


def load_residential_estimates(root: Path, budget: DecompressionBudget | None = None) -> list[dict[str, Any]]:
    budget = budget or DecompressionBudget()
    folder = root / "citywide-residential-estimates"
    index = read_json(folder / "residential-estimate-tile-index.json")
    result = {}
    for tile in index["tiles"]:
        geometry = read_gzip_json(safe_asset(folder, tile["geometry_asset"]["file"]), budget)
        semantic = read_gzip_json(safe_asset(folder, tile["semantic_asset"]["file"]), budget)
        if len(geometry.get("features", [])) > MAX_TILE_FEATURES or len(semantic.get("features", [])) > MAX_TILE_FEATURES:
            raise PackageError("Residential estimate tile exceeds feature-count limit.")
        if geometry.get("feature_count") != len(geometry.get("features", [])) or semantic.get("feature_count") != len(semantic.get("features", [])):
            raise PackageError("Residential estimate tile feature count mismatch.")
        sem_by_id = {x.get("feature_id"): x for x in semantic["features"]}
        if len(sem_by_id) != len(semantic["features"]):
            raise PackageError("Duplicate residential estimate semantic feature ID.")
        if set(sem_by_id) != {x.get("id") for x in geometry["features"]}:
            raise PackageError("Residential estimate geometry and semantic feature sets differ.")
        for item in geometry["features"]:
            fid, metadata = item.get("id"), sem_by_id[item.get("id")]
            if fid in result:
                raise PackageError(f"Duplicate residential estimate: {fid}")
            source_feature_id = metadata.get("source_feature_id")
            if not isinstance(source_feature_id, str) or not fid.endswith(":" + source_feature_id):
                raise PackageError(f"Residential estimate source ID mismatch: {fid}")
            result[fid] = {"id": f"building:{fid}", "kind": "building", "provenance": [source(
                metadata["source_provider"], "residential_estimates", source_feature_id, metadata["source_license"])]}
    if len(result) != index["summary"]["feature_count"]:
        raise PackageError("Residential estimate count does not reconcile with tile index.")
    return list(result.values())


def merge_feature_bindings(previous: dict[str, Any], generated: dict[str, Any]) -> list[dict[str, str]]:
    """Preserve preview bindings while adding current citywide bindings without reassignment."""
    bindings = {b["feature_id"]: b["identity_id"] for b in previous["feature_bindings"]}
    for binding in generated["feature_bindings"]:
        old = bindings.get(binding["feature_id"])
        if old is not None and old != binding["identity_id"]:
            raise IdentityError(f"Feature binding would be reassigned: {binding['feature_id']}")
        bindings[binding["feature_id"]] = binding["identity_id"]
    return [{"feature_id": key, "identity_id": bindings[key]} for key in sorted(bindings)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--allow-incomplete-candidate", action="store_true", help="Permit a non-deployable candidate for audit/reconciliation only.")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    root = args.release_root.resolve()
    release = verify_release(root, args.allow_incomplete_candidate)
    manifest = read_json(root / "map-manifest.json")
    identity_asset = manifest["assets"]["identities"]
    previous_path = safe_asset(root, identity_asset["file"])
    budget = DecompressionBudget()
    if hashlib.sha256(previous_path.read_bytes()).hexdigest() != identity_asset["sha256"]:
        raise PackageError("Previous downtown identity registry checksum mismatch.")
    previous_raw = budget.read(previous_path)
    if len(previous_raw) != identity_asset.get("uncompressed_bytes") or hashlib.sha256(previous_raw).hexdigest() != identity_asset.get("uncompressed_sha256"):
        raise PackageError("Previous downtown identity registry decompression integrity mismatch.")
    try:
        previous = json.loads(previous_raw.decode("utf-8"))
    except Exception as exc:
        raise PackageError(f"Invalid previous identity registry JSON: {exc}") from exc

    groups = {
        "microsoft_buildings": load_buildings(root, budget),
        "roads": load_roads(root, budget),
        "green_space": load_fragment_layer(root, "citywide-green-space-tiles", "green-space-tile-index.json", "vegetation", "upstream:green_space", budget),
        "water": load_fragment_layer(root, "citywide-water-tiles", "water-tile-index.json", "water", "upstream:water", budget),
        "places": load_places(root, budget),
        "residential_estimates": load_residential_estimates(root, budget),
    }
    features = [feature for group in groups.values() for feature in group]
    if len(features) > MAX_TOTAL_SOURCE_FEATURES:
        raise PackageError("Candidate exceeds total source-feature count limit.")
    registry = build_identity_registry(features, release_id=release["release_id"], previous_registry=previous)

    registry["feature_bindings"] = merge_feature_bindings(previous, registry)
    validate_identity_registry(registry)

    prior_roads = [e for e in previous["entries"] if e["entity_type"] == "road"]
    candidate_road_aliases = {alias_key(f["provenance"][0]) for f in groups["roads"]}
    prior_road_aliases = {alias_key(a) for e in prior_roads for a in [e["canonical_source"], *e["source_aliases"]]}
    prior_osm_road_aliases = {alias_key(a) for e in prior_roads for a in [e["canonical_source"], *e["source_aliases"]]
        if a.get("provider", "").casefold() == "openstreetmap" and a.get("dataset", "").casefold() == "upstream:road"}
    matched_road_aliases = prior_road_aliases & candidate_road_aliases
    matched_osm_road_aliases = prior_osm_road_aliases & candidate_road_aliases
    business_index = read_json(root / "citywide-business-semantics/business-tile-index.json")
    business_summary = business_index.get("summary", {})
    actual_osm_poi_count = sum(1 for feature in groups["places"] if feature["provenance"][0]["dataset"] == "upstream:place")
    osm_poi_reconciliation = reconcile_osm_poi_summary(business_summary, actual_osm_poi_count)
    matched_road_identities = {e["identity_id"] for e in prior_roads if any(
        alias_key(a) in candidate_road_aliases for a in [e["canonical_source"], *e["source_aliases"]])}
    prior_binding_counts = Counter(b["feature_id"].split(":", 1)[0] for b in previous["feature_bindings"])
    entity_counts = Counter(e["entity_type"] for e in registry["entries"])
    report = {
        "type": "STLCitywideIdentityBuildReport", "schema_version": "1.0.0",
        "release_id": release["release_id"], "candidate_status": release.get("status"), "deployable": release.get("deployable"),
        "source_feature_counts": {key: len(value) for key, value in groups.items()},
        "source_feature_total": len(features), "identity_entry_counts": dict(sorted(entity_counts.items())),
        "identity_entry_total": len(registry["entries"]), "feature_binding_total": len(registry["feature_bindings"]),
        "previous_registry": {"schema_version": previous["schema_version"], "entry_count": len(previous["entries"]),
            "feature_binding_count": len(previous["feature_bindings"]), "feature_binding_counts_by_prefix": dict(sorted(prior_binding_counts.items()))},
        "road_continuity": {"previous_road_identity_count": len(prior_roads),
            "previous_road_source_alias_count_all_providers": len(prior_road_aliases),
            "previous_osm_road_source_alias_count": len(prior_osm_road_aliases),
            "matched_source_alias_count": len(matched_road_aliases), "matched_osm_road_source_alias_count": len(matched_osm_road_aliases),
            "unmatched_osm_road_source_alias_count": len(prior_osm_road_aliases) - len(matched_osm_road_aliases),
            "matched_previous_road_identity_count": len(matched_road_identities),
            "unmatched_previous_road_identity_count": len(prior_roads) - len(matched_road_identities),
            "candidate_road_count": len(groups["roads"])},
        "policy": {"microsoft_building_to_osm_building_aliases": "not-created; source match provenance and uniqueness evidence are insufficient",
            "ambiguous_and_unassigned_places": "retained as place identities without building bindings",
            "green_space_and_water": "fragment records deduplicated by source_feature_id",
            "bridges": "not separate physical identities; road-linked inventory remains metadata",
            "addresses": "excluded from identity and runtime output"},
        "summary_reconciliation": osm_poi_reconciliation,
        "validation": {"identity_registry_valid": True, "release_assets_verified": len(release["assets"]),
            "decompressed_bytes": budget.total_bytes, "max_single_asset_decompressed_bytes": budget.max_asset_bytes,
            "max_total_decompressed_bytes": budget.max_total_bytes,
            "max_release_assets": MAX_RELEASE_ASSETS,
            "max_single_compressed_asset_bytes": MAX_SINGLE_COMPRESSED_ASSET_BYTES,
            "max_total_compressed_asset_bytes": MAX_TOTAL_COMPRESSED_ASSET_BYTES,
            "max_tile_features": MAX_TILE_FEATURES,
            "max_total_source_features": MAX_TOTAL_SOURCE_FEATURES,
            "previous_bindings_preserved": len(previous["feature_bindings"])},
    }
    write_json_atomic(args.output, registry)
    report_path = args.report or args.output.with_suffix(".report.json")
    write_json_atomic(report_path, report)
    print(json.dumps(report, sort_keys=True))
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (IdentityError, PackageError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
