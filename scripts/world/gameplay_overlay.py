#!/usr/bin/env python3
"""Build and validate versioned, engine-neutral authored gameplay world overlays.

The overlay contains authored definitions and placements only. Mutable runtime
state and save data belong to their gameplay capability modules.
"""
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

from scripts.world.semantic_identity import IDENTITY_NAMESPACE, IdentityError, validate_identity_registry

SCHEMA_VERSION = "1.0.0"
OVERLAY_NAMESPACE = uuid.uuid5(IDENTITY_NAMESPACE, "stl-gameplay-overlay-v1")
RECORD_TYPES = {
    "building_profile": {"building"},
    "entrance": {"building"},
    "interior_template": {"building"},
    "resource_node": {"building", "place", "vegetation"},
    "searchable_container": {"building", "place"},
    "encounter_anchor": {"building", "place", "vegetation"},
    "authored_location": {"building", "place", "road", "vegetation"},
}
EVIDENCE_STATUSES = {"source_verified", "authored", "inferred", "unknown"}
RECORD_STATUSES = {"active", "deprecated"}
PARENT_TYPES = {
    "building_profile": set(),
    "entrance": {"building_profile"},
    "interior_template": {"building_profile"},
    "resource_node": {"building_profile", "interior_template"},
    "searchable_container": {"building_profile", "interior_template"},
    "encounter_anchor": {"building_profile", "interior_template"},
    "authored_location": {"building_profile", "interior_template"},
}
ID_RE = re.compile(r"^stl:gameplay:([a-z_]+):([0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})$")
OVERLAY_ID_RE = re.compile(r"^stl:overlay:([0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class GameplayOverlayError(ValueError):
    """Raised when a gameplay overlay violates its versioned contract."""


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GameplayOverlayError(f"{label} must be a non-empty string")
    normalized = unicodedata.normalize("NFC", value.strip())
    if len(normalized) > 512:
        raise GameplayOverlayError(f"{label} exceeds 512 characters")
    return normalized


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GameplayOverlayError(f"{label} must be a finite number")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        raise GameplayOverlayError(f"{label} must be a finite number") from None
    if not math.isfinite(number):
        raise GameplayOverlayError(f"{label} must be a finite number")
    return number


def _anchor(value: Any, label: str) -> list[float]:
    if not isinstance(value, list) or len(value) != 3:
        raise GameplayOverlayError(f"{label} must be [east, north, up] in metres")
    return [_finite_number(v, f"{label}[{i}]") for i, v in enumerate(value)]


def _normalize_provenance(value: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise GameplayOverlayError(f"{label} must be an array")
    normalized: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for index, item in enumerate(value):
        item_label = f"{label}[{index}]"
        if not isinstance(item, dict):
            raise GameplayOverlayError(f"{item_label} must be an object")
        copied = dict(item)
        provider = _text(copied.get("provider"), f"{item_label}.provider")
        dataset = _text(copied.get("dataset"), f"{item_label}.dataset")
        source_id = _text(copied.get("source_id"), f"{item_label}.source_id")
        method = _text(copied.get("method"), f"{item_label}.method")
        copied.update({"provider": provider, "dataset": dataset, "source_id": source_id, "method": method})
        token = (provider.casefold(), dataset.casefold(), source_id, method)
        if token in seen:
            raise GameplayOverlayError(f"{label} contains duplicate provenance records")
        seen.add(token)
        normalized.append(copied)
    return sorted(normalized, key=lambda item: (
        item["provider"].casefold(), item["dataset"].casefold(), item["source_id"], item["method"]
    ))


def _record_id(record_type: str, stable_key: str, overlay_key: str = "world") -> str:
    return f"stl:gameplay:{record_type}:{uuid.uuid5(OVERLAY_NAMESPACE, overlay_key + '|' + record_type + '|' + stable_key)}"


def _overlay_id(release_id: str, overlay_key: str) -> str:
    return f"stl:overlay:{uuid.uuid5(OVERLAY_NAMESPACE, release_id + '|' + overlay_key)}"


def _canonical_hash(document: dict[str, Any]) -> str:
    unsigned = {key: value for key, value in document.items() if key != "build_id"}
    return hashlib.sha256(rfc8785.dumps(unsigned)).hexdigest()


def _validate_payload(record_type: str, payload: Any, label: str) -> None:
    if not isinstance(payload, dict):
        raise GameplayOverlayError(f"{label}.payload must be an object")
    if record_type == "building_profile":
        if set(payload) - {"archetype_id", "enterability", "height_override_m", "roof_profile_id", "facade_profile_id"}:
            raise GameplayOverlayError(f"{label}.payload contains unsupported building-profile fields")
        _text(payload.get("archetype_id"), f"{label}.payload.archetype_id")
        if payload.get("enterability") not in {"unknown", "enterable", "not_enterable"}:
            raise GameplayOverlayError(f"{label}.payload.enterability is invalid")
        if "height_override_m" in payload and _finite_number(payload["height_override_m"], f"{label}.payload.height_override_m") < 0:
            raise GameplayOverlayError(f"{label}.payload.height_override_m cannot be negative")
        for key in ("roof_profile_id", "facade_profile_id"):
            if key in payload:
                _text(payload[key], f"{label}.payload.{key}")
    elif record_type == "entrance":
        if set(payload) - {"anchor_enu_m", "yaw_degrees", "accessibility", "door_definition_id"}:
            raise GameplayOverlayError(f"{label}.payload contains unsupported entrance fields")
        _anchor(payload.get("anchor_enu_m"), f"{label}.payload.anchor_enu_m")
        yaw = _finite_number(payload.get("yaw_degrees"), f"{label}.payload.yaw_degrees")
        if not -360.0 <= yaw <= 360.0:
            raise GameplayOverlayError(f"{label}.payload.yaw_degrees is outside [-360, 360]")
        if payload.get("accessibility") not in {"unknown", "accessible", "restricted", "inaccessible"}:
            raise GameplayOverlayError(f"{label}.payload.accessibility is invalid")
        if "door_definition_id" in payload:
            _text(payload["door_definition_id"], f"{label}.payload.door_definition_id")
    elif record_type == "interior_template":
        for key in ("template_id", "generator_id", "generator_version"):
            _text(payload.get(key), f"{label}.payload.{key}")
        seed = payload.get("seed")
        if type(seed) is not int or not 0 <= seed <= 2**63 - 1:
            raise GameplayOverlayError(f"{label}.payload.seed must be a non-negative signed 64-bit integer")
        if set(payload) - {"template_id", "generator_id", "generator_version", "seed"}:
            raise GameplayOverlayError(f"{label}.payload contains unsupported interior-template fields")
    elif record_type in {"resource_node", "searchable_container"}:
        _text(payload.get("definition_id"), f"{label}.payload.definition_id")
        _anchor(payload.get("anchor_enu_m"), f"{label}.payload.anchor_enu_m")
        if payload.get("respawn_policy") not in {"none", "timed", "world_reset", "module_managed"}:
            raise GameplayOverlayError(f"{label}.payload.respawn_policy is invalid")
        if set(payload) - {"definition_id", "anchor_enu_m", "respawn_policy"}:
            raise GameplayOverlayError(f"{label}.payload contains unsupported {record_type} fields")
    elif record_type == "encounter_anchor":
        _text(payload.get("encounter_profile_id"), f"{label}.payload.encounter_profile_id")
        _anchor(payload.get("anchor_enu_m"), f"{label}.payload.anchor_enu_m")
        if set(payload) - {"encounter_profile_id", "anchor_enu_m"}:
            raise GameplayOverlayError(f"{label}.payload contains unsupported encounter-anchor fields")
    elif record_type == "authored_location":
        _text(payload.get("location_definition_id"), f"{label}.payload.location_definition_id")
        _anchor(payload.get("anchor_enu_m"), f"{label}.payload.anchor_enu_m")
        if set(payload) - {"location_definition_id", "anchor_enu_m"}:
            raise GameplayOverlayError(f"{label}.payload contains unsupported authored-location fields")


def validate_gameplay_overlay(overlay: Any, registry: dict[str, Any], *, expected_release_id: str | None = None) -> dict[str, int]:
    """Validate overlay IDs, release binding, references, payloads and content hash."""
    validate_identity_registry(registry)
    if not isinstance(overlay, dict) or overlay.get("type") != "STLGameplayWorldOverlay":
        raise GameplayOverlayError("root.type must be STLGameplayWorldOverlay")
    if set(overlay) != {"type", "schema_version", "overlay_id", "overlay_key", "release_id", "registry_id", "coordinate_frame_id", "units", "records", "build_id"}:
        raise GameplayOverlayError("overlay contains missing or unsupported root fields")
    if overlay.get("schema_version") != SCHEMA_VERSION:
        raise GameplayOverlayError("unsupported gameplay overlay schema_version")
    release_id = _text(overlay.get("release_id"), "release_id")
    if expected_release_id is not None and release_id != expected_release_id:
        raise GameplayOverlayError("overlay release_id does not match the expected world release")
    if overlay.get("registry_id") != registry.get("registry_id"):
        raise GameplayOverlayError("overlay registry_id does not match the supplied identity registry")
    overlay_key = _text(overlay.get("overlay_key"), "overlay_key")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._/-]{0,127}", overlay_key):
        raise GameplayOverlayError("overlay_key must be a stable lowercase module/content key")
    overlay_id = _text(overlay.get("overlay_id"), "overlay_id")
    if not OVERLAY_ID_RE.fullmatch(overlay_id):
        raise GameplayOverlayError("overlay_id is invalid")
    if overlay_id != _overlay_id(release_id, overlay_key):
        raise GameplayOverlayError("overlay_id is not deterministic for its release and overlay_key")
    if overlay.get("coordinate_frame_id") != "stl:epsg6344:haer-site-game-datum:v1":
        raise GameplayOverlayError("overlay coordinate_frame_id is unsupported")
    if overlay.get("units") != {"horizontal": "metre", "vertical": "metre", "angles": "degree"}:
        raise GameplayOverlayError("overlay units are invalid")
    registry_entries = {entry["identity_id"]: entry for entry in registry["entries"]}
    records = overlay.get("records")
    if not isinstance(records, list):
        raise GameplayOverlayError("records must be an array")
    record_ids: set[str] = set()
    pending_parents: list[tuple[str, str]] = []
    for index, record in enumerate(records):
        label = f"records[{index}]"
        if not isinstance(record, dict):
            raise GameplayOverlayError(f"{label} must be an object")
        allowed_record_fields = {"record_id", "record_type", "schema_version", "status", "evidence_status", "world_identity_id", "parent_record_id", "provenance", "payload"}
        if set(record) - allowed_record_fields or not allowed_record_fields - {"parent_record_id"} <= set(record):
            raise GameplayOverlayError(f"{label} contains missing or unsupported fields")
        record_type = record.get("record_type")
        if record_type not in RECORD_TYPES:
            raise GameplayOverlayError(f"{label}.record_type is unsupported")
        record_id = _text(record.get("record_id"), f"{label}.record_id")
        match = ID_RE.fullmatch(record_id)
        if not match or match.group(1) != record_type:
            raise GameplayOverlayError(f"{label}.record_id does not match record_type")
        if record_id in record_ids:
            raise GameplayOverlayError(f"duplicate record_id: {record_id}")
        record_ids.add(record_id)
        if record.get("schema_version") != SCHEMA_VERSION:
            raise GameplayOverlayError(f"{label}.schema_version is unsupported")
        if record.get("status") not in RECORD_STATUSES:
            raise GameplayOverlayError(f"{label}.status is invalid")
        evidence = record.get("evidence_status")
        if evidence not in EVIDENCE_STATUSES:
            raise GameplayOverlayError(f"{label}.evidence_status is invalid")
        provenance = _normalize_provenance(record.get("provenance"), f"{label}.provenance")
        if record.get("provenance") != provenance:
            raise GameplayOverlayError(f"{label}.provenance must be canonically sorted")
        if evidence == "source_verified" and not provenance:
            raise GameplayOverlayError(f"{label} source_verified record requires provenance")
        world_id = _text(record.get("world_identity_id"), f"{label}.world_identity_id")
        entry = registry_entries.get(world_id)
        if entry is None:
            raise GameplayOverlayError(f"{label} references an unknown world identity")
        if entry.get("entity_type") not in RECORD_TYPES[record_type]:
            raise GameplayOverlayError(f"{label} references an incompatible world identity type")
        parent_id = record.get("parent_record_id")
        if parent_id is not None:
            parent_id = _text(parent_id, f"{label}.parent_record_id")
            pending_parents.append((record_id, parent_id))
        _validate_payload(record_type, record.get("payload"), label)
    records_by_id = {record["record_id"]: record for record in records}
    parent_map: dict[str, str] = {}
    for record_id, parent_id in pending_parents:
        if parent_id not in record_ids:
            raise GameplayOverlayError(f"record {record_id} references unknown parent_record_id {parent_id}")
        child = records_by_id[record_id]
        parent = records_by_id[parent_id]
        if parent_id == record_id:
            raise GameplayOverlayError(f"record {record_id} cannot parent itself")
        if parent["record_type"] not in PARENT_TYPES[child["record_type"]]:
            raise GameplayOverlayError(f"record {record_id} has an incompatible parent record type")
        if parent["world_identity_id"] != child["world_identity_id"]:
            raise GameplayOverlayError(f"record {record_id} and its parent must reference the same world identity")
        parent_map[record_id] = parent_id
    for start_id in parent_map:
        visited: set[str] = set()
        current = start_id
        while current in parent_map:
            if current in visited:
                raise GameplayOverlayError("parent_record_id relationships contain a cycle")
            visited.add(current)
            current = parent_map[current]
    if [record["record_id"] for record in records] != sorted(record_ids):
        raise GameplayOverlayError("records must be sorted by record_id for canonical content identity")
    if len(record_ids) != len(records):
        raise GameplayOverlayError("record identity reconciliation failed")
    build_id = overlay.get("build_id")
    if not isinstance(build_id, str) or not SHA256_RE.fullmatch(build_id) or build_id != _canonical_hash(overlay):
        raise GameplayOverlayError("gameplay overlay build_id does not match canonical content")
    return {"record_count": len(records), "source_verified_count": sum(r["evidence_status"] == "source_verified" for r in records), "authored_count": sum(r["evidence_status"] == "authored" for r in records), "inferred_count": sum(r["evidence_status"] == "inferred" for r in records), "unknown_count": sum(r["evidence_status"] == "unknown" for r in records)}


def build_gameplay_overlay(registry: dict[str, Any], *, release_id: str, records: list[dict[str, Any]], overlay_key: str = "world") -> dict[str, Any]:
    """Build a deterministic overlay from records with stable authoring keys."""
    validate_identity_registry(registry)
    release = _text(release_id, "release_id")
    key_namespace = _text(overlay_key, "overlay_key")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._/-]{0,127}", key_namespace):
        raise GameplayOverlayError("overlay_key must be a stable lowercase module/content key")
    if not isinstance(records, list):
        raise GameplayOverlayError("records must be an array")
    built_records = []
    seen_keys: set[tuple[str, str]] = set()
    for index, source in enumerate(records):
        label = f"records[{index}]"
        if not isinstance(source, dict):
            raise GameplayOverlayError(f"{label} must be an object")
        record_type = source.get("record_type")
        if record_type not in RECORD_TYPES:
            raise GameplayOverlayError(f"{label}.record_type is unsupported")
        stable_key = _text(source.get("stable_key"), f"{label}.stable_key")
        key = (record_type, stable_key)
        if key in seen_keys:
            raise GameplayOverlayError(f"duplicate stable authoring key: {record_type}/{stable_key}")
        seen_keys.add(key)
        record = {
            "record_id": _record_id(record_type, stable_key, key_namespace),
            "record_type": record_type,
            "schema_version": SCHEMA_VERSION,
            "status": source.get("status", "active"),
            "evidence_status": source.get("evidence_status", "authored"),
            "world_identity_id": source.get("world_identity_id"),
            "parent_record_id": source.get("parent_record_id"),
            "provenance": _normalize_provenance(source.get("provenance", []), f"{label}.provenance"),
            "payload": source.get("payload"),
        }
        if record["parent_record_id"] is None:
            del record["parent_record_id"]
        _validate_payload(record_type, record["payload"], label)
        built_records.append(record)
    built_records.sort(key=lambda item: item["record_id"])
    overlay: dict[str, Any] = {
        "type": "STLGameplayWorldOverlay",
        "schema_version": SCHEMA_VERSION,
        "overlay_id": _overlay_id(release, key_namespace),
        "overlay_key": key_namespace,
        "release_id": release,
        "registry_id": registry["registry_id"],
        "coordinate_frame_id": "stl:epsg6344:haer-site-game-datum:v1",
        "units": {"horizontal": "metre", "vertical": "metre", "angles": "degree"},
        "records": built_records,
    }
    overlay["build_id"] = _canonical_hash(overlay)
    validate_gameplay_overlay(overlay, registry, expected_release_id=release)
    return overlay


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path)
    parser.add_argument("overlay", type=Path)
    parser.add_argument("--release-id", required=True)
    args = parser.parse_args()
    try:
        registry = json.loads(args.registry.read_text(encoding="utf-8"))
        overlay = json.loads(args.overlay.read_text(encoding="utf-8"))
        report = validate_gameplay_overlay(overlay, registry, expected_release_id=args.release_id)
    except (OSError, json.JSONDecodeError, IdentityError, GameplayOverlayError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
