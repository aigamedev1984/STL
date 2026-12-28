#!/usr/bin/env python3
"""Inspect USGS metadata and point-cloud directory listings for indexed work units.

This tool downloads small metadata XML files and directory listings only. It
does not download LAZ/LAS point clouds or generate application assets.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import gzip
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, quote, unquote, urljoin, urlparse
from urllib.request import Request, urlopen

S3_BUCKET_URL = "https://prd-tnm.s3.amazonaws.com/"
USER_AGENT = "STL-3D-Explorer-Research/1.0"
MAX_METADATA_XML_BYTES = 5_000_000
MAX_LIST_PAGES = 20
MAX_METADATA_FILES = 1000


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def request_bytes(url: str, limit: int = MAX_METADATA_XML_BYTES) -> bytes:
    request = Request(
        url,
        headers={"Accept": "application/xml,text/html,*/*", "User-Agent": USER_AGENT},
    )
    with urlopen(request, timeout=45) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Remote metadata response exceeded the configured size limit.")
    return data


def extract_s3_prefix(metadata_link: str) -> str:
    query = parse_qs(urlparse(metadata_link).query)
    prefix_values = query.get("prefix", [])
    if not prefix_values or not prefix_values[0]:
        raise ValueError("Metadata link does not contain an S3 prefix query parameter.")
    return prefix_values[0]


def list_s3_objects(prefix: str) -> list[dict]:
    objects = []
    continuation_token = None

    for _ in range(MAX_LIST_PAGES):
        params = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if continuation_token:
            params["continuation-token"] = continuation_token
        payload = request_bytes(S3_BUCKET_URL + "?" + urlencode(params))
        root = ET.fromstring(payload)

        for item in root.iter():
            if local_name(item.tag) != "contents":
                continue
            values = {
                local_name(child.tag): (child.text or "").strip()
                for child in list(item)
            }
            objects.append(
                {
                    "key": values.get("key"),
                    "sizeBytes": int(values["size"]) if values.get("size", "").isdigit() else None,
                    "lastModified": values.get("lastmodified"),
                    "etag": values.get("etag"),
                }
            )

        is_truncated = False
        next_token = None
        for item in root.iter():
            tag = local_name(item.tag)
            if tag == "istruncated":
                is_truncated = (item.text or "").strip().lower() == "true"
            elif tag == "nextcontinuationtoken":
                next_token = (item.text or "").strip()

        if not is_truncated:
            return objects
        if not next_token:
            raise RuntimeError("S3 listing is truncated but has no continuation token.")
        continuation_token = next_token

    raise RuntimeError("S3 listing exceeded the 20-page safety limit.")


class DirectoryLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        href = dict(attrs).get("href")
        if href:
            self.links.append(href)


def list_lpc_directory(directory_url: str) -> list[dict]:
    normalized_url = directory_url.rstrip("/") + "/"
    html = request_bytes(normalized_url, limit=5_000_000).decode("utf-8", errors="replace")
    parser = DirectoryLinkParser()
    parser.feed(html)

    files = []
    for href in parser.links:
        absolute_url = urljoin(normalized_url, href)
        parsed = urlparse(absolute_url)
        name = unquote(parsed.path.rstrip("/").rsplit("/", 1)[-1])
        if not name or name in (".", "..") or href.endswith("/"):
            continue
        if parsed.netloc != urlparse(normalized_url).netloc:
            continue
        files.append({"name": name, "url": absolute_url})
    return sorted(files, key=lambda item: item["name"].lower())


def extract_geographic_bbox(xml_bytes: bytes) -> dict | None:
    root = ET.fromstring(xml_bytes)
    aliases = {
        "west": {"westbc", "westboundlongitude", "westboundinglongitude"},
        "east": {"eastbc", "eastboundlongitude", "eastboundinglongitude"},
        "north": {"northbc", "northboundlatitude", "northboundinglatitude"},
        "south": {"southbc", "southboundlatitude", "southboundinglatitude"},
    }
    values = {}
    for element in root.iter():
        name = local_name(element.tag)
        for direction, names in aliases.items():
            if name in names and element.text:
                try:
                    values[direction] = float(element.text.strip())
                except ValueError:
                    pass
    if len(values) != 4:
        return None
    if values["west"] > values["east"] or values["south"] > values["north"]:
        return None
    return values


def bbox_intersects(first: dict, second: dict) -> bool:
    return not (
        first["east"] < second["west"]
        or first["west"] > second["east"]
        or first["north"] < second["south"]
        or first["south"] > second["north"]
    )


def aoi_bbox_from_report(report: dict) -> dict:
    ring = report["aoi"]["geometry"]["coordinates"][0]
    longitudes = [coordinate[0] for coordinate in ring]
    latitudes = [coordinate[1] for coordinate in ring]
    return {
        "west": min(longitudes),
        "south": min(latitudes),
        "east": max(longitudes),
        "north": max(latitudes),
    }



def extract_metadata_details(xml_bytes: bytes) -> dict:
    root = ET.fromstring(xml_bytes)
    attribute_labels = []
    spatial_fields = {
        "horizdn", "geogcsn", "projcsn", "mapprojn",
        "utmzone", "altdatum", "altunits", "vert_datum",
    }
    text_fields = {
        "title": "title",
        "abstract": "abstract",
        "purpose": "purpose",
        "accessConstraints": "accconst",
        "useConstraints": "useconst",
        "distributionLiability": "distliab",
        "disclaimer": "disclaim",
        "supplementalInformation": "supplinf",
        "citationOrigin": "origin",
        "publicationDate": "pubdate",
        "metadataStandardName": "metstdn",
        "metadataStandardVersion": "metstdv",
    }
    spatial_reference = {}
    access_and_use = {key: [] for key in text_fields}
    for element in root.iter():
        name = local_name(element.tag)
        value = (element.text or "").strip()
        if not value:
            continue
        if name == "attrlabl":
            attribute_labels.append(value)
        elif name in spatial_fields and name not in spatial_reference:
            spatial_reference[name] = value
        for output_name, source_name in text_fields.items():
            if name == source_name and value not in access_and_use[output_name]:
                access_and_use[output_name].append(value)
    return {
        "rootElement": local_name(root.tag),
        "attributeLabels": attribute_labels,
        "spatialReferenceMetadata": spatial_reference,
        "accessAndUseMetadata": access_and_use,
    }


def inspect_one_metadata_object(item: dict, aoi_bbox: dict) -> dict:
    key = item.get("key") or ""
    url = S3_BUCKET_URL + quote(key, safe="/")
    result = {
        "key": key,
        "sizeBytes": item.get("sizeBytes"),
        "lastModified": item.get("lastModified"),
        "url": url,
    }
    try:
        xml_bytes = request_bytes(url)
        if key.lower().endswith('.gz'):
            xml_bytes = gzip.decompress(xml_bytes)
            if len(xml_bytes) > MAX_METADATA_XML_BYTES:
                raise ValueError('Decompressed metadata XML exceeded the configured size limit.')
        bbox = extract_geographic_bbox(xml_bytes)
        result["geographicBbox"] = bbox
        result["intersectsAoi"] = bbox_intersects(bbox, aoi_bbox) if bbox else None
        result["metadataDetails"] = extract_metadata_details(xml_bytes)
        result["xmlBytes"] = len(xml_bytes)
    except (HTTPError, URLError, ET.ParseError, OSError, ValueError, TimeoutError) as error:
        result["error"] = str(error)
    return result




def geometry_bbox(geometry: dict) -> dict | None:
    points = []

    def collect(value):
        if (
            isinstance(value, list)
            and len(value) >= 2
            and isinstance(value[0], (int, float))
            and isinstance(value[1], (int, float))
        ):
            points.append((float(value[0]), float(value[1])))
            return
        if isinstance(value, list):
            for child in value:
                collect(child)

    if not geometry or not geometry.get("coordinates"):
        return None
    collect(geometry["coordinates"])
    if not points:
        return None
    return {
        "west": min(point[0] for point in points),
        "south": min(point[1] for point in points),
        "east": max(point[0] for point in points),
        "north": max(point[1] for point in points),
    }


def epsg_codes_from_wkt(wkt: str) -> list[str]:
    return sorted(set(re.findall(r'AUTHORITY\["EPSG","(\d+)"\]', wkt or "")))


def head_file(url: str) -> dict:
    request = Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
    try:
        with urlopen(request, timeout=30) as response:
            return {
                "status": response.status,
                "contentLength": response.headers.get("Content-Length"),
                "contentType": response.headers.get("Content-Type"),
                "lastModified": response.headers.get("Last-Modified"),
            }
    except HTTPError as error:
        return {"status": error.code, "error": str(error)}
    except (URLError, OSError, TimeoutError) as error:
        return {"error": str(error)}


def inspect_vpc(vpc_url: str, aoi_bbox: dict) -> dict:
    payload = json.loads(request_bytes(vpc_url, limit=100_000_000).decode("utf-8"))
    features = payload.get("features", [])
    intersecting_tiles = []
    epsg_values = set()

    for feature in features:
        bbox = geometry_bbox(feature.get("geometry") or {})
        if not bbox or not bbox_intersects(bbox, aoi_bbox):
            continue
        properties = feature.get("properties") or {}
        assets = feature.get("assets") or {}
        data_asset = assets.get("data") or {}
        relative_href = data_asset.get("href")
        file_url = urljoin(vpc_url, relative_href) if relative_href else None
        wkt = properties.get("proj:wkt2", "")
        epsg_values.update(epsg_codes_from_wkt(wkt))
        tile = {
            "id": feature.get("id"),
            "datetime": properties.get("datetime"),
            "pointCount": properties.get("pc:count"),
            "geographicBbox": bbox,
            "projectedBbox": properties.get("proj:bbox"),
            "epsgCodesInWkt": epsg_codes_from_wkt(wkt),
            "dataAsset": relative_href,
            "dataUrl": file_url,
        }
        if file_url:
            tile["availability"] = head_file(file_url)
        intersecting_tiles.append(tile)

    return {
        "collectionType": payload.get("type"),
        "featureCount": len(features),
        "intersectingTileCount": len(intersecting_tiles),
        "epsgCodesInIntersectingTiles": sorted(epsg_values),
        "intersectingTiles": sorted(
            intersecting_tiles,
            key=lambda item: str(item.get("id") or ""),
        ),
    }


def resolve_vpc_url(point_cloud_link: str | None, workunit: str | None, directory_files: list[dict]) -> tuple[str | None, str | None]:
    vpc_file = next(
        (item for item in directory_files if str(item.get("name", "")).lower().endswith(".vpc")),
        None,
    )
    if vpc_file:
        return vpc_file.get("url"), "directory listing"
    if point_cloud_link and workunit:
        fallback_url = urljoin(
            point_cloud_link.rstrip("/") + "/",
            str(workunit) + ".vpc",
        )
        return fallback_url, "observed work-unit filename fallback"
    return None, None


def inspect_candidate(candidate: dict, aoi_bbox: dict) -> dict:
    attributes = candidate.get("attributes") or {}
    result = {
        "project": attributes.get("project"),
        "workunit": attributes.get("workunit"),
        "horizontalCRS": attributes.get("horiz_crs"),
        "verticalCRS": attributes.get("vert_crs"),
        "geoid": attributes.get("geoid"),
        "metadataLink": attributes.get("metadata_link"),
        "pointCloudLink": attributes.get("lpc_link"),
        "metadataObjects": [],
        "pointCloudDirectoryFiles": [],
        "warnings": [],
    }

    metadata_link = attributes.get("metadata_link")
    if metadata_link:
        try:
            prefix = extract_s3_prefix(metadata_link)
            objects = list_s3_objects(prefix)
            result["metadataObjectCount"] = len(objects)
            result["metadataObjects"] = objects
            if not objects:
                result["warnings"].append("The S3 metadata prefix returned no objects.")
            xml_objects = [
                item for item in objects
                if str(item.get("key", "")).lower().endswith((".xml", ".xml.gz"))
            ]
            if len(xml_objects) > MAX_METADATA_FILES:
                result["warnings"].append(
                    "Metadata XML inventory exceeded 1000 files; only the first 1000 are inspected."
                )
                xml_objects = xml_objects[:MAX_METADATA_FILES]
            if xml_objects:
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
                    inspected = list(
                        executor.map(
                            lambda item: inspect_one_metadata_object(item, aoi_bbox),
                            xml_objects,
                        )
                    )
                result["metadataXml"] = inspected
                result["aoiIntersectingMetadataXml"] = [
                    item for item in inspected if item.get("intersectsAoi") is True
                ]
            else:
                result["warnings"].append("No XML metadata objects were found in the S3 prefix.")
        except (HTTPError, URLError, ET.ParseError, OSError, ValueError, RuntimeError, TimeoutError) as error:
            result["metadataListingError"] = str(error)
            result["warnings"].append("Project metadata listing could not be inspected.")
    else:
        result["warnings"].append("No metadata_link was supplied by the work-unit index.")

    point_cloud_link = attributes.get("lpc_link")
    if point_cloud_link:
        try:
            result["pointCloudDirectoryFiles"] = list_lpc_directory(point_cloud_link)
            if not result["pointCloudDirectoryFiles"]:
                result["warnings"].append("The point-cloud directory returned no browsable file links.")
        except (HTTPError, URLError, OSError, ValueError, TimeoutError) as error:
            result["pointCloudDirectoryError"] = str(error)
            result["warnings"].append(
                "Point-cloud directory listing could not be inspected; attempting the observed VPC filename fallback."
            )
    else:
        result["warnings"].append("No lpc_link was supplied by the work-unit index.")

    vpc_url, vpc_source = resolve_vpc_url(
        point_cloud_link,
        attributes.get("workunit"),
        result["pointCloudDirectoryFiles"],
    )
    if vpc_url:
        result["vpcUrlSource"] = vpc_source
        try:
            result["vpcInventory"] = inspect_vpc(vpc_url, aoi_bbox)
            if result["vpcInventory"]["intersectingTileCount"] == 0:
                result["warnings"].append(
                    "The VPC catalog contains no tile footprint intersecting the provisional AOI."
                )
        except (HTTPError, URLError, OSError, ValueError, TimeoutError) as error:
            result["vpcFileError"] = str(error)
            result["warnings"].append("The VPC catalog could not be inspected.")
    else:
        result["warnings"].append("No VPC catalog URL could be resolved for the work unit.")

    metadata_objects = result.get("metadataObjects", [])
    result["tileGridObjects"] = [
        item for item in metadata_objects
        if "/Shapefiles/" in str(item.get("key", ""))
        and (
            "MSD_Tiles." in str(item.get("key", ""))
            or "StLouisTileGrid/" in str(item.get("key", ""))
        )
    ]
    projection_file = next(
        (item for item in result["tileGridObjects"] if str(item.get("key", "")).lower().endswith(".prj")),
        None,
    )
    if projection_file:
        try:
            projection_url = S3_BUCKET_URL + quote(projection_file["key"], safe="/")
            result["tileGridProjection"] = request_bytes(projection_url).decode("utf-8", errors="replace")
        except (HTTPError, URLError, OSError, ValueError, TimeoutError) as error:
            result["tileGridProjectionError"] = str(error)

    return result


def create_report(preflight_report: dict) -> dict:
    aoi_bbox = aoi_bbox_from_report(preflight_report)
    candidates = preflight_report.get("candidate2017StLouisFeatures", [])
    inspections = [inspect_candidate(item, aoi_bbox) for item in candidates]
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "sourcePreflightFeatureCount": preflight_report.get("featureCount"),
        "aoiBbox": aoi_bbox,
        "candidateCount": len(candidates),
        "candidateResourceInspections": inspections,
        "warnings": [] if candidates else ["No 2017 St. Louis candidate work unit was present in the preflight report."],
        "interpretation": (
            "An intersecting metadata XML is a candidate source record, not automatically a tile footprint; "
            "verify that the XML is tile-level, match it to an existing LAZ/LAS file, inspect the file header, "
            "and confirm valid returns and project accuracy before using it in a bake."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("artifacts/usgs-lidar-preflight.json"),
        help="JSON report produced by query_usgs_lidar.py.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/usgs-lidar-resource-inventory.json"),
        help="Path for the resource inventory report.",
    )
    arguments = parser.parse_args()

    try:
        preflight_report = json.loads(arguments.input.read_text(encoding="utf-8"))
        report = create_report(preflight_report)
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except Exception as error:
        print("Resource inventory failed: {}".format(error), file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, sort_keys=True))
    print("Resource inventory written to {}".format(arguments.output), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
