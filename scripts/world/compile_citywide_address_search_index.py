#!/usr/bin/env python3
"""Compile a privacy-preserving local address index from hashed OSM address keys.

Raw address tags are deliberately absent from the source export. The index retains
only the existing SHA-256 address keys, source feature identity, and WGS84 point.
The browser hashes the user's query locally and performs an exact lookup.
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

from shapely.geometry import shape


SCHEMA_VERSION = "1.0.0"
LICENSE = "ODbL-1.0"
CITY_VIEWBOX = {"west": -90.36, "south": 38.50, "east": -90.13, "north": 38.80}


class AddressSearchIndexError(ValueError):
    """Raised when an OSM address-search source or compiled index is invalid."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _write_json(path: Path, value: dict[str, Any]) -> dict[str, Any]:
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return {
        "file": path.name,
        "bytes": len(raw),
        "sha256": _sha256_bytes(raw),
        "uncompressed_bytes": len(raw),
        "uncompressed_sha256": _sha256_bytes(raw),
        "compression": "none",
    }

def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    try:
        int(value, 16)
    except ValueError:
        return False
    return True


def _representative_lon_lat(feature: dict[str, Any]) -> tuple[float, float] | None:
    geometry_data = feature.get("geometry")
    if not isinstance(geometry_data, dict):
        return None
    geometry = shape(geometry_data)
    if geometry.is_empty or not geometry.is_valid:
        raise AddressSearchIndexError("Address feature has empty or invalid geometry.")
    role = (feature.get("properties") or {}).get("geometry_role")
    if role == "point":
        if geometry.geom_type != "Point":
            raise AddressSearchIndexError("OSM point address has non-point geometry.")
        point = geometry
    elif role == "area":
        if geometry.geom_type not in ("Polygon", "MultiPolygon"):
            raise AddressSearchIndexError("OSM area address has non-polygon geometry.")
        point = geometry.representative_point()
    else:
        return None
    longitude = float(point.x)
    latitude = float(point.y)
    if not math.isfinite(longitude) or not math.isfinite(latitude):
        raise AddressSearchIndexError("Address coordinate is not finite.")
    if not CITY_VIEWBOX["west"] <= longitude <= CITY_VIEWBOX["east"] or not CITY_VIEWBOX["south"] <= latitude <= CITY_VIEWBOX["north"]:
        return None
    return longitude, latitude


def compile_address_search_index(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    manifest_path = input_dir / "manifest.json"
    features_path = input_dir / "features.geojsonl.gz"
    try:
        source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AddressSearchIndexError(f"Unable to read OSM source manifest: {error}") from error
    if source_manifest.get("schema_version") != "1.1.0" or source_manifest.get("license") != LICENSE:
        raise AddressSearchIndexError("OSM source schema/license is unsupported.")
    asset = source_manifest.get("assets", {}).get("features", {})
    if (
        not features_path.is_file()
        or features_path.stat().st_size != asset.get("compressed_bytes")
        or _sha256_file(features_path) != asset.get("compressed_sha256")
    ):
        raise AddressSearchIndexError("OSM feature export failed compressed integrity validation.")

    records: list[dict[str, Any]] = []
    geometry_role_counts: Counter[str] = Counter()
    boundary_counts: Counter[str] = Counter()
    base_candidates: dict[str, set[str]] = defaultdict(set)
    unit_hashes: set[str] = set()
    uncompressed_digest = hashlib.sha256()
    feature_count = 0
    with gzip.open(features_path, "rb") as stream:
        for line_number, raw_line in enumerate(stream, 1):
            uncompressed_digest.update(raw_line)
            feature_count += 1
            try:
                line = raw_line.decode("utf-8")
                feature = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise AddressSearchIndexError(f"Invalid OSM feature JSON at line {line_number}.") from error
            properties = feature.get("properties") or {}
            base_hash = properties.get("address_base_key_sha256")
            if base_hash is None:
                continue
            if not _is_sha256(base_hash):
                raise AddressSearchIndexError(f"Invalid address base hash at line {line_number}.")
            unit_hash = properties.get("address_unit_key_sha256")
            if unit_hash is not None and not _is_sha256(unit_hash):
                raise AddressSearchIndexError(f"Invalid address unit hash at line {line_number}.")
            if properties.get("source_license") != LICENSE:
                raise AddressSearchIndexError(f"Address feature is missing ODbL provenance at line {line_number}.")
            role = properties.get("geometry_role")
            boundary = properties.get("boundary_relation")
            if role not in ("area", "point") or boundary not in ("inside", "crosses"):
                continue
            source_feature_id = properties.get("source_feature_id")
            if not isinstance(source_feature_id, str) or not source_feature_id.startswith("osm:"):
                raise AddressSearchIndexError(f"Address feature has invalid source identity at line {line_number}.")
            coordinate = _representative_lon_lat(feature)
            if coordinate is None:
                continue
            longitude, latitude = coordinate
            record = {
                "base_key_sha256": base_hash,
                "unit_key_sha256": unit_hash,
                "source_feature_id": source_feature_id,
                "geometry_role": role,
                "boundary_relation": boundary,
                "longitude": round(longitude, 8),
                "latitude": round(latitude, 8),
            }
            records.append(record)
            geometry_role_counts[role] += 1
            boundary_counts[boundary] += 1
            base_candidates[base_hash].add(source_feature_id)
            if unit_hash:
                unit_hashes.add(unit_hash)

    if feature_count != asset.get("feature_count") or uncompressed_digest.hexdigest() != asset.get("uncompressed_sha256"):
        raise AddressSearchIndexError("OSM feature export failed uncompressed integrity validation.")
    if not records:
        raise AddressSearchIndexError("No in-city OSM address records were found.")
    records.sort(key=lambda row: (
        row["base_key_sha256"],
        row["unit_key_sha256"] or "",
        0 if row["geometry_role"] == "area" else 1,
        row["source_feature_id"],
    ))
    summary = {
        "record_count": len(records),
        "unique_base_key_count": len(base_candidates),
        "duplicate_base_key_count": sum(1 for values in base_candidates.values() if len(values) > 1),
        "unit_key_count": len(unit_hashes),
        "geometry_role_counts": dict(sorted(geometry_role_counts.items())),
        "boundary_relation_counts": dict(sorted(boundary_counts.items())),
    }
    index = {
        "type": "STLCitywideAddressSearchIndex",
        "schema_version": SCHEMA_VERSION,
        "source": {
            "provider": "OpenStreetMap",
            "source_snapshot_sha256": source_manifest.get("source", {}).get("sha256"),
            "osm_manifest_sha256": _sha256_file(manifest_path),
            "license": LICENSE,
            "attribution": "© OpenStreetMap contributors",
        },
        "coordinate_reference": {
            "coordinates": "OGC:CRS84",
            "axis_order": ["longitude", "latitude"],
            "bounds": CITY_VIEWBOX,
        },
        "summary": summary,
        "records": records,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    index_asset = _write_json(output_dir / "address-search-index.json", index)
    package_manifest = {
        "type": "STLCitywideAddressSearchPackage",
        "schema_version": SCHEMA_VERSION,
        "source": index["source"],
        "coordinate_reference": index["coordinate_reference"],
        "summary": summary,
        "assets": {"index": index_asset},
        "privacy_policy": {
            "raw_addresses_included": False,
            "address_hash_algorithm": "SHA-256",
            "retained_fields": [
                "normalized address key hashes", "OSM source feature ID",
                "geometry role", "boundary relation", "WGS84 coordinates",
            ],
            "excluded_fields": [
                "raw address tags", "names", "phone", "email", "owner",
                "username", "user ID", "changeset ID",
            ],
        },
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(package_manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return package_manifest


def validate_address_search_index(package_dir: Path) -> dict[str, Any]:
    try:
        manifest = json.loads((package_dir / "manifest.json").read_text(encoding="utf-8"))
        asset = manifest.get("assets", {}).get("index", {})
        relative = Path(str(asset.get("file", "")))
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise AddressSearchIndexError("Compiled address index path is unsafe.")
        index_path = package_dir / relative
        raw = index_path.read_bytes()
        index = json.loads(raw)
    except (OSError, json.JSONDecodeError) as error:
        raise AddressSearchIndexError(f"Unable to read compiled address index: {error}") from error
    if manifest.get("type") != "STLCitywideAddressSearchPackage" or manifest.get("schema_version") != SCHEMA_VERSION:
        raise AddressSearchIndexError("Compiled address package type/schema is invalid.")
    if manifest.get("source", {}).get("license") != LICENSE or index.get("source", {}).get("license") != LICENSE:
        raise AddressSearchIndexError("Compiled address index license is invalid.")
    if index.get("source") != manifest.get("source") or index.get("summary") != manifest.get("summary"):
        raise AddressSearchIndexError("Compiled address index and package manifest disagree.")
    if len(raw) != asset.get("bytes") or _sha256_bytes(raw) != asset.get("sha256"):
        raise AddressSearchIndexError("Compiled address index checksum mismatch.")
    if len(raw) != asset.get("uncompressed_bytes") or _sha256_bytes(raw) != asset.get("uncompressed_sha256"):
        raise AddressSearchIndexError("Compiled address index uncompressed checksum mismatch.")
    if index.get("type") != "STLCitywideAddressSearchIndex" or index.get("schema_version") != SCHEMA_VERSION:
        raise AddressSearchIndexError("Compiled address index payload type/schema is invalid.")
    records = index.get("records")
    if not isinstance(records, list) or len(records) != manifest.get("summary", {}).get("record_count"):
        raise AddressSearchIndexError("Compiled address index record count mismatch.")
    for record in records:
        if not _is_sha256(record.get("base_key_sha256")):
            raise AddressSearchIndexError("Compiled address index contains an invalid base key.")
        if record.get("unit_key_sha256") is not None and not _is_sha256(record["unit_key_sha256"]):
            raise AddressSearchIndexError("Compiled address index contains an invalid unit key.")
        if record.get("geometry_role") not in ("area", "point"):
            raise AddressSearchIndexError("Compiled address index contains an invalid geometry role.")
        if not isinstance(record.get("source_feature_id"), str) or not record["source_feature_id"].startswith("osm:"):
            raise AddressSearchIndexError("Compiled address index contains an invalid source feature ID.")
        if not math.isfinite(float(record.get("longitude"))) or not math.isfinite(float(record.get("latitude"))):
            raise AddressSearchIndexError("Compiled address index contains an invalid coordinate.")
        if any(key in record for key in ("address", "street", "house_number", "name", "phone", "owner")):
            raise AddressSearchIndexError("Compiled address index contains raw address or contact data.")
    if manifest.get("privacy_policy", {}).get("raw_addresses_included") is not False:
        raise AddressSearchIndexError("Compiled address package privacy policy is invalid.")
    return {
        "record_count": len(records),
        "unique_base_key_count": manifest.get("summary", {}).get("unique_base_key_count"),
        "unit_key_count": manifest.get("summary", {}).get("unit_key_count"),
        "license": LICENSE,
        "index_sha256": asset.get("sha256"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.validate_only:
        print(json.dumps(validate_address_search_index(args.output_dir), indent=2, sort_keys=True))
    else:
        manifest = compile_address_search_index(args.input_dir, args.output_dir)
        print(json.dumps(manifest["summary"], indent=2, sort_keys=True))
        print(json.dumps(validate_address_search_index(args.output_dir), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
