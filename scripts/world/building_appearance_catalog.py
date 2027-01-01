#!/usr/bin/env python3
"""Build and validate renderer-independent building appearance profiles."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import unicodedata
import uuid
from pathlib import Path
from typing import Any

import rfc8785

from scripts.world.semantic_identity import IdentityError, IDENTITY_NAMESPACE, validate_identity_registry

SCHEMA_VERSION = "1.0.0"
NAMESPACE = uuid.uuid5(IDENTITY_NAMESPACE, "stl-building-appearance-catalog-v1")
CATALOG_ID_RE = re.compile(r"^stl:appearance-catalog:[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
PROFILE_ID_RE = re.compile(r"^stl:appearance-profile:[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,127}$")
HEIGHT_BASES = {
    "accepted_measurement",
    "validated_source_tag",
    "unvalidated_source_tag",
    "imagery_estimate",
    "floor_count_estimate",
    "contextual_massing",
    "unknown",
}
CONFIDENCE = {"high", "medium", "low", "unknown"}
EVIDENCE = {"source_verified", "authored", "inferred", "unknown"}
HEIGHT_EVIDENCE = {"source_verified", "inferred", "authored", "unknown"}
DEFINITION_KINDS = ("archetypes", "roofs", "facades", "material_palettes", "frontages", "landmarks")
ID_PREFIXES = {
    "archetypes": "stl:appearance:archetype:",
    "roofs": "stl:appearance:roof:",
    "facades": "stl:appearance:facade:",
    "material_palettes": "stl:appearance:palette:",
    "frontages": "stl:appearance:frontage:",
    "landmarks": "stl:appearance:landmark:",
}


class BuildingAppearanceError(ValueError):
    """Raised when an appearance catalog violates its versioned contract."""


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BuildingAppearanceError(f"{label} must be a non-empty string")
    result = unicodedata.normalize("NFC", value.strip())
    if len(result) > 512:
        raise BuildingAppearanceError(f"{label} exceeds 512 characters")
    return result


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BuildingAppearanceError(f"{label} must be a finite number")
    try:
        result = float(value)
    except (OverflowError, ValueError):
        raise BuildingAppearanceError(f"{label} must be a finite number") from None
    if not math.isfinite(result):
        raise BuildingAppearanceError(f"{label} must be a finite number")
    return result


def _catalog_id(release_id: str, catalog_key: str) -> str:
    return f"stl:appearance-catalog:{uuid.uuid5(NAMESPACE, release_id + '|' + catalog_key)}"


def _profile_id(catalog_key: str, stable_key: str) -> str:
    return f"stl:appearance-profile:{uuid.uuid5(NAMESPACE, catalog_key + '|' + stable_key)}"


def _variant_seed(world_identity_id: str) -> int:
    digest = hashlib.sha256((world_identity_id + "|building-appearance|" + SCHEMA_VERSION).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") & (2**63 - 1)


def _hash(catalog: dict[str, Any]) -> str:
    return hashlib.sha256(rfc8785.dumps({k: v for k, v in catalog.items() if k != "build_id"})).hexdigest()


def _normalize_provenance(value: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise BuildingAppearanceError(f"{label} must be an array")
    if len(value) > 32:
        raise BuildingAppearanceError(f"{label} exceeds the 32-record provenance limit")
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for i, item in enumerate(value):
        item_label = f"{label}[{i}]"
        if not isinstance(item, dict):
            raise BuildingAppearanceError(f"{item_label} must be an object")
        copied = dict(item)
        for field in ("provider", "dataset", "source_id", "method"):
            copied[field] = _text(copied.get(field), f"{item_label}.{field}")
        token = (copied["provider"].casefold(), copied["dataset"].casefold(), copied["source_id"], copied["method"])
        if token in seen:
            raise BuildingAppearanceError(f"{label} contains duplicate provenance")
        seen.add(token)
        result.append(copied)
    return sorted(result, key=lambda x: (x["provider"].casefold(), x["dataset"].casefold(), x["source_id"], x["method"]))


def _validate_definitions(definitions: Any) -> dict[str, list[str]]:
    if not isinstance(definitions, dict) or set(definitions) != set(DEFINITION_KINDS):
        raise BuildingAppearanceError("definitions must contain exactly the six controlled catalog groups")
    result: dict[str, list[str]] = {}
    for kind in DEFINITION_KINDS:
        values = definitions[kind]
        if not isinstance(values, list) or not values:
            raise BuildingAppearanceError(f"definitions.{kind} must be a non-empty array")
        prefix = ID_PREFIXES[kind]
        normalized = [_text(value, f"definitions.{kind}") for value in values]
        if any(not value.startswith(prefix) or not KEY_RE.fullmatch(value[len(prefix):]) for value in normalized):
            raise BuildingAppearanceError(f"definitions.{kind} contains an invalid typed content ID")
        if len(normalized) != len(set(normalized)):
            raise BuildingAppearanceError(f"definitions.{kind} contains duplicate IDs")
        result[kind] = sorted(normalized)
    return result


def _validate_profile(profile: Any, index: int, registry_entries: dict[str, dict[str, Any]], definitions: dict[str, list[str]]) -> None:
    label = f"profiles[{index}]"
    if not isinstance(profile, dict):
        raise BuildingAppearanceError(f"{label} must be an object")
    allowed = {
        "profile_id", "schema_version", "world_identity_id", "appearance_evidence_status", "appearance_provenance",
        "height_evidence_status", "height_provenance",
        "archetype_id", "height_basis", "height_confidence", "height_m", "height_uncertainty_m", "floor_count_estimate",
        "roof_profile_id", "facade_profile_id", "material_palette_id", "frontage_profile_id",
        "landmark_override_id", "variant_seed",
    }
    if set(profile) - allowed or not allowed - {"height_m", "height_uncertainty_m", "floor_count_estimate", "roof_profile_id", "facade_profile_id", "material_palette_id", "frontage_profile_id", "landmark_override_id"} <= set(profile):
        raise BuildingAppearanceError(f"{label} contains missing or unsupported fields")
    profile_id = _text(profile.get("profile_id"), f"{label}.profile_id")
    if not PROFILE_ID_RE.fullmatch(profile_id):
        raise BuildingAppearanceError(f"{label}.profile_id is invalid")
    if profile.get("schema_version") != SCHEMA_VERSION:
        raise BuildingAppearanceError(f"{label}.schema_version is unsupported")
    world_id = _text(profile.get("world_identity_id"), f"{label}.world_identity_id")
    identity = registry_entries.get(world_id)
    if identity is None:
        raise BuildingAppearanceError(f"{label} references an unknown world identity")
    if identity.get("entity_type") != "building":
        raise BuildingAppearanceError(f"{label} must reference a building identity")
    appearance_evidence = profile.get("appearance_evidence_status")
    if appearance_evidence not in EVIDENCE:
        raise BuildingAppearanceError(f"{label}.appearance_evidence_status is invalid")
    appearance_provenance = _normalize_provenance(profile.get("appearance_provenance"), f"{label}.appearance_provenance")
    if profile.get("appearance_provenance") != appearance_provenance:
        raise BuildingAppearanceError(f"{label}.appearance_provenance must be canonically sorted")
    if appearance_evidence == "source_verified" and not appearance_provenance:
        raise BuildingAppearanceError(f"{label} source_verified appearance requires appearance_provenance")
    height_evidence = profile.get("height_evidence_status")
    if height_evidence not in HEIGHT_EVIDENCE:
        raise BuildingAppearanceError(f"{label}.height_evidence_status is invalid")
    height_provenance = _normalize_provenance(profile.get("height_provenance"), f"{label}.height_provenance")
    if profile.get("height_provenance") != height_provenance:
        raise BuildingAppearanceError(f"{label}.height_provenance must be canonically sorted")
    archetype = _text(profile.get("archetype_id"), f"{label}.archetype_id")
    if archetype not in definitions["archetypes"]:
        raise BuildingAppearanceError(f"{label}.archetype_id does not resolve in the catalog")
    optional_definitions = {
        "roof_profile_id": "roofs",
        "facade_profile_id": "facades",
        "material_palette_id": "material_palettes",
        "frontage_profile_id": "frontages",
        "landmark_override_id": "landmarks",
    }
    for field, group in optional_definitions.items():
        value = profile.get(field)
        if value is not None and value not in definitions[group]:
            raise BuildingAppearanceError(f"{label}.{field} does not resolve in the catalog")

    basis = profile.get("height_basis")
    confidence = profile.get("height_confidence")
    if basis not in HEIGHT_BASES or confidence not in CONFIDENCE:
        raise BuildingAppearanceError(f"{label} height basis/confidence is invalid")
    height = profile.get("height_m")
    uncertainty = profile.get("height_uncertainty_m")
    if basis == "unknown":
        if height is not None or confidence != "unknown" or height_evidence != "unknown" or height_provenance:
            raise BuildingAppearanceError(f"{label} unknown height must have no height_m, unknown confidence/evidence, and no height provenance")
    else:
        if height is None:
            raise BuildingAppearanceError(f"{label} height basis requires height_m")
        height = _number(height, f"{label}.height_m")
        if not 0 < height <= 500:
            raise BuildingAppearanceError(f"{label}.height_m must be within (0, 500] metres")
    if basis in {"accepted_measurement", "validated_source_tag", "unvalidated_source_tag"} and (height_evidence != "source_verified" or not height_provenance):
        raise BuildingAppearanceError(f"{label} source-tagged/measured height requires source_verified height evidence and height_provenance")
    if basis in {"imagery_estimate", "floor_count_estimate"} and (height_evidence != "inferred" or not height_provenance):
        raise BuildingAppearanceError(f"{label} estimated height requires inferred height evidence and height_provenance")
    if basis == "accepted_measurement" and confidence not in {"high", "medium"}:
        raise BuildingAppearanceError(f"{label} accepted_measurement requires high/medium confidence")
    if basis == "validated_source_tag" and confidence not in {"high", "medium"}:
        raise BuildingAppearanceError(f"{label} validated_source_tag requires high/medium confidence")
    if basis == "unvalidated_source_tag" and confidence not in {"low", "unknown"}:
        raise BuildingAppearanceError(f"{label} unvalidated_source_tag requires low/unknown confidence")
    if basis in {"imagery_estimate", "floor_count_estimate"} and confidence not in {"low", "medium"}:
        raise BuildingAppearanceError(f"{label} estimated height requires low/medium confidence")
    if basis == "contextual_massing" and (height_evidence not in {"authored", "inferred"} or confidence != "low" or height_provenance):
        raise BuildingAppearanceError(f"{label} contextual_massing must be authored/inferred, low-confidence, and have no source height provenance")
    floor_count = profile.get("floor_count_estimate")
    if basis == "floor_count_estimate":
        if type(floor_count) is not int or not 1 <= floor_count <= 200:
            raise BuildingAppearanceError(f"{label}.floor_count_estimate must be an integer in [1, 200]")
    elif floor_count is not None:
        raise BuildingAppearanceError(f"{label}.floor_count_estimate is only valid for floor_count_estimate height basis")
    if uncertainty is not None:
        if not isinstance(uncertainty, list) or len(uncertainty) != 2 or height is None:
            raise BuildingAppearanceError(f"{label}.height_uncertainty_m must be [min, max] when height_m exists")
        low, high = (_number(uncertainty[0], f"{label}.height_uncertainty_m[0]"), _number(uncertainty[1], f"{label}.height_uncertainty_m[1]"))
        if low < 0 or low > height or high < height or high > 500:
            raise BuildingAppearanceError(f"{label}.height_uncertainty_m must contain height_m within [0, 500]")

    seed = profile.get("variant_seed")
    if type(seed) is not int or not 0 <= seed <= 2**63 - 1:
        raise BuildingAppearanceError(f"{label}.variant_seed must be a non-negative signed 64-bit integer")


def validate_building_appearance_catalog(catalog: Any, registry: dict[str, Any], *, expected_release_id: str | None = None) -> dict[str, int]:
    validate_identity_registry(registry)
    if not isinstance(catalog, dict) or catalog.get("type") != "STLBuildingAppearanceCatalog":
        raise BuildingAppearanceError("root.type must be STLBuildingAppearanceCatalog")
    required = {"type", "schema_version", "catalog_id", "catalog_key", "release_id", "registry_id", "height_reference", "units", "definitions", "profiles", "build_id"}
    if set(catalog) != required:
        raise BuildingAppearanceError("catalog contains missing or unsupported root fields")
    if catalog.get("schema_version") != SCHEMA_VERSION:
        raise BuildingAppearanceError("unsupported appearance catalog schema_version")
    release = _text(catalog.get("release_id"), "release_id")
    if expected_release_id is not None and release != expected_release_id:
        raise BuildingAppearanceError("catalog release_id does not match expected world release")
    if catalog.get("registry_id") != registry.get("registry_id"):
        raise BuildingAppearanceError("catalog registry_id does not match identity registry")
    if catalog.get("height_reference") != "above_local_ground" or catalog.get("units") != {"height": "metre"}:
        raise BuildingAppearanceError("catalog height reference or units are unsupported")
    key = _text(catalog.get("catalog_key"), "catalog_key")
    if not KEY_RE.fullmatch(key):
        raise BuildingAppearanceError("catalog_key must be a stable lowercase content-domain key")
    catalog_id = _text(catalog.get("catalog_id"), "catalog_id")
    if not CATALOG_ID_RE.fullmatch(catalog_id) or catalog_id != _catalog_id(release, key):
        raise BuildingAppearanceError("catalog_id is invalid or not deterministic")
    definitions = _validate_definitions(catalog.get("definitions"))
    profiles = catalog.get("profiles")
    if not isinstance(profiles, list) or len(profiles) > 500_000:
        raise BuildingAppearanceError("profiles must be an array of at most 500,000 records")
    registry_entries = {entry["identity_id"]: entry for entry in registry["entries"]}
    seen_ids: set[str] = set()
    seen_world_ids: set[str] = set()
    for index, profile in enumerate(profiles):
        _validate_profile(profile, index, registry_entries, definitions)
        profile_id = profile["profile_id"]
        if profile_id in seen_ids:
            raise BuildingAppearanceError(f"duplicate profile_id: {profile_id}")
        seen_ids.add(profile_id)
        world_id = profile["world_identity_id"]
        if world_id in seen_world_ids:
            raise BuildingAppearanceError(f"multiple active appearance profiles for building {world_id}")
        seen_world_ids.add(world_id)
    if [profile["profile_id"] for profile in profiles] != sorted(seen_ids):
        raise BuildingAppearanceError("profiles must be sorted by profile_id for canonical content identity")
    build_id = catalog.get("build_id")
    if not isinstance(build_id, str) or not re.fullmatch(r"[0-9a-f]{64}", build_id) or build_id != _hash(catalog):
        raise BuildingAppearanceError("appearance catalog build_id does not match canonical content")
    return {
        "profile_count": len(profiles),
        "building_count": len(seen_world_ids),
        "source_verified_count": sum(p["height_evidence_status"] == "source_verified" or p["appearance_evidence_status"] == "source_verified" for p in profiles),
        "appearance_source_verified_count": sum(p["appearance_evidence_status"] == "source_verified" for p in profiles),
        "height_source_verified_count": sum(p["height_evidence_status"] == "source_verified" for p in profiles),
        "contextual_massing_count": sum(p["height_basis"] == "contextual_massing" for p in profiles),
        "unknown_height_count": sum(p["height_basis"] == "unknown" for p in profiles),
    }


def build_building_appearance_catalog(
    registry: dict[str, Any], *, release_id: str, catalog_key: str,
    definitions: dict[str, list[str]], profiles: list[dict[str, Any]],
) -> dict[str, Any]:
    validate_identity_registry(registry)
    release = _text(release_id, "release_id")
    key = _text(catalog_key, "catalog_key")
    if not KEY_RE.fullmatch(key):
        raise BuildingAppearanceError("catalog_key must be a stable lowercase content-domain key")
    normalized_definitions = _validate_definitions(definitions)
    if not isinstance(profiles, list) or len(profiles) > 500_000:
        raise BuildingAppearanceError("profiles must be an array of at most 500,000 records")
    built: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for index, source in enumerate(profiles):
        label = f"profiles[{index}]"
        if not isinstance(source, dict):
            raise BuildingAppearanceError(f"{label} must be an object")
        source_fields = {
            "stable_key", "world_identity_id", "appearance_evidence_status", "appearance_provenance",
            "height_evidence_status", "height_provenance", "archetype_id",
            "height_basis", "height_confidence", "height_m", "height_uncertainty_m", "floor_count_estimate",
            "roof_profile_id", "facade_profile_id", "material_palette_id", "frontage_profile_id",
            "landmark_override_id", "variant_seed",
        }
        if set(source) - source_fields:
            raise BuildingAppearanceError(f"{label} contains unsupported fields")
        stable_key = _text(source.get("stable_key"), f"{label}.stable_key")
        if stable_key in seen_keys:
            raise BuildingAppearanceError(f"duplicate stable profile key: {stable_key}")
        seen_keys.add(stable_key)
        height_basis = source.get("height_basis", "unknown")
        default_height_evidence = "unknown" if height_basis == "unknown" else ("authored" if height_basis == "contextual_massing" else "unknown")
        profile = {
            "profile_id": _profile_id(key, stable_key),
            "schema_version": SCHEMA_VERSION,
            "world_identity_id": source.get("world_identity_id"),
            "appearance_evidence_status": source.get("appearance_evidence_status", "authored"),
            "appearance_provenance": _normalize_provenance(source.get("appearance_provenance", []), f"{label}.appearance_provenance"),
            "height_evidence_status": source.get("height_evidence_status", default_height_evidence),
            "height_provenance": _normalize_provenance(source.get("height_provenance", []), f"{label}.height_provenance"),
            "archetype_id": source.get("archetype_id"),
            "height_basis": height_basis,
            "height_confidence": source.get("height_confidence", "unknown"),
            "variant_seed": source.get("variant_seed"),
        }
        for field in ("height_m", "height_uncertainty_m", "floor_count_estimate", "roof_profile_id", "facade_profile_id", "material_palette_id", "frontage_profile_id", "landmark_override_id"):
            if field in source:
                profile[field] = source[field]
        if profile["variant_seed"] is None:
            profile["variant_seed"] = _variant_seed(_text(profile["world_identity_id"], f"{label}.world_identity_id"))
        built.append(profile)
    built.sort(key=lambda item: item["profile_id"])
    registry_entries = {entry["identity_id"]: entry for entry in registry["entries"]}
    seen_world_ids: set[str] = set()
    for index, profile in enumerate(built):
        _validate_profile(profile, index, registry_entries, normalized_definitions)
        if profile["world_identity_id"] in seen_world_ids:
            raise BuildingAppearanceError(f"multiple active appearance profiles for building {profile['world_identity_id']}")
        seen_world_ids.add(profile["world_identity_id"])
    catalog: dict[str, Any] = {
        "type": "STLBuildingAppearanceCatalog",
        "schema_version": SCHEMA_VERSION,
        "catalog_id": _catalog_id(release, key),
        "catalog_key": key,
        "release_id": release,
        "registry_id": registry["registry_id"],
        "height_reference": "above_local_ground",
        "units": {"height": "metre"},
        "definitions": normalized_definitions,
        "profiles": built,
    }
    catalog["build_id"] = _hash(catalog)
    validate_building_appearance_catalog(catalog, registry, expected_release_id=release)
    return catalog


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--release-id", required=True)
    args = parser.parse_args()
    try:
        registry = json.loads(args.registry.read_text(encoding="utf-8"))
        catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
        report = validate_building_appearance_catalog(catalog, registry, expected_release_id=args.release_id)
    except (OSError, json.JSONDecodeError, IdentityError, BuildingAppearanceError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
