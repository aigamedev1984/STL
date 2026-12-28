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
import math
import statistics
import struct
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
AOI_BBOX_WGS84 = (-90.196, 38.615, -90.1735, 38.634)
ARCH_POINT_WGS84 = (-90.18497467, 38.6246123)  # approximate center of the Overture Gateway Arch bbox; used only for seamline date lookup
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


def _excel_serial_date(value):
    if not isinstance(value, (int, float)):
        return None
    from datetime import timedelta
    return (datetime(1899, 12, 30) + timedelta(days=float(value))).date().isoformat()


def summarize_accuracy_workbook(parsed_workbook: dict) -> dict:
    summaries = []
    for sheet in parsed_workbook.get("sheets", []):
        rows = sheet.get("records", [])
        checkpoint_rows = [
            row for row in rows
            if isinstance(row.get("Column2"), str)
            and (row["Column2"].startswith("CKP") or row["Column2"].startswith("2024_CKPT"))
            and isinstance(row.get("Column7"), (int, float))
            and isinstance(row.get("Column8"), (int, float))
        ]
        if not checkpoint_rows:
            continue
        residual_x = [float(row["Column7"]) for row in checkpoint_rows]
        residual_y = [float(row["Column8"]) for row in checkpoint_rows]
        rmse_x = math.sqrt(sum(value * value for value in residual_x) / len(residual_x))
        rmse_y = math.sqrt(sum(value * value for value in residual_y) / len(residual_y))
        rmse_r = math.sqrt(rmse_x * rmse_x + rmse_y * rmse_y)
        accuracy_95 = 1.7308 * rmse_r
        col3 = [float(row["Column3"]) for row in checkpoint_rows if isinstance(row.get("Column3"), (int, float))]
        col4 = [float(row["Column4"]) for row in checkpoint_rows if isinstance(row.get("Column4"), (int, float))]
        coordinate_order = "labels_match_values"
        if col3 and col4 and statistics.median(abs(value) for value in col3) > 1_000_000 and statistics.median(abs(value) for value in col4) < 1_000_000:
            coordinate_order = "values_appear_northing_easting_despite_E_N_headers"
        note_counts = {}
        for row in checkpoint_rows:
            note = str(row.get("Column11") or "unspecified")
            note_counts[note] = note_counts.get(note, 0) + 1
        st_louis_rows = [
            row for row in checkpoint_rows
            if str(row.get("Column11") or "").strip().lower() in {"st louis", "st. louis", "saint louis"}
        ]
        st_louis_checkpoints = []
        for row in st_louis_rows:
            swapped_easting = row.get("Column4")
            swapped_northing = row.get("Column3")
            distance = None
            if isinstance(swapped_easting, (int, float)) and isinstance(swapped_northing, (int, float)):
                distance = math.hypot(float(swapped_easting) - 745052.345, float(swapped_northing) - 4278828.094)
            st_louis_checkpoints.append({
                "id": row.get("Column2"),
                "note": row.get("Column11"),
                "rawHeaderLabeledCoordinates": {"E": row.get("Column3"), "N": row.get("Column4")},
                "plausibleSwappedUtmCoordinates": {"E": swapped_easting, "N": swapped_northing},
                "residualsAsLabeled": {"VE": row.get("Column7"), "VN": row.get("Column8")},
                "radialResidualMeters": math.hypot(float(row["Column7"]), float(row["Column8"])),
                "distanceFromArchHeadwallMeters_ifSwapped": distance,
                "interpretation": "The worksheet E/N coordinate columns appear reversed from the UTM15N axis magnitudes. The note says St Louis, not St Louis City; do not treat this as a downtown checkpoint.",
            })
        workbook_date = None
        for row in rows[:3]:
            if str(row.get("Column5") or "").strip().lower() == "date:":
                workbook_date = _excel_serial_date(row.get("Column6"))
        summaries.append({
            "sheet": sheet.get("name"),
            "workbookDate": workbook_date,
            "projectName": next((row.get("Column3") for row in rows[:1] if row.get("Column2") == "Project"), None),
            "checkpointCount": len(checkpoint_rows),
            "recomputedHorizontalAccuracy": {
                "rmseXorHeaderVE_Meters": rmse_x,
                "rmseYorHeaderVN_Meters": rmse_y,
                "rmseR_Meters": rmse_r,
                "nssdaAccuracy95Meters_using1_7308Factor": accuracy_95,
            },
            "coordinateColumnAssessment": coordinate_order,
            "checkpointNotesCounts": note_counts,
            "StLouisNoteCheckpoints": st_louis_checkpoints,
        })
    return {"sheetSummaries": summaries}


def _point_in_ring(point, ring) -> bool:
    x, y = point
    inside = False
    if len(ring) < 3:
        return False
    previous = ring[-1]
    for current in ring:
        x1, y1 = previous
        x2, y2 = current
        # Boundary points count as inside for seamline identification.
        cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
        if abs(cross) < 1e-12 and min(x1, x2) - 1e-12 <= x <= max(x1, x2) + 1e-12 and min(y1, y2) - 1e-12 <= y <= max(y1, y2) + 1e-12:
            return True
        if (y1 > y) != (y2 > y):
            intersection_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < intersection_x:
                inside = not inside
        previous = current
    return inside


def _point_in_polygon(point, rings) -> bool:
    return sum(1 for ring in rings if _point_in_ring(point, ring)) % 2 == 1


def _point_in_bbox(point, bbox) -> bool:
    x, y = point
    west, south, east, north = bbox
    return west <= x <= east and south <= y <= north


def _orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_intersect(a, b, c, d) -> bool:
    o1, o2 = _orientation(a, b, c), _orientation(a, b, d)
    o3, o4 = _orientation(c, d, a), _orientation(c, d, b)
    if (o1 > 0 > o2 or o2 > 0 > o1) and (o3 > 0 > o4 or o4 > 0 > o3):
        return True
    eps = 1e-12
    if abs(o1) <= eps and min(a[0], b[0]) - eps <= c[0] <= max(a[0], b[0]) + eps and min(a[1], b[1]) - eps <= c[1] <= max(a[1], b[1]) + eps:
        return True
    if abs(o2) <= eps and min(a[0], b[0]) - eps <= d[0] <= max(a[0], b[0]) + eps and min(a[1], b[1]) - eps <= d[1] <= max(a[1], b[1]) + eps:
        return True
    if abs(o3) <= eps and min(c[0], d[0]) - eps <= a[0] <= max(c[0], d[0]) + eps and min(c[1], d[1]) - eps <= a[1] <= max(c[1], d[1]) + eps:
        return True
    if abs(o4) <= eps and min(c[0], d[0]) - eps <= b[0] <= max(c[0], d[0]) + eps and min(c[1], d[1]) - eps <= b[1] <= max(c[1], d[1]) + eps:
        return True
    return False


def _polygon_intersects_bbox(rings, bbox) -> bool:
    west, south, east, north = bbox
    corners = [(west, south), (east, south), (east, north), (west, north)]
    if any(_point_in_polygon(corner, rings) for corner in corners):
        return True
    rect_edges = list(zip(corners, corners[1:] + corners[:1]))
    for ring in rings:
        if any(_point_in_bbox(point, bbox) for point in ring):
            return True
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if any(_segments_intersect(a, b, c, d) for c, d in rect_edges):
                return True
    return False


def inspect_seamline_shapefile(archive, shp_info, dbf_records, aoi_bbox, arch_point) -> dict:
    aoi_bbox_candidates = []
    aoi_polygon_matches = []
    arch_point_matches = []
    record_count = 0
    with archive.open(shp_info, "r") as stream:
        header = stream.read(100)
        if len(header) != 100 or struct.unpack_from(">i", header, 0)[0] != 9994:
            raise ValueError("Invalid seamline shapefile header.")
        header_shape_type = struct.unpack_from("<i", header, 32)[0]
        while True:
            record_header = stream.read(8)
            if not record_header:
                break
            if len(record_header) != 8:
                raise ValueError("Truncated seamline shapefile record header.")
            record_number, content_length_words = struct.unpack(">ii", record_header)
            content = stream.read(content_length_words * 2)
            if len(content) != content_length_words * 2:
                raise ValueError("Truncated seamline shapefile record content.")
            record_count += 1
            if len(content) < 4:
                continue
            shape_type = struct.unpack_from("<i", content, 0)[0]
            if shape_type == 0:
                continue
            if shape_type not in (5, 15, 25):
                continue
            if len(content) < 44:
                continue
            min_x, min_y, max_x, max_y = struct.unpack_from("<4d", content, 4)
            if max_x < aoi_bbox[0] or min_x > aoi_bbox[2] or max_y < aoi_bbox[1] or min_y > aoi_bbox[3]:
                if not (min_x <= arch_point[0] <= max_x and min_y <= arch_point[1] <= max_y):
                    continue
            num_parts, num_points = struct.unpack_from("<ii", content, 36)
            if num_parts <= 0 or num_points < 3:
                continue
            parts_offset = 44
            points_offset = parts_offset + 4 * num_parts
            if points_offset + 16 * num_points > len(content):
                raise ValueError("Invalid seamline polygon part/point offsets.")
            part_indices = list(struct.unpack_from("<{}i".format(num_parts), content, parts_offset))
            all_points = [
                struct.unpack_from("<2d", content, points_offset + 16 * index)
                for index in range(num_points)
            ]
            part_indices.append(num_points)
            rings = [all_points[part_indices[index] : part_indices[index + 1]] for index in range(num_parts)]
            attributes = dbf_records[record_number - 1] if 0 < record_number <= len(dbf_records) else {}
            summary = {
                "recordNumber": record_number,
                "bboxWgs84": [min_x, min_y, max_x, max_y],
                "attributes": attributes,
            }
            if min_x <= arch_point[0] <= max_x and min_y <= arch_point[1] <= max_y and _point_in_polygon(arch_point, rings):
                arch_point_matches.append(summary)
            if _polygon_intersects_bbox(rings, aoi_bbox):
                aoi_polygon_matches.append(summary)
            else:
                if max_x >= aoi_bbox[0] and min_x <= aoi_bbox[2] and max_y >= aoi_bbox[1] and min_y <= aoi_bbox[3]:
                    aoi_bbox_candidates.append(summary)
    return {
        "headerShapeType": header_shape_type,
        "shapeRecordCount": record_count,
        "dbfRecordCount": len(dbf_records),
        "recordCountsMatch": record_count == len(dbf_records),
        "aoiBboxCandidateCount": len(aoi_bbox_candidates),
        "aoiPolygonIntersectionCount": len(aoi_polygon_matches),
        "archPointMatchCount": len(arch_point_matches),
        "aoiBboxCandidates": aoi_bbox_candidates,
        "aoiPolygonMatches": aoi_polygon_matches,
        "archPointMatches": arch_point_matches,
    }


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
    accuracy_assessments = []
    dbf_summaries = []
    dbf_records_by_member = {}
    projection_files = []
    seamline_shp_info = None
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
            if member_lower.endswith(".shp") and "seamline" in member_lower:
                seamline_shp_info = info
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
                accuracy_assessments.append({
                    "member": info.filename,
                    **summarize_accuracy_workbook(parsed),
                })
                continue
            if member_lower.endswith(".dbf"):
                parsed = parse_dbf(raw)
                stem = str(Path(info.filename).with_suffix()).replace("\\", "/")
                dbf_records_by_member[stem] = parsed.get("records", [])
                field_value_summaries = {}
                for field in parsed.get("fields", []):
                    name = field["name"]
                    values = [str(row[name]) for row in parsed.get("records", []) if row.get(name) is not None]
                    counts = {}
                    for value in values:
                        counts[value] = counts.get(value, 0) + 1
                    field_value_summaries[name] = {
                        "distinctValueCount": len(counts),
                        "mostCommonValues": sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:10],
                        "sampleValues": sorted(counts)[:20],
                    }
                dbf_summaries.append({
                    "member": info.filename,
                    "bytes": info.file_size,
                    "recordCount": parsed.get("recordCount", 0),
                    "fields": parsed.get("fields", []),
                    "fieldValueSummaries": field_value_summaries,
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
        seamline_dbf_stem = "2024_Seamlines/2024_mo_seams_wgs"
        seamline_records = dbf_records_by_member.get(seamline_dbf_stem, [])
        seamline_spatial = None
        if seamline_shp_info is not None and seamline_records:
            seamline_spatial = inspect_seamline_shapefile(
                archive,
                seamline_shp_info,
                seamline_records,
                AOI_BBOX_WGS84,
                ARCH_POINT_WGS84,
            )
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
        "accuracyAssessments": accuracy_assessments,
        "dbfDatasets": dbf_summaries,
        "projectionFiles": projection_files,
        "seamlineSpatialMatches": seamline_spatial,
        "aoiBboxWgs84": list(AOI_BBOX_WGS84),
        "archPointWgs84ForSeamlineLookup": {
            "longitude": ARCH_POINT_WGS84[0],
            "latitude": ARCH_POINT_WGS84[1],
            "source": "Approximate center of the Overture Gateway Arch parent feature bbox; locator only, not a survey control point.",
        },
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
