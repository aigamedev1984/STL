#!/usr/bin/env python3
"""Inspect USGS 2017 St. Louis lidar accuracy report and checkpoint tables.

Downloads only small public metadata/report files. It never downloads LAZ/LAS
point-cloud files or any game/runtime assets.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import xml.etree.ElementTree as ET

USER_AGENT = "STL-3D-Explorer-Research/1.0"
S3_BUCKET_URL = "https://prd-tnm.s3.amazonaws.com/"
DEM_IMAGE_SERVICE_URL = "https://lidar.msdis.missouri.edu/arcgis/rest/services/MO_StLouis_2017_B17_DEM_UTM/ImageServer"
FILES = {
    "accuracyReportPdf": "Reports/StLouis-MSD LiDAR Accuracy Report.pdf",
    "acquisitionProcessingReportPdf": "Reports/StLouis-MSD LiDAR Acquisition Processing Report.pdf",
    "qcPointsWorkbook": "Reports/Survey/2017 MSD LiDAR Survey QC Points UTM15 Meters.xlsx",
    "calibrationPointsWorkbook": "Reports/Survey/2017 MSD LiDAR Calibration Survey Points UTM15 Meters.xlsx",
    "nvaCheckPointsDbf": "Shapefiles/MSD_NVA_Survey_Check_Points_UTM15.dbf",
    "vvaCheckPointsDbf": "Shapefiles/MSD_VVA_Survey_Check_Points_UTM15.dbf",
    "calibrationControlPointsDbf": "Shapefiles/MSD_Calibration_Control_Points_UTM15.dbf",
    "nvaCheckPointsShp": "Shapefiles/MSD_NVA_Survey_Check_Points_UTM15.shp",
    "vvaCheckPointsShp": "Shapefiles/MSD_VVA_Survey_Check_Points_UTM15.shp",
    "calibrationControlPointsShp": "Shapefiles/MSD_Calibration_Control_Points_UTM15.shp",
    "nvaProjection": "Shapefiles/MSD_NVA_Survey_Check_Points_UTM15.prj",
    "vvaProjection": "Shapefiles/MSD_VVA_Survey_Check_Points_UTM15.prj",
    "calibrationProjection": "Shapefiles/MSD_Calibration_Control_Points_UTM15.prj",
}


def download_bytes(url: str, limit: int = 10_000_000) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=60) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Source file exceeded the configured download limit.")
    return data


def metadata_prefix(metadata_link: str) -> str:
    query = parse_qs(urlparse(metadata_link).query)
    prefix = query.get("prefix", [None])[0]
    if not prefix:
        raise ValueError("The WESM metadata link does not contain an S3 prefix.")
    return prefix.rstrip("/") + "/"


def dbf_value(raw: bytes, field_type: str, decimals: int):
    if field_type in ("N", "F"):
        text = raw.decode("ascii", errors="replace").strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return text
        if decimals == 0 and value.is_integer():
            return int(value)
        return value
    if field_type == "I" and len(raw) == 4:
        return struct.unpack("<i", raw)[0]
    if field_type == "B" and len(raw) == 8:
        return struct.unpack("<d", raw)[0]
    if field_type == "L":
        value = raw[:1].upper()
        return True if value in (b"T", b"Y") else False if value in (b"F", b"N") else None
    if field_type == "C":
        return raw.decode("cp1252", errors="replace").strip() or None
    if field_type == "D":
        return raw.decode("ascii", errors="replace").strip() or None
    return raw.hex()


def residual_statistics(records: list[dict]) -> dict:
    keywords = ("DIFF", "DZ", "ERR", "RESID", "DEVIAT", "RMSE", "ACCUR")
    if not records:
        return {}
    result = {}
    for field in records[0]:
        if not any(word in field.upper() for word in keywords):
            continue
        values = [
            float(record[field])
            for record in records
            if isinstance(record.get(field), (int, float))
        ]
        if not values:
            continue
        absolute = sorted(abs(value) for value in values)
        p95_index = max(0, math.ceil(0.95 * len(absolute)) - 1)
        result[field] = {
            "count": len(values),
            "min": min(values),
            "max": max(values),
            "mean": sum(values) / len(values),
            "rmse": math.sqrt(sum(value * value for value in values) / len(values)),
            "meanAbsolute": sum(abs(value) for value in values) / len(values),
            "p95Absolute": absolute[p95_index],
        }
    return result


def parse_dbf(data: bytes) -> dict:
    if len(data) < 33:
        raise ValueError("DBF file is too short.")
    record_count = struct.unpack_from("<I", data, 4)[0]
    header_length = struct.unpack_from("<H", data, 8)[0]
    record_length = struct.unpack_from("<H", data, 10)[0]
    fields = []
    offset = 32
    while offset < header_length and data[offset] != 0x0D:
        descriptor = data[offset : offset + 32]
        if len(descriptor) < 32:
            raise ValueError("DBF field descriptor is truncated.")
        name = descriptor[0:11].split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()
        fields.append(
            {
                "name": name,
                "type": chr(descriptor[11]),
                "length": descriptor[16],
                "decimals": descriptor[17],
            }
        )
        offset += 32

    records = []
    cursor = header_length
    for _ in range(record_count):
        row = data[cursor : cursor + record_length]
        if len(row) < record_length:
            raise ValueError("DBF record data is truncated.")
        if row[:1] != b"*":
            position = 1
            record = {}
            for field in fields:
                width = field["length"]
                record[field["name"]] = dbf_value(
                    row[position : position + width],
                    field["type"],
                    field["decimals"],
                )
                position += width
            records.append(record)
        cursor += record_length

    return {
        "recordCount": record_count,
        "activeRecordCount": len(records),
        "fields": fields,
        "records": records,
        "candidateResidualStatistics": residual_statistics(records),
    }



def parse_shp_points(data: bytes) -> dict:
    if len(data) < 100:
        raise ValueError("Shapefile is shorter than its 100-byte header.")
    file_code = struct.unpack_from(">i", data, 0)[0]
    file_length_words = struct.unpack_from(">i", data, 24)[0]
    version = struct.unpack_from("<i", data, 28)[0]
    shape_type = struct.unpack_from("<i", data, 32)[0]
    bbox = struct.unpack_from("<4d", data, 36)
    z_range = struct.unpack_from("<2d", data, 68)
    points = []
    offset = 100

    while offset + 8 <= len(data):
        record_number, content_length_words = struct.unpack_from(">ii", data, offset)
        content_start = offset + 8
        content_length = content_length_words * 2
        content_end = content_start + content_length
        if content_end > len(data) or content_length < 4:
            raise ValueError("Shapefile record {} is truncated.".format(record_number))
        record_shape_type = struct.unpack_from("<i", data, content_start)[0]
        point = {"recordNumber": record_number, "shapeType": record_shape_type}
        if record_shape_type in (1, 11, 21):
            if content_length < 20:
                raise ValueError("Point record {} is too short.".format(record_number))
            point["x"], point["y"] = struct.unpack_from("<2d", data, content_start + 4)
            if record_shape_type == 11 and content_length >= 28:
                point["z"] = struct.unpack_from("<d", data, content_start + 20)[0]
            elif record_shape_type == 21 and content_length >= 28:
                point["m"] = struct.unpack_from("<d", data, content_start + 20)[0]
        points.append(point)
        offset = content_end

    return {
        "fileCode": file_code,
        "fileLengthBytesFromHeader": file_length_words * 2,
        "version": version,
        "shapeType": shape_type,
        "bbox": {"xmin": bbox[0], "ymin": bbox[1], "xmax": bbox[2], "ymax": bbox[3]},
        "zRange": {"min": z_range[0], "max": z_range[1]},
        "recordCount": len(points),
        "points": points,
    }



def column_index(cell_reference: str) -> int:
    letters = re.match(r"[A-Z]+", cell_reference or "")
    if not letters:
        return 0
    value = 0
    for char in letters.group(0):
        value = value * 26 + ord(char) - ord("A") + 1
    return value - 1


def parse_xlsx(data: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        rel_ns = "{http://schemas.openxmlformats.org/package/2006/relationships}"
        sheet_ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        office_rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
        relation_targets = {
            item.attrib["Id"]: item.attrib["Target"]
            for item in relationships.findall(rel_ns + "Relationship")
        }

        shared_strings = []
        if "xl/sharedStrings.xml" in names:
            shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in shared_root.findall(sheet_ns + "si"):
                shared_strings.append(
                    "".join(node.text or "" for node in item.iter(sheet_ns + "t"))
                )

        sheets = []
        for sheet in workbook.find(sheet_ns + "sheets"):
            name = sheet.attrib.get("name", "Sheet")
            relationship_id = sheet.attrib.get(office_rel_ns + "id")
            target = relation_targets.get(relationship_id)
            if not target:
                continue
            sheet_path = posixpath.normpath(
                target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
            )
            if sheet_path not in names:
                continue
            root = ET.fromstring(archive.read(sheet_path))
            sheet_data = root.find(sheet_ns + "sheetData")
            raw_rows = []
            for row in sheet_data.findall(sheet_ns + "row") if sheet_data is not None else []:
                cells = {}
                for cell in row.findall(sheet_ns + "c"):
                    reference = cell.attrib.get("r", "")
                    column = column_index(reference)
                    cell_type = cell.attrib.get("t")
                    value_node = cell.find(sheet_ns + "v")
                    value = value_node.text if value_node is not None else None
                    if cell_type == "s" and value is not None:
                        value = shared_strings[int(value)]
                    elif cell_type == "inlineStr":
                        inline = cell.find(sheet_ns + "is")
                        value = "".join(node.text or "" for node in inline.iter(sheet_ns + "t")) if inline is not None else ""
                    elif value is not None and cell_type not in ("str", "b"):
                        try:
                            number = float(value)
                            value = int(number) if number.is_integer() else number
                        except ValueError:
                            pass
                    cells[column] = value
                if cells:
                    raw_rows.append(cells)

            if raw_rows:
                max_column = max(max(row) for row in raw_rows)
                header_values = [raw_rows[0].get(index) for index in range(max_column + 1)]
                headers = [
                    str(value).strip() if value not in (None, "") else "Column{}".format(index + 1)
                    for index, value in enumerate(header_values)
                ]
                records = []
                for row in raw_rows[1:]:
                    records.append(
                        {
                            headers[index]: row.get(index)
                            for index in range(max_column + 1)
                            if row.get(index) is not None
                        }
                    )
            else:
                headers, records = [], []
            sheets.append(
                {
                    "name": name,
                    "headers": headers,
                    "rowCount": len(records),
                    "records": records,
                }
            )
        return {"sheetCount": len(sheets), "sheets": sheets}


def metric_context_snippets(text: str) -> list[str]:
    lines = text.splitlines()
    keywords = ("rmsez", "95% confidence level", "95th percentile")
    snippets = []
    for index, line in enumerate(lines):
        if any(keyword in line.lower() for keyword in keywords):
            snippet = "\n".join(lines[max(0, index - 1) : min(len(lines), index + 4)]).strip()
            if snippet and snippet not in snippets:
                snippets.append(snippet)
    return snippets


def extract_pdf_text(pdf_bytes: bytes) -> dict:
    executable = shutil.which("pdftotext")
    if not executable:
        return {
            "available": False,
            "reason": "pdftotext is not installed on this runner; the PDF was downloaded and hashed but not text-extracted.",
        }
    with tempfile.TemporaryDirectory() as directory:
        pdf_path = Path(directory) / "accuracy-report.pdf"
        pdf_path.write_bytes(pdf_bytes)
        process = subprocess.run(
            [executable, "-layout", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    text = process.stdout or ""
    keywords = ("rmse", "nva", "vva", "95th", "95%", "vertical accuracy", "checkpoint", "accuracy")
    relevant = [
        line.strip()
        for line in text.splitlines()
        if any(keyword in line.lower() for keyword in keywords)
    ]
    return {
        "available": True,
        "exitCode": process.returncode,
        "characterCount": len(text),
        "pageCount": sum(1 for page in text.split(chr(12)) if page.strip()),
        "relevantLines": relevant[:200],
        "metricContextSnippets": metric_context_snippets(text),
        "textPreview": text[:6000],
        "textTail": text[-6000:],
        "fullText": text,
        "stderr": process.stderr[:2000],
    }


def inspect_file(prefix: str, name: str, relative_path: str, parser=None, limit: int = 10_000_000) -> dict:
    key = prefix + relative_path
    url = S3_BUCKET_URL + quote(key, safe="/")
    data = download_bytes(url, limit=limit)
    result = {
        "name": name,
        "key": key,
        "url": url,
        "sizeBytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    if parser:
        result["parsed"] = parser(data)
    if name.endswith("Pdf"):
        result["textExtraction"] = extract_pdf_text(data)
    return result


def section_between(text: str, start_marker: str, end_marker: str) -> str:
    lower = text.lower()
    start = lower.find(start_marker.lower())
    if start < 0:
        raise ValueError("Accuracy report section not found: {}".format(start_marker))
    end = lower.find(end_marker.lower(), start + len(start_marker))
    return text[start : end if end >= 0 else len(text)]


def row_values(section: str, label: str) -> list[float]:
    lines = section.splitlines()
    for index, line in enumerate(lines):
        position = line.lower().find(label.lower())
        if position < 0:
            continue
        suffix = line[position + len(label) :]
        if ")" in suffix:
            suffix = suffix.rsplit(")", 1)[-1]
        values = re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?", suffix)
        if not values:
            for following in lines[index + 1 : index + 5]:
                values = re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?", following)
                if values:
                    break
        if values:
            return [float(value) for value in values]
    raise ValueError("Accuracy table row not found: {}".format(label))


def extract_accuracy_metrics(text: str) -> dict:
    control = section_between(
        text,
        "Swath Lidar Control Accuracy Results",
        "Lidar QC Check",
    )
    swath = section_between(
        text,
        "Unclassified Swath LAS QC Accuracy Results",
        "DEM QC Accuracy Results",
    )
    dem = section_between(
        text,
        "DEM QC Accuracy Results",
        "Horizontal Check for Ground Point matching Lidar points",
    )

    control_count = row_values(control, "Count")[0]
    control_rmse = row_values(control, "RMSEz")[0]
    control_confidence = row_values(control, "Confidence Level")[0]
    swath_count = row_values(swath, "Count")[0]
    swath_rmse = row_values(swath, "RMSEz")[0]
    swath_confidence = row_values(swath, "Confidence Level")[0]
    dem_counts = row_values(dem, "Count")
    dem_rmse = row_values(dem, "RMSEz")
    dem_confidence = row_values(dem, "Confidence Level")
    dem_p95 = row_values(dem, "95th Percentile")

    if not all(len(values) == 3 for values in (dem_counts, dem_rmse, dem_confidence, dem_p95)):
        raise ValueError("The DEM accuracy table did not contain three result columns.")

    dem_labels = ("overall", "nva", "vva")
    derived_dem = {
        label: {
            "count": int(dem_counts[index]),
            "rmsezMeters": dem_rmse[index],
            "confidence95Meters": dem_confidence[index],
            "percentile95Meters": dem_p95[index],
        }
        for index, label in enumerate(dem_labels)
    }
    specifications = {
        "nvaRmsezMaximumMeters": 0.10,
        "nvaConfidence95MaximumMeters": 0.196,
        "vvaPercentile95MaximumMeters": 0.294,
    }
    return {
        "swathControl": {
            "count": int(control_count),
            "rmsezMeters": control_rmse,
            "confidence95Meters": control_confidence,
        },
        "unclassifiedSwathNVA": {
            "count": int(swath_count),
            "rmsezMeters": swath_rmse,
            "confidence95Meters": swath_confidence,
        },
        "derivedDEM": derived_dem,
        "specifications": specifications,
        "compliance": {
            "unclassifiedSwathNVA_RMSEz": swath_rmse <= specifications["nvaRmsezMaximumMeters"],
            "unclassifiedSwathNVA_Confidence95": swath_confidence <= specifications["nvaConfidence95MaximumMeters"],
            "derivedDEM_NVA_RMSEz": derived_dem["nva"]["rmsezMeters"] <= specifications["nvaRmsezMaximumMeters"],
            "derivedDEM_NVA_Confidence95": derived_dem["nva"]["confidence95Meters"] <= specifications["nvaConfidence95MaximumMeters"],
            "derivedDEM_VVA_Percentile95": derived_dem["vva"]["percentile95Meters"] <= specifications["vvaPercentile95MaximumMeters"],
        },
        "controlCountNarrativeDiscrepancy": {
            "narrativeCount": 35 if "35 NVA control points" in text else None,
            "accuracyTableCount": int(control_count),
            "calibrationCheckpointDbfCount": 20,
            "note": "The report narrative mentions 35 NVA control points, while its control-accuracy table and calibration shapefile contain 20. Treat the table/shapefile count as the analysed calibration sample and retain the discrepancy for source review.",
        },
    }


def get_json_with_retry(url: str) -> dict:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(4):
        try:
            with urlopen(request, timeout=90) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if "error" in payload:
                raise ValueError("ArcGIS ImageServer error: {}".format(payload["error"]))
            return payload
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            retry_after = error.headers.get("Retry-After")
            try:
                delay = int(retry_after)
            except (TypeError, ValueError):
                delay = min(3 * (2 ** attempt), 20)
            time.sleep(min(max(delay, 1), 30))
        except (URLError, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(min(3 * (2 ** attempt), 20))
    raise RuntimeError("ArcGIS ImageServer request exhausted its retries.")


def checkpoint_field(record: dict, field_name: str):
    for name, value in record.items():
        if name.lower() == field_name.lower():
            return value
    raise KeyError("Checkpoint DBF field not found: {}".format(field_name))


def summarize_dem_samples(checkpoints: list[dict], samples: list[dict]) -> dict:
    residuals = []
    missing = []
    seen = set()
    location_ids = []
    spatial_references = set()

    for order, sample in enumerate(samples, start=1):
        try:
            location_id = int(sample.get("locationId", order))
        except (TypeError, ValueError):
            location_id = order
        if location_id < 1 or location_id > len(checkpoints) or location_id in seen:
            location_id = order
        seen.add(location_id)
        location_ids.append(location_id)

        location = sample.get("location") or {}
        spatial_reference = (location.get("spatialReference") or {}).get("wkid")
        if spatial_reference is not None:
            spatial_references.add(spatial_reference)

        raw_value = sample.get("value")
        try:
            dem_z = float(str(raw_value).replace(",", ""))
        except (TypeError, ValueError):
            missing.append(location_id)
            continue

        checkpoint = checkpoints[location_id - 1]
        residual = dem_z - float(checkpoint["z"])
        residuals.append(
            {
                "id": checkpoint["id"],
                "locationId": location_id,
                "surveyedZ": float(checkpoint["z"]),
                "demZ": dem_z,
                "residualMeters": residual,
                "resolution": sample.get("resolution"),
            }
        )

    missing.extend(index for index in range(1, len(checkpoints) + 1) if index not in seen)
    values = [item["residualMeters"] for item in residuals]
    absolute = sorted(abs(value) for value in values)
    if values:
        p95_index = max(0, math.ceil(0.95 * len(absolute)) - 1)
        statistics = {
            "count": len(values),
            "meanBiasMeters": sum(values) / len(values),
            "rmseMeters": math.sqrt(sum(value * value for value in values) / len(values)),
            "meanAbsoluteMeters": sum(abs(value) for value in values) / len(values),
            "percentile95AbsoluteMeters": absolute[p95_index],
            "maximumAbsoluteMeters": max(absolute),
        }
    else:
        statistics = {"count": 0}

    return {
        "inputCheckpointCount": len(checkpoints),
        "returnedSampleCount": len(samples),
        "validSampleCount": len(residuals),
        "missingLocationIds": sorted(set(missing)),
        "sampleLocationSpatialReferences": sorted(spatial_references),
        "statistics": statistics,
        "residuals": residuals,
    }


def sample_nva_checkpoints_from_dem(nva_dbf_records: list[dict]) -> dict:
    checkpoints = [
        {
            "id": str(checkpoint_field(record, "ID")),
            "x": float(checkpoint_field(record, "X")),
            "y": float(checkpoint_field(record, "Y")),
            "z": float(checkpoint_field(record, "Z")),
        }
        for record in nva_dbf_records
    ]
    geometry = {
        "points": [[point["x"], point["y"]] for point in checkpoints],
        "spatialReference": {"wkid": 6344},
    }
    method_results = {}
    for interpolation in ("RSP_NearestNeighbor", "RSP_BilinearInterpolation"):
        parameters = {
            "geometryType": "esriGeometryMultipoint",
            "geometry": json.dumps(geometry, separators=(",", ":")),
            "returnFirstValueOnly": "true",
            "interpolation": interpolation,
            "pixelSize": "1,1",
            "f": "json",
        }
        url = DEM_IMAGE_SERVICE_URL + "/getSamples?" + urlencode(parameters)
        try:
            payload = get_json_with_retry(url)
            sample_summary = summarize_dem_samples(checkpoints, payload.get("samples", []))
            returned_references = sample_summary["sampleLocationSpatialReferences"]
            method_results[interpolation] = {
                "status": "success",
                "serviceUrl": DEM_IMAGE_SERVICE_URL,
                "inputSpatialReference": "EPSG:6344",
                "serviceMetadataSpatialReference": "WKID 26915 (ArcGIS ImageServer REST metadata)",
                "returnedSampleSpatialReferences": returned_references,
                "returnedSampleSpatialReferenceDescription": (
                    "Esri WKID 102384: NAD_1983_2011_UTM_Zone_15N, equivalent to EPSG:6344"
                    if 102384 in returned_references
                    else None
                ),
                "coordinateReferenceMatch": bool(returned_references) and all(
                    reference in (102384, 6344) for reference in returned_references
                ),
                "pixelSizeMeters": 1,
                "samples": sample_summary,
            }
        except Exception as error:
            method_results[interpolation] = {
                "status": "error",
                "serviceUrl": DEM_IMAGE_SERVICE_URL,
                "inputSpatialReference": "EPSG:6344",
                "error": str(error),
            }
    nearest = method_results.get("RSP_NearestNeighbor", {})
    bilinear = method_results.get("RSP_BilinearInterpolation", {})
    methods_identical = None
    if nearest.get("status") == "success" and bilinear.get("status") == "success":
        nearest_values = [
            (item["id"], item["demZ"])
            for item in nearest["samples"]["residuals"]
        ]
        bilinear_values = [
            (item["id"], item["demZ"])
            for item in bilinear["samples"]["residuals"]
        ]
        methods_identical = nearest_values == bilinear_values

    return {
        "purpose": "Independent cross-check of surveyed NVA checkpoint elevations against the 1 m bare-earth DEM ImageServer.",
        "note": "Only NVA points are sampled; VVA points are not compared to a bare-earth DEM. Residual is DEM sample minus surveyed checkpoint Z.",
        "methodsReturnedIdenticalSamples": methods_identical,
        "methods": method_results,
    }


def create_report(snapshot: dict) -> dict:
    metadata_link = snapshot["source"]["metadataLink"]
    prefix = metadata_prefix(metadata_link)
    files = {}

    for name, relative_path in FILES.items():
        parser = None
        if name.endswith("Dbf"):
            parser = parse_dbf
        elif name.endswith("Workbook"):
            parser = parse_xlsx
        elif name.endswith("Shp"):
            parser = parse_shp_points
        elif name.endswith("Projection"):
            parser = lambda data: data.decode("utf-8", errors="replace")
        limit = 5_000_000 if name.endswith("Pdf") else 1_000_000
        files[name] = inspect_file(prefix, name, relative_path, parser=parser, limit=limit)

    accuracy_metrics = extract_accuracy_metrics(
        files["accuracyReportPdf"]["textExtraction"].get("fullText", "")
    )
    nva_dem_sample_cross_check = sample_nva_checkpoints_from_dem(
        files["nvaCheckPointsDbf"]["parsed"]["records"]
    )
    accuracy_metrics["controlCountNarrativeDiscrepancy"]["calibrationCheckpointDbfCount"] = (
        files["calibrationControlPointsDbf"]["parsed"]["activeRecordCount"]
    )

    cross_checks = {}
    for label, dbf_name, shp_name, prj_name in (
        ("nva", "nvaCheckPointsDbf", "nvaCheckPointsShp", "nvaProjection"),
        ("vva", "vvaCheckPointsDbf", "vvaCheckPointsShp", "vvaProjection"),
        ("calibration", "calibrationControlPointsDbf", "calibrationControlPointsShp", "calibrationProjection"),
    ):
        dbf_report = files[dbf_name].get("parsed") or {}
        shp_report = files[shp_name].get("parsed") or {}
        cross_checks[label] = {
            "dbfActiveRecordCount": dbf_report.get("activeRecordCount"),
            "shapefileRecordCount": shp_report.get("recordCount"),
            "dbfShpRecordCountsMatch": dbf_report.get("activeRecordCount") == shp_report.get("recordCount"),
            "projectionWkt": files[prj_name].get("parsed"),
        }

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": {
            "provider": "USGS 3DEP",
            "project": snapshot["source"]["project"],
            "workunit": snapshot["source"]["workunit"],
            "metadataLink": metadata_link,
        },
        "method": "Downloaded only project accuracy PDFs, small QC/calibration XLSX files, and DBF/SHP/PRJ checkpoint metadata. No LAS/LAZ point-cloud files were downloaded.",
        "crossChecks": cross_checks,
        "accuracyMetrics": accuracy_metrics,
        "nvaDemSampleCrossCheck": nva_dem_sample_cross_check,
        "files": files,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=Path("research/results/usgs-2017-arch-aoi-vpc-inventory.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/usgs-lidar-accuracy-inspection.json"),
    )
    arguments = parser.parse_args()

    try:
        snapshot = json.loads(arguments.snapshot.read_text(encoding="utf-8"))
        report = create_report(snapshot)
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except Exception as error:
        print("USGS accuracy inspection failed: {}".format(error), file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, sort_keys=True))
    print("Accuracy inspection written to {}".format(arguments.output), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
