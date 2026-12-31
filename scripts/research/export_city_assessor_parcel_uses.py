#!/usr/bin/env python3
"""Download and sanitize St. Louis Assessor parcel-use data for building association.

Only parcel identifiers, address hashes, use codes, and use descriptions are
retained. Raw site addresses, owners, owner addresses, and contact fields are
never written to the output artifact.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import shutil
import time
import urllib.error
import urllib.request
import zipfile

import shapefile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.world.address_matching import address_match_keys, parse_site_address


PARCEL_JOIN_URL = "https://static.stlouis-mo.gov/open-data/PLANNING/parcels/parcels-basic-info.csv"
PARCEL_LAND_RECORDS_URL = "https://www.stlouis-mo.gov/data/upload/data-files/par.zip"
LANDUSE_VOCAB_URL = "https://www.stlouis-mo.gov/customcf/endpoints/metadata/vocabulary-elements-download.cfm?format=json&id=24"
DATASET_URL = "https://www.stlouis-mo.gov/data/datasets/dataset.cfm?id=195"
TERMS_URL = "https://dynamic.stlouis-mo.gov/opendata/terms.cfm"
SCHEMA_VERSION = "1.0.0"


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _download(url: str, path: Path, max_attempts: int = 5) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "STL-World-Research/1.0 (citywide building-use classification)"},
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = path.with_name(path.name + ".part")
    transient_http_statuses = {408, 425, 429, 500, 502, 503, 504}
    last_error: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=180) as response, partial_path.open("wb") as output:
                shutil.copyfileobj(response, output)
                status = getattr(response, "status", 200)
            content = partial_path.read_bytes()
            if not content:
                raise OSError(f"Downloaded an empty public-data response from {url}")
            partial_path.replace(path)
            return {
                "url": url,
                "http_status": status,
                "bytes": len(content),
                "sha256": sha256_bytes(content),
                "download_attempts": attempt,
            }
        except urllib.error.HTTPError as error:
            last_error = error
            partial_path.unlink(missing_ok=True)
            if error.code not in transient_http_statuses or attempt >= max_attempts:
                raise
            retry_after = error.headers.get("Retry-After") if error.headers else None
            try:
                delay = min(60.0, max(1.0, float(retry_after))) if retry_after else min(30.0, 2.0 ** attempt)
            except ValueError:
                delay = min(30.0, 2.0 ** attempt)
            print(f"Transient HTTP {error.code} downloading {url}; retry {attempt + 1}/{max_attempts} in {delay:.1f}s.")
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            last_error = error
            partial_path.unlink(missing_ok=True)
            if attempt >= max_attempts:
                raise
            delay = min(30.0, 2.0 ** attempt)
            print(f"Transient network error downloading {url}; retry {attempt + 1}/{max_attempts} in {delay:.1f}s: {error}")
            time.sleep(delay)
    raise RuntimeError(f"Unable to download {url} after {max_attempts} attempts") from last_error


def _walk_vocabulary(value: Any):
    if isinstance(value, dict):
        normalized = {str(key).casefold(): child for key, child in value.items()}
        code_fields = ("code", "value", "identifier", "element_id")
        title_fields = ("title", "name", "description", "label", "element_name")
        if any(field in normalized for field in code_fields) and any(field in normalized for field in title_fields):
            yield normalized
        for child in value.values():
            yield from _walk_vocabulary(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_vocabulary(child)


def load_landuse_vocabulary(path: Path) -> dict[str, str]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    result: dict[str, str] = {}
    for row in _walk_vocabulary(payload):
        code_value = row.get("code") or row.get("value") or row.get("identifier") or row.get("element_id")
        title = str(
            row.get("title") or row.get("name") or row.get("description")
            or row.get("label") or row.get("element_name") or ""
        ).strip()
        code = normalize_code(code_value)
        if code and title:
            result[code] = title
    if len(result) < 100:
        preview = json.dumps(payload, ensure_ascii=False)[:2500]
        raise ValueError(f"Assessor Land Use vocabulary unexpectedly small: {len(result)} entries; top-level type={type(payload).__name__}; keys={list(payload)[:20] if isinstance(payload, dict) else None}; preview={preview}")
    return result


def normalize_code(value: Any) -> str | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if re.fullmatch(r"\d+\.0+", raw):
        raw = raw.split(".", 1)[0]
    return raw.upper()


ZONING_DISTRICTS = {
    "A": {"name": "Single-Family Dwelling District", "category": "residential_zoning"},
    "B": {"name": "Two-Family Dwelling District", "category": "residential_zoning"},
    "C": {"name": "Multiple-Family Dwelling District", "category": "residential_zoning"},
    "D": {"name": "Multiple-Family Dwelling District", "category": "residential_zoning"},
    "E": {"name": "Multiple-Family Dwelling District", "category": "residential_zoning"},
    "F": {"name": "Neighborhood Commercial District", "category": "commercial_zoning"},
    "G": {"name": "Local Commercial and Office District", "category": "commercial_zoning"},
    "H": {"name": "Area Commercial District", "category": "commercial_zoning"},
    "I": {"name": "Central Business District", "category": "commercial_zoning"},
    "J": {"name": "Industrial District", "category": "industrial_zoning"},
    "K": {"name": "Unrestricted District", "category": "unrestricted_zoning"},
    "L": {"name": "Jefferson Memorial District", "category": "special_district_zoning"},
    "X": {"name": "Not Zoned", "category": "not_zoned"},
}


def load_parcel_zoning(dbf_path: Path) -> tuple[dict[str, list[dict[str, str]]], dict[str, int]]:
    reader = shapefile.Reader(dbf=str(dbf_path), encoding="latin1")
    fields = [str(item[0]).strip().casefold() for item in reader.fields[1:]]
    if "handle" not in fields or not any(name in fields for name in ("zoning1", "zoning2", "zoning3")):
        raise ValueError("City Land Records DBF is missing HANDLE or ZONING1-3 fields")
    handle_index = fields.index("handle")
    zoning_indices = [(name, fields.index(name)) for name in ("zoning1", "zoning2", "zoning3") if name in fields]
    result: dict[str, list[dict[str, str]]] = {}
    unknown: Counter[str] = Counter()
    row_count = 0
    for record in reader.iterRecords():
        row_count += 1
        handle = str(record[handle_index] or "").strip()
        if not handle:
            continue
        zones = result.setdefault(handle, [])
        for field, index in zoning_indices:
            code = str(record[index] or "").strip().upper()
            if not code or code in {"0", "00", "N/A", "NONE", "NULL"}:
                continue
            district = ZONING_DISTRICTS.get(code)
            if not district:
                unknown[code] += 1
                item = {"field": field.upper(), "code": code, "district_name": "Unknown zoning code", "zoning_category": "unknown_zoning"}
            else:
                item = {
                    "field": field.upper(),
                    "code": code,
                    "district_name": district["name"],
                    "zoning_category": district["category"],
                }
            if item not in zones:
                zones.append(item)
    reader.close()
    for zones in result.values():
        zones.sort(key=lambda item: (item["field"], item["code"]))
    return result, {
        "raw_parcel_row_count": row_count,
        "parcel_handle_count": len(result),
        "unknown_zoning_code_occurrence_count": sum(unknown.values()),
        "unknown_zoning_code_counts": dict(sorted(unknown.items())),
    }


def extract_land_records_dbf(zip_path: Path, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        candidates = [name for name in archive.namelist() if Path(name).name.casefold() == "par.dbf"]
        if len(candidates) != 1:
            raise ValueError(f"Expected exactly one par.dbf in City Land Records archive, found {len(candidates)}")
        payload = archive.read(candidates[0])
    output_path.write_bytes(payload)
    return output_path


def classify_assessor_landuse(code: str | None, description: str) -> str | None:
    text = re.sub(r"[^A-Z0-9 ]", " ", description.upper())
    text = " ".join(text.split())
    if not text:
        return None
    if "MIXED USE" in text or "COMMERCIAL RESIDENTIAL" in text:
        return "mixed_use"
    if "COMMERCIAL CONDOMINIUM" in text:
        return "generic_commercial"
    if any(token in text for token in ("SINGLE FAMILY", "TWO FAMILY", "THREE FAMILY", "FOUR FAMILY", "APARTMENT", "CONDOMINIUM", "RESIDENTIAL", "DWELLING", "DORMITORY")):
        return "residential"
    if any(token in text for token in ("CHURCH", "SYNAGOGUE", "MOSQUE", "TEMPLE", "CONVENT", "RELIGIOUS")):
        return "religious"
    if any(token in text for token in ("HOSPITAL", "CLINIC", "MEDICAL", "DENTAL", "DOCTOR", "PHARMACY", "HEALTH CARE", "HEALTH SERVICES", "NURSING HOME", "ADULT DAYCARE", "ASSISTED LIVING")):
        return "healthcare"
    if any(token in text for token in ("SCHOOL", "COLLEGE", "UNIVERSITY", "EDUCATION", "DAY CARE", "KINDERGARTEN")):
        return "education"
    if any(token in text for token in ("RESTAURANT", "EATING PLACE", "FAST FOOD", "CAFE", "COFFEE SHOP", "BAKERY", "TAVERN", "BAR AND GRILL", "DRINKING PLACE", "NIGHTCLUB", "LOUNGE", "CATERING")):
        return "food_and_drink"
    if any(token in text for token in ("HOTEL", "MOTEL", "LODGING", "BED AND BREAKFAST", "AIRBNB")):
        return "lodging"
    if any(token in text for token in ("PARKING LOT", "PARKING GARAGE", "PARKING STRUCTURE")):
        return "parking"
    if any(token in text for token in ("AUTOMOBILE", "AUTO REPAIR", "CAR WASH", "GAS STATION", "FUEL STATION", "VEHICLE")):
        return "automotive"
    if any(token in text for token in ("MANUFACTUR", "INDUSTRIAL", "FACTORY", "WAREHOUSE", "MILL", "PRODUCTION PLANT", "ASSEMBLY PLANT")):
        return "industrial_logistics"
    if any(token in text for token in ("BUS TRANSPORT", "RAILROAD", "AIRCRAFT", "TRUCKING", "FREIGHT", "TRANSPORTATION", "TRANSIT TERMINAL")):
        return "transportation"
    if any(token in text for token in ("BANK", "FINANCE", "INSURANCE", "REAL ESTATE", "LEGAL", "LAW OFFICE", "ACCOUNTING", "PROFESSIONAL OFFICE", "BUSINESS OFFICE", "OFFICE BUILDING", "CONSULTING")):
        return "professional_services"
    if any(token in text for token in ("BARBER", "BEAUTY", "HAIRDRESS", "LAUNDRY", "DRY CLEAN", "PERSONAL SERVICE", "REPAIR SERVICE")):
        return "personal_services"
    if any(token in text for token in ("GROCERY", "FOOD MARKET", "SUPERMARKET", "DEPARTMENT STORE", "RETAIL", "WHOLESALE", "STORE", "SHOPPING CENTER", "SHOPPING MALL")):
        return "retail"
    if any(token in text for token in ("MUSEUM", "THEATER", "THEATRE", "CINEMA", "ART GALLERY", "ENTERTAINMENT", "CULTURAL", "ARENA", "AMUSEMENT")):
        return "entertainment_culture"
    if any(token in text for token in ("PARK", "PLAYGROUND", "RECREATION", "SPORT", "GYMNASIUM", "GOLF COURSE", "BOWLING")):
        return "recreation"
    if any(token in text for token in ("GOVERNMENT", "MUNICIPAL", "CITY HALL", "POLICE", "FIRE STATION", "COURTHOUSE", "PUBLIC LIBRARY", "POST OFFICE", "CIVIC")):
        return "civic_government"
    if "VACANT" in text:
        return "vacant_or_unknown"
    if "COMMERCIAL" in text:
        return "generic_commercial"

    code_number = int(code) if code and code.isdigit() else None
    if code_number is not None:
        first_digit = code_number // 1000
        return {
            1: "residential",
            2: "industrial_logistics",
            3: "industrial_logistics",
            4: "transportation",
            5: "retail",
            6: "professional_services",
            7: "entertainment_culture",
            8: "civic_government",
        }.get(first_digit)
    return None


def _field(row: dict[str, Any], *names: str) -> str:
    normalized = {str(key).strip().casefold(): value for key, value in row.items()}
    for name in names:
        value = normalized.get(name.casefold())
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _parcel_address_keys(row: dict[str, Any]) -> dict[str, str] | None:
    number = _field(row, "LowAddrNum", "LowAddressNumber")
    high_number = _field(row, "HighAddrNum", "HighAddressNumber")
    street_name = _field(row, "StName", "StreetName")
    pre = _field(row, "StPreDir", "StreetPreDirection")
    suffix = _field(row, "StType", "StreetType")
    post = _field(row, "StSufDir", "StreetPostDirection")
    unit = _field(row, "StdUnitNum", "StandardUnitNumber")
    if number and (not high_number or normalize_code(number) == normalize_code(high_number)) and street_name:
        street = " ".join(part for part in (pre, street_name, suffix, post) if part)
        keys = address_match_keys(number, street, unit)
        if keys:
            return keys
    return parse_site_address(_field(row, "SITEADDR", "SiteAddress"), unit)


def _write_jsonl_gzip(path: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    raw = b"".join(
        (json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        for row in rows
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        with gzip.GzipFile(fileobj=handle, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            stream.write(raw)
    compressed = path.read_bytes()
    return {
        "file": path.name,
        "compression": "gzip",
        "feature_count": len(rows),
        "bytes": len(compressed),
        "uncompressed_bytes": len(raw),
        "sha256": sha256_bytes(compressed),
    }


def export_parcel_uses(output: Path, download_dir: Path | None = None) -> dict[str, Any]:
    working = download_dir or (output.parent / "assessor-source")
    parcel_csv_path = working / "parcels-basic-info.csv"
    vocabulary_path = working / "assessor-landuse-vocabulary.json"
    land_records_zip = working / "parcels-land-records.zip"
    land_records_dbf = working / "par.dbf"
    parcel_source = _download(PARCEL_JOIN_URL, parcel_csv_path)
    vocabulary_source = _download(LANDUSE_VOCAB_URL, vocabulary_path)
    zoning_source = _download(PARCEL_LAND_RECORDS_URL, land_records_zip)
    extract_land_records_dbf(land_records_zip, land_records_dbf)
    zoning_by_handle, zoning_summary = load_parcel_zoning(land_records_dbf)
    vocabulary = load_landuse_vocabulary(vocabulary_path)

    rows: dict[tuple[str, str], dict[str, Any]] = {}
    rejected: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    code_counts: Counter[str] = Counter()
    unknown_code_counts: Counter[str] = Counter()
    zoning_matched_parcel_count = 0
    zoning_code_counts: Counter[str] = Counter()
    raw_count = 0
    with parcel_csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"siteaddr", "asrlanduse1", "asrlanduse2"}
        headers = {str(name).strip().casefold() for name in (reader.fieldnames or [])}
        if not required.issubset(headers):
            raise ValueError(f"Parcel Joining CSV is missing required columns: {sorted(required - headers)}")
        for row in reader:
            raw_count += 1
            keys = _parcel_address_keys(row)
            if not keys:
                rejected["no_normalizable_site_address"] += 1
                continue
            landuse_codes = []
            for field in ("AsrLandUse1", "AsrLandUse2"):
                code = normalize_code(_field(row, field))
                if not code or code in {"0", "00", "000", "0000", "-1", "N/A", "NONE", "NULL"}:
                    continue
                description = vocabulary.get(code)
                if not description:
                    unknown_code_counts[code] += 1
                    continue
                category = classify_assessor_landuse(code, description)
                landuse_codes.append({
                    "code": code,
                    "description": description,
                    "game_category": category,
                })
                code_counts[code] += 1
                if category:
                    category_counts[category] += 1
            handle = _field(row, "HANDLE", "Handle")
            zoning_codes = zoning_by_handle.get(handle, []) if handle else []
            if not landuse_codes and not zoning_codes:
                rejected["no_landuse_code_or_zoning"] += 1
                continue
            parcel_id = _field(row, "ParcelId", "Parcel_ID")
            zip_code = _field(row, "ZIP", "ZipCode", "PostalCode")
            if zoning_codes:
                zoning_matched_parcel_count += 1
                zoning_code_counts.update(item["code"] for item in zoning_codes)
            record = {
                "handle": handle or None,
                "zoning_codes": zoning_codes,
                "parcel_id": parcel_id or None,
                "address_base_key_sha256": keys["base"],
                "address_unit_key_sha256": keys.get("unit"),
                "postal_code": zip_code or None,
                "assessor_class_code": _field(row, "AsrClassCode", "AssessorClassCode") or None,
                "landuse_codes": sorted(landuse_codes, key=lambda item: (item["code"], item["description"])),
                "source": "City of St. Louis Assessor's Office",
            }
            key = (record["address_base_key_sha256"], record["handle"] or record["parcel_id"] or "")
            rows[key] = record

    records = sorted(rows.values(), key=lambda item: (item["address_base_key_sha256"], str(item["handle"] or "")))
    output.mkdir(parents=True, exist_ok=True)
    asset = _write_jsonl_gzip(output / "parcel-uses.jsonl.gz", records)
    manifest = {
        "type": "STLCityAssessorParcelUseSnapshot",
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "dataset": "City of St. Louis Parcel Joining Data",
            "publisher": "City of St. Louis Assessor's Office",
            "dataset_url": DATASET_URL,
            "terms_url": TERMS_URL,
            "reuse_note": "Tabular public dataset; raw addresses are hashed for joins and are not included in the output. No owner names, owner addresses, or contact fields are retained.",
            "data_terms": "City public-dataset terms disclaim warranties; use of derived data remains subject to those terms.",
            "parcel_csv": parcel_source,
            "landuse_vocabulary": vocabulary_source,
            "parcel_land_records_zoning": zoning_source,
        },
        "license": {
            "statement": "City of St. Louis public-dataset terms; no separate SPDX license is declared by the publisher.",
            "attribution": "City of St. Louis Assessor's Office",
            "terms_url": TERMS_URL,
        },
        "summary": {
            "raw_parcel_row_count": raw_count,
            "retained_parcel_row_count": len(records),
            "unique_address_hash_count": len({row["address_base_key_sha256"] for row in records}),
            "landuse_code_count": len(code_counts),
            "landuse_code_record_counts": dict(sorted(code_counts.items())),
            "game_category_record_counts": dict(sorted(category_counts.items())),
            "rejected_row_reasons": dict(sorted(rejected.items())),
            "unknown_landuse_code_occurrence_count": sum(unknown_code_counts.values()),
            "unknown_landuse_code_counts_top_50": dict(unknown_code_counts.most_common(50)),
            "zoning_source_parcel_row_count": zoning_summary["raw_parcel_row_count"],
            "zoning_source_parcel_handle_count": zoning_summary["parcel_handle_count"],
            "zoning_matched_parcel_count": zoning_matched_parcel_count,
            "zoning_code_record_counts": dict(sorted(zoning_code_counts.items())),
            "unknown_zoning_code_occurrence_count": zoning_summary["unknown_zoning_code_occurrence_count"],
            "unknown_zoning_code_counts": zoning_summary["unknown_zoning_code_counts"],
            "raw_addresses_retained": False,
            "owner_fields_retained": False,
        },
        "assets": {"parcel_uses": asset},
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--download-dir", type=Path)
    args = parser.parse_args()
    manifest = export_parcel_uses(args.output, args.download_dir)
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
