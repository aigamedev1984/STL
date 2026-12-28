#!/usr/bin/env python3
"""Inspect St. Louis City acquisition/accuracy metadata in the MSDIS imagery archive.

The metadata ZIP is downloaded to a temporary directory, checksum-recorded, and
deleted after inspection. No imagery pixels or county imagery ZIPs are fetched.
"""
from __future__ import annotations

import argparse
import hashlib
import gzip
import json
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

# Reuse the repository's tested, dependency-free XLSX and DBF parsers.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.research.inspect_usgs_accuracy import parse_dbf, parse_xlsx

DEFAULT_URL = (
    "https://msdis-archive.missouri.edu/archive/Missouri_Imagery/"
    "Statewide2024/2024_MO_Orthoimagery_Metadata.zip"
)
EXPECTED_BYTES = 130_758_820
MAX_DOWNLOAD_BYTES = 200_000_000
MAX_METADATA_MEMBER_BYTES = 20_000_000
TEXT_SUFFIXES = (".xml", ".xml.gz", ".txt", ".txt.gz", ".html", ".json", ".csv", ".prj", ".met", ".md")
USER_AGENT = "STL-3D-Explorer-Research/1.0 (open geospatial QA)"
CITY_TERMS = (
    "stlouis city",
    "stlouiscity",
    "st. louis city",
    "st louis city",
    "city of st. louis",
    "city of saint louis",
)
FIELD_NAMES = {
    "title", "pubdate", "caldate", "begdate", "enddate", "procdate",
    "current", "horizpar", "horizpa", "vertacc", "vertaccr",
    "horizdn", "ellips", "geodetic", "utmzone", "utm", "projcs",
    "spref", "useconst", "accconst", "distliab", "abstract",
    "purpose", "srcinfo", "srccite", "procdesc", "lineage",
    "cloud", "flight", "acqdate", "acquisitiondate",
}


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":")[-1].lower()


def _text(element: ElementTree.Element) -> str:
    return " ".join(part.strip() for part in element.itertext() if part.strip())


def summarize_xml(xml_bytes: bytes, member_name: str) -> dict:
    root = ElementTree.fromstring(xml_bytes)
    fields: dict[str, list[str]] = {}
    for element in root.iter():
        name = _local_name(element.tag)
        if name in FIELD_NAMES or "horiz" in name or "accuracy" in name:
            value = _text(element)
            if value:
                bucket = fields.setdefault(name, [])
                if value not in bucket:
                    bucket.append(value)
    title_values = fields.get("title", [])
    date_fields = {
        key: values for key, values in fields.items()
        if key in {"pubdate", "caldate", "begdate", "enddate", "procdate", "current", "acqdate", "acquisitiondate"}
    }
    accuracy_fields = {
        key: values for key, values in fields.items()
        if "horiz" in key or "accuracy" in key or key in {"vertacc", "vertaccr"}
    }
    projection_fields = {
        key: values for key, values in fields.items()
        if key in {"horizdn", "ellips", "geodetic", "utmzone", "utm", "projcs", "spref"}
    }
    constraints = {
        key: values for key, values in fields.items()
        if key in {"useconst", "accconst", "distliab"}
    }
    return {
        "member": member_name,
        "title": title_values[:5],
        "dateFields": date_fields,
        "accuracyFields": accuracy_fields,
        "projectionFields": projection_fields,
        "constraints": constraints,
        "selectedMetadataFields": fields,
    }


def _is_city_metadata(member_name: str, xml_bytes: bytes) -> bool:
    name = member_name.lower().replace("_", " ").replace("-", " ")
    if any(term in name for term in CITY_TERMS):
        return True
    # Filename conventions vary; inspect metadata text only, not binary imagery.
    text = xml_bytes.decode("utf-8", errors="ignore").lower()
    return any(term in text for term in CITY_TERMS)


def _city_rows(parsed_dbf: dict) -> list[dict]:
    matches = []
    for record in parsed_dbf.get("records", []):
        text = json.dumps(record, ensure_ascii=False).lower()
        if any(term in text for term in CITY_TERMS):
            matches.append(record)
    return matches


def inspect_archive(archive_path: Path) -> dict:
    records = []
    all_xml_metadata = []
    city_named_members = []
    archive_inventory = []
    city_text_matches = []
    text_members_scanned = 0
    xml_members_scanned = 0
    workbook_summaries = []
    dbf_summaries = []
    projection_files = []
    with zipfile.ZipFile(archive_path, "r") as archive:
        for info in archive.infolist():
            member_lower = info.filename.lower()
            archive_inventory.append({
                "name": info.filename,
                "bytes": info.file_size,
                "compressedBytes": info.compress_size,
            })
            if "stlouis" in member_lower or "st louis" in member_lower:
                city_named_members.append({
                    "name": info.filename,
                    "bytes": info.file_size,
                    "compressedBytes": info.compress_size,
                })
            if info.is_dir():
                continue
            if info.file_size > MAX_METADATA_MEMBER_BYTES:
                continue
            raw = archive.read(info)
            if member_lower.endswith((".prj", ".wkt")):
                projection_files.append({
                    "member": info.filename,
                    "text": raw.decode("utf-8", errors="replace").strip(),
                })
                continue
            if member_lower.endswith((".xlsx", ".xlsm")):
                parsed = parse_xlsx(raw)
                sheet_summaries = []
                for sheet in parsed.get("sheets", []):
                    records_for_sheet = sheet.get("records", [])
                    city_records = []
                    for row in records_for_sheet:
                        row_text = json.dumps(row, ensure_ascii=False).lower()
                        if any(term in row_text for term in CITY_TERMS):
                            city_records.append(row)
                    sheet_summaries.append({
                        "name": sheet.get("name"),
                        "headers": sheet.get("headers", []),
                        "rowCount": sheet.get("rowCount", 0),
                        "cityMatchingRows": city_records,
                        "records": records_for_sheet[:500],
                    })
                workbook_summaries.append({
                    "member": info.filename,
                    "bytes": info.file_size,
                    "sheetCount": parsed.get("sheetCount", 0),
                    "sheets": sheet_summaries,
                })
                continue
            if member_lower.endswith(".dbf"):
                parsed = parse_dbf(raw)
                dbf_summaries.append({
                    "member": info.filename,
                    "bytes": info.file_size,
                    "recordCount": parsed.get("recordCount", 0),
                    "fields": parsed.get("fields", []),
                    "cityMatchingRecords": _city_rows(parsed),
                    "cityMatchingRecordCount": len(_city_rows(parsed)),
                })
                continue
            if not member_lower.endswith(TEXT_SUFFIXES):
                continue
            text_members_scanned += 1
            if member_lower.endswith((".xml.gz", ".txt.gz")):
                raw = gzip.decompress(raw)
            decoded = raw.decode("utf-8", errors="replace")
            decoded_lower = decoded.lower()
            matched_terms = [term for term in CITY_TERMS if term in decoded_lower]
            if matched_terms:
                first_match = min(decoded_lower.find(term) for term in matched_terms)
                snippet_start = max(0, first_match - 300)
                snippet_end = min(len(decoded), first_match + 1200)
                city_text_matches.append({
                    "member": info.filename,
                    "matchedTerms": matched_terms,
                    "snippet": decoded[snippet_start:snippet_end],
                })
            if not member_lower.endswith((".xml", ".xml.gz")):
                continue
            xml_members_scanned += 1
            try:
                xml_summary = summarize_xml(raw, info.filename)
                all_xml_metadata.append(xml_summary)
                if matched_terms or any(term in member_lower.replace("_", " ").replace("-", " ") for term in CITY_TERMS):
                    records.append(xml_summary)
            except ElementTree.ParseError as error:
                if matched_terms:
                    records.append({
                        "member": info.filename,
                        "parseError": str(error),
                        "matchedCityText": True,
                    })
    return {
        "archiveMemberCount": len(archive_inventory),
        "archiveMemberInventory": archive_inventory[:1000],
        "textMembersScanned": text_members_scanned,
        "xmlMembersScanned": xml_members_scanned,
        "cityNamedArchiveMembers": city_named_members,
        "cityTextMatches": city_text_matches,
        "allXmlMetadata": all_xml_metadata,
        "cityMetadataRecords": records,
        "cityMetadataRecordCount": len(records),
        "workbooks": workbook_summaries,
        "dbfDatasets": dbf_summaries,
        "projectionFiles": projection_files,
    }

def download_archive(url: str, destination: Path, expected_bytes: int = EXPECTED_BYTES) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(request, timeout=90) as response, destination.open("wb") as output:
        status = getattr(response, "status", None)
        if status != 200:
            raise RuntimeError("MSDIS metadata archive returned HTTP {}".format(status))
        content_length = response.headers.get("Content-Length")
        if content_length and int(content_length) > MAX_DOWNLOAD_BYTES:
            raise ValueError("MSDIS metadata archive exceeds the configured download cap.")
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("MSDIS metadata archive exceeded the configured download cap.")
            digest.update(chunk)
            output.write(chunk)
    if expected_bytes and total != expected_bytes:
        raise ValueError(
            "MSDIS metadata archive byte count mismatch: expected {}, received {}".format(
                expected_bytes, total
            )
        )
    return {
        "url": url,
        "httpStatus": status,
        "bytes": total,
        "sha256": digest.hexdigest(),
    }


def inspect_msdis_metadata(
    output_path: Path,
    url: str = DEFAULT_URL,
    expected_bytes: int = EXPECTED_BYTES,
) -> dict:
    with tempfile.TemporaryDirectory(prefix="stl-msdis-ortho-metadata-") as temp_dir:
        archive_path = Path(temp_dir) / "msdis-ortho-metadata.zip"
        download = download_archive(url, archive_path, expected_bytes)
        archive_summary = inspect_archive(archive_path)
    report = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "Missouri Spatial Data Information Service (MSDIS)",
        "product": "Missouri 2023/2024 six-inch statewide orthophotography metadata archive",
        "download": download,
        "inspection": archive_summary,
        "interpretation": {
            "cityMetadataFound": archive_summary["cityMetadataRecordCount"] > 0,
            "cityReferenceFoundInAnyTextMember": len(archive_summary["cityTextMatches"]) > 0,
            "acquisitionYear": "unresolved_until_city_metadata_dates_are_reviewed",
            "horizontalAccuracy": "unresolved_until_city_metadata_accuracy_fields_are_reviewed",
            "license": "CC BY 4.0 per the MSDIS Missouri Statewide Aerial Imagery Collection registry entry; retain attribution.",
            "rawArchiveRetention": "The metadata ZIP was temporary and deleted after inspection. No imagery pixels or county imagery ZIPs were downloaded.",
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "download": download,
        "archiveMemberCount": archive_summary["archiveMemberCount"],
        "textMembersScanned": archive_summary["textMembersScanned"],
        "xmlMembersScanned": archive_summary["xmlMembersScanned"],
        "cityTextMatchCount": len(archive_summary["cityTextMatches"]),
        "cityNamedArchiveMemberCount": len(archive_summary["cityNamedArchiveMembers"]),
        "cityMetadataRecordCount": archive_summary["cityMetadataRecordCount"],
        "output": str(output_path),
    }, indent=2))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--expected-bytes", type=int, default=EXPECTED_BYTES)
    parser.add_argument("--output", type=Path, default=Path("artifacts/msdis-ortho-metadata.json"))
    args = parser.parse_args()
    if args.expected_bytes <= 0 or args.expected_bytes > MAX_DOWNLOAD_BYTES:
        parser.error("--expected-bytes must be positive and no greater than the download cap")
    inspect_msdis_metadata(args.output, args.url, args.expected_bytes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
