#!/usr/bin/env python3
"""Export a licensed, citywide Overture Places snapshot for building-use research.

Only public business/place identity and taxonomy fields are retained. Contact
details are deliberately excluded. Each record is retained only when every
listed source provider has a documented permissive license in the pinned
Overture attribution guide; unknown providers are counted and quarantined.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import shutil
from collections import Counter
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from shapely.geometry import shape
from shapely import wkb

from scripts.research.inspect_citywide_overture import build_city_aoi, fetch_json

COLLECTION_URL = "https://stac.overturemaps.org/{release}/places/place/collection.json"
PROVIDER = "Overture Maps Foundation"
ATTRIBUTION_URL = "https://docs.overturemaps.org/attribution/"
GUIDE_URL = "https://docs.overturemaps.org/guides/places/"
LICENSES = {
    "meta": "CDLA-Permissive-2.0",
    "microsoft": "CDLA-Permissive-2.0",
    "pinmeto": "CDLA-Permissive-2.0",
    "krick": "CDLA-Permissive-2.0",
    "renderseo": "CDLA-Permissive-2.0",
    "dac": "CDLA-Permissive-2.0",
    "brightquery": "CDLA-Permissive-2.0",
    "birdeye": "CDLA-Permissive-2.0",
    "uberall": "CDLA-Permissive-2.0",
    "open travel alliance": "CDLA-Permissive-2.0",
    "opentravel alliance": "CDLA-Permissive-2.0",
    "opentravel": "CDLA-Permissive-2.0",
    "opentravel": "CDLA-Permissive-2.0",
    "foursquare": "Apache-2.0",
    "alltheplaces": "CC0-1.0",
    "all the places": "CC0-1.0",
}


class PlacesExportError(ValueError):
    """Raised when the Overture Places snapshot is malformed or inconsistent."""


def _source_license(dataset: Any) -> str | None:
    if not isinstance(dataset, str) or not dataset.strip():
        return None
    key = " ".join(dataset.casefold().replace("_", " ").replace("-", " ").split())
    for provider, license_name in LICENSES.items():
        normalized = " ".join(provider.casefold().replace("_", " ").replace("-", " ").split())
        if key == normalized:
            return license_name
    return None


def _geometry(value: Any):
    if hasattr(value, "geom_type"):
        return value
    if isinstance(value, dict):
        return shape(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return wkb.loads(bytes(value))
    return None


def _clean_sources(value: Any) -> tuple[list[dict[str, str]], list[str]]:
    if not isinstance(value, list) or not value:
        return [], ["missing_source_provenance"]
    sources: list[dict[str, str]] = []
    unknown: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    for source in value:
        if not isinstance(source, dict):
            unknown.append("<invalid-source-record>")
            continue
        dataset = source.get("dataset")
        record_id = source.get("record_id")
        property_name = source.get("property")
        declared_license = source.get("license")
        license_name = (
            str(declared_license).strip()
            if isinstance(declared_license, str) and declared_license.strip()
            else _source_license(dataset)
        )
        if license_name not in {"CDLA-Permissive-2.0", "Apache-2.0", "CC0-1.0"}:
            license_name = None
        if license_name is None:
            unknown.append(str(dataset or "<missing-provider>"))
            continue
        item = {
            "dataset": str(dataset),
            "license": license_name,
            "record_id": str(record_id) if record_id is not None else "",
            "property": str(property_name) if property_name is not None else "",
        }
        key = (item["dataset"], item["record_id"], item["property"])
        if key not in seen:
            sources.append(item)
            seen.add(key)
    return sources, sorted(set(unknown))


def _clean_place(record: dict[str, Any], aoi) -> tuple[dict[str, Any] | None, str | None]:
    place_id = record.get("id")
    if not isinstance(place_id, str) or not place_id.strip():
        return None, "missing_id"
    geometry = _geometry(record.get("geometry"))
    if geometry is None or geometry.geom_type != "Point" or geometry.is_empty:
        return None, "invalid_or_nonpoint_geometry"
    x, y = geometry.x, geometry.y
    if not math.isfinite(x) or not math.isfinite(y) or not (-180 <= x <= 180 and -90 <= y <= 90):
        return None, "invalid_coordinates"
    if not aoi.covers(geometry):
        return None, "outside_city_context"
    sources, unknown = _clean_sources(record.get("sources"))
    if unknown or not sources:
        return None, "unverified_source_license"
    confidence = record.get("confidence")
    if confidence is not None:
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(float(confidence)) or not 0 <= float(confidence) <= 1:
            return None, "invalid_confidence"
        confidence = float(confidence)
    names = record.get("names") if isinstance(record.get("names"), dict) else {}
    taxonomy = record.get("taxonomy") if isinstance(record.get("taxonomy"), dict) else {}
    addresses = record.get("addresses") if isinstance(record.get("addresses"), list) else []
    clean_addresses = []
    for address in addresses:
        if not isinstance(address, dict):
            continue
        clean = {
            key: str(address[key]).strip()
            for key in ("freeform", "locality", "postcode", "region", "country")
            if address.get(key) is not None and str(address[key]).strip()
        }
        if clean:
            clean_addresses.append(clean)
    brand = record.get("brand") if isinstance(record.get("brand"), dict) else {}
    brand_names = brand.get("names") if isinstance(brand.get("names"), dict) else {}
    return {
        "id": place_id,
        "coordinates": [float(x), float(y)],
        "name": str(names.get("primary") or "").strip() or None,
        "name_common": names.get("common") if isinstance(names.get("common"), dict) else {},
        "basic_category": str(record.get("basic_category") or "").strip() or None,
        "taxonomy": {
            "primary": str(taxonomy.get("primary") or "").strip() or None,
            "hierarchy": taxonomy.get("hierarchy") if isinstance(taxonomy.get("hierarchy"), list) else [],
            "alternates": taxonomy.get("alternates") if isinstance(taxonomy.get("alternates"), list) else [],
        },
        "operating_status": str(record.get("operating_status") or "unknown"),
        "confidence": confidence,
        "brand": str(brand_names.get("primary") or "").strip() or None,
        "addresses": clean_addresses,
        "sources": sources,
    }, None


def _write_jsonl_gzip(path: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    digest = hashlib.sha256()
    count = 0
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            for record in records:
                line = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
                stream.write(line)
                digest.update(line)
                count += 1
    compressed = path.read_bytes()
    return {
        "file": path.name,
        "compression": "gzip",
        "feature_count": count,
        "bytes": len(compressed),
        "sha256": hashlib.sha256(compressed).hexdigest(),
        "uncompressed_sha256": digest.hexdigest(),
    }


def _copy_required_licenses(output: Path, records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    used_licenses = {
        source["license"]
        for record in records
        for source in record["sources"]
    }
    if "Apache-2.0" not in used_licenses:
        return {}
    repository_root = Path(__file__).resolve().parents[2]
    names = ("APACHE-2.0.txt", "Foursquare-OS-Places-NOTICE.txt")
    license_dir = output / "licenses"
    license_dir.mkdir(parents=True, exist_ok=True)
    assets: dict[str, dict[str, Any]] = {}
    for name in names:
        source_path = repository_root / "licenses" / name
        if not source_path.is_file():
            raise PlacesExportError(f"Required third-party license file is missing: {source_path}")
        destination = license_dir / name
        shutil.copyfile(source_path, destination)
        content = destination.read_bytes()
        assets[name] = {
            "file": f"licenses/{name}",
            "bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
    return assets


def export_places(release: str, output: Path, context_margin_m: float = 1500.0) -> dict[str, Any]:
    try:
        from overturemaps.core import StacIndexWarning, record_batch_reader
    except ImportError as error:
        raise PlacesExportError("Install requirements-research-citywide.txt") from error

    aoi_data = build_city_aoi(2026, context_margin_m)
    aoi = shape(aoi_data["geometry"])
    west, south, east, north = aoi.bounds
    collection_url = COLLECTION_URL.format(release=release)
    collection = fetch_json(collection_url)
    if collection.get("id") not in ("place", "places", None):
        raise PlacesExportError(f"Unexpected Overture Places collection ID: {collection.get('id')}")
    from overturemaps.core import StacIndexWarning
    with warnings.catch_warnings():
        warnings.simplefilter("error", StacIndexWarning)
        reader = record_batch_reader(
            "place", bbox=(west, south, east, north), release=release, stac=True,
            connect_timeout=30, request_timeout=180,
        )
    if reader is None:
        raise PlacesExportError("Overture Places query returned no reader")
    accepted: dict[str, dict[str, Any]] = {}
    rejected: Counter[str] = Counter()
    raw_count = 0
    basic_categories: Counter[str] = Counter()
    licenses: Counter[str] = Counter()
    unknown_source_datasets: Counter[str] = Counter()
    source_dataset_counts: Counter[str] = Counter()
    for batch in reader:
        for record in batch.to_pylist():
            raw_count += 1
            raw_sources = record.get("sources") if isinstance(record.get("sources"), list) else []
            source_dataset_counts.update(
                str(source.get("dataset") or "<missing-provider>")
                for source in raw_sources if isinstance(source, dict)
            )
            clean, reason = _clean_place(record, aoi)
            if reason:
                rejected[reason] += 1
                if reason == "unverified_source_license":
                    _, unknown = _clean_sources(record.get("sources"))
                    unknown_source_datasets.update(unknown)
                continue
            assert clean is not None
            if clean["id"] in accepted:
                rejected["duplicate_id"] += 1
                continue
            accepted[clean["id"]] = clean
            basic_categories[clean["basic_category"] or "unknown"] += 1
            for source in clean["sources"]:
                licenses[source["license"]] += 1
    if raw_count == 0:
        raise PlacesExportError("Overture Places query returned zero records; refusing empty package")
    records = [accepted[key] for key in sorted(accepted)]
    output.mkdir(parents=True, exist_ok=True)
    asset = _write_jsonl_gzip(output / "overture-places.jsonl.gz", records)
    license_assets = _copy_required_licenses(output, records)
    manifest = {
        "type": "STLCitywideOverturePlacesSnapshot",
        "schema_version": "1.0.0",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "provider": PROVIDER,
            "release": release,
            "collection_url": collection_url,
            "guide_url": GUIDE_URL,
            "attribution_url": ATTRIBUTION_URL,
            "license_policy": "Use each sources[].license declaration when present; otherwise use the official provider attribution table. Only CDLA-Permissive-2.0, Apache-2.0, and CC0-1.0 are accepted. Unknown or undeclared sources are excluded.",
            "required_notices": [
                "© Overture Maps Foundation; see the source attribution records.",
                "Foursquare OS Places NOTICE is included verbatim with a project change notice when Apache-2.0 source records are present.",
            ],
        },
        "area": {
            "census_geoid": "29510",
            "boundary_year": 2026,
            "context_margin_m": context_margin_m,
            "bbox_wgs84": [west, south, east, north],
            "aoi_sha256": aoi_data["properties"]["geometry_sha256"],
        },
        "summary": {
            "queried_record_count": raw_count,
            "accepted_place_count": len(records),
            "rejected_record_count": sum(rejected.values()),
            "basic_category_counts": dict(sorted(basic_categories.items())),
            "source_license_reference_counts": dict(sorted(licenses.items())),
            "unverified_source_dataset_counts": dict(sorted(unknown_source_datasets.items())),
            "source_dataset_record_counts": dict(sorted(source_dataset_counts.items())),
            "rejection_reasons": dict(sorted(rejected.items())),
        },
        "assets": {"places": asset, "licenses": license_assets},
    }
    manifest_path = output / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default="2026-12-16.0")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--context-margin-m", type=float, default=1500.0)
    args = parser.parse_args()
    if not math.isfinite(args.context_margin_m) or not 0 <= args.context_margin_m <= 10000:
        parser.error("--context-margin-m must be between 0 and 10,000")
    manifest = export_places(args.release, args.output, args.context_margin_m)
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
