#!/usr/bin/env python3
"""Transform and export a small georeferenced MSDIS downtown QA image.

Project EPSG:6344 coordinates are first converted to NAD83(2011) geographic
coordinates with a verified inverse UTM operation, then transformed to
NAD83(1986)/UTM15N through NOAA NGS NCAT (NADCON 5.0). The source image is
downloaded only as a temporary CI artifact; it is never committed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.research.query_ngs_control import ncat_transform_url

IMAGE_SERVICE_URL = (
    "https://stateimagery.msdis.missouri.edu/arcgis/rest/services/"
    "Missouri_6inch_Statewide_2023_2024_Dynamic/ImageServer"
)
USER_AGENT = "STL-3D-Explorer-Research/1.0 (open geospatial QA)"
PROJECT_CRS = "EPSG:6344"
PROJECT_GEOGRAPHIC_CRS = "EPSG:6318"
IMAGE_CRS = "EPSG:26915"
DEFAULT_CENTER_EASTING = 745052.345
DEFAULT_CENTER_NORTHING = 4278828.094
DEFAULT_CENTER_LABEL = "NGS JC0188 Gateway Arch headwall mark"
DEFAULT_SAMPLE_NAME = "arch"
SAMPLE_SIZE_METERS = 512.0
EXPECTED_GSD_METERS = 0.15
MAX_IMAGE_BYTES = 100_000_000


def _request_json(url: str, timeout: int = 60) -> dict:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(4):
        try:
            with urlopen(request, timeout=timeout) as response:
                if response.status != 200:
                    raise RuntimeError("HTTP {} for {}".format(response.status, url))
                payload = json.loads(response.read().decode("utf-8"))
            if isinstance(payload, dict) and "error" in payload:
                raise RuntimeError("ArcGIS/NCAT error: {}".format(payload["error"]))
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object response.")
            return payload
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            delay = min(3 * (2 ** attempt), 20)
            time.sleep(delay)
        except (URLError, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(min(3 * (2 ** attempt), 20))
    raise RuntimeError("Request retries exhausted.")


def _download_bytes(url: str, limit: int = MAX_IMAGE_BYTES, timeout: int = 120) -> tuple[bytes, str | None]:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError("Image download returned HTTP {}".format(response.status))
        content_type = response.headers.get("Content-Type")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Image export exceeds the configured 100 MB cap.")
    if not data:
        raise ValueError("Image export returned an empty body.")
    return data, content_type


def project_sample_corners(
    center_easting: float = DEFAULT_CENTER_EASTING,
    center_northing: float = DEFAULT_CENTER_NORTHING,
    sample_size_meters: float = SAMPLE_SIZE_METERS,
) -> dict:
    if sample_size_meters <= 0 or sample_size_meters > 2000:
        raise ValueError("Sample size must be in (0, 2000] metres.")
    half_size_meters = sample_size_meters / 2.0
    return {
        "SW": (center_easting - half_size_meters, center_northing - half_size_meters),
        "SE": (center_easting + half_size_meters, center_northing - half_size_meters),
        "NE": (center_easting + half_size_meters, center_northing + half_size_meters),
        "NW": (center_easting - half_size_meters, center_northing + half_size_meters),
    }

def _verified_project_to_geographic_transform():
    try:
        from pyproj import CRS
        from pyproj.transformer import TransformerGroup
    except ImportError as error:
        raise RuntimeError('Install requirements-research-projection.txt before running this export.') from error
    group = TransformerGroup(
        CRS.from_user_input(PROJECT_CRS),
        CRS.from_user_input(PROJECT_GEOGRAPHIC_CRS),
        always_xy=True,
    )
    if not group.best_available or not group.transformers:
        raise RuntimeError("No best-available operation from EPSG:6344 to EPSG:6318.")
    transformer = group.transformers[0]
    return transformer, {
        "sourceCrs": PROJECT_CRS,
        "targetCrs": PROJECT_GEOGRAPHIC_CRS,
        "bestAvailable": group.best_available,
        "description": transformer.description,
        "accuracyMeters": transformer.accuracy,
        "definition": transformer.definition,
    }


def _number(value, field: str) -> float:
    if value in (None, "", "N/A"):
        raise ValueError("NCAT response missing numeric {}.".format(field))
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError as error:
        raise ValueError("Invalid NCAT numeric {}: {!r}".format(field, value)) from error


def query_ncat_project_corner(name: str, easting: float, northing: float, transformer) -> dict:
    longitude, latitude = transformer.transform(easting, northing)
    url = ncat_transform_url(
        latitude=latitude,
        longitude=longitude,
        input_datum="nad83(2011)",
        output_datum="nad83(1986)",
        utm_zone=15,
    )
    response = _request_json(url)
    source_datum = str(response.get("srcDatum", "")).upper()
    destination_datum = str(response.get("destDatum", "")).upper()
    if "2011" not in source_datum:
        raise ValueError("NCAT did not use NAD83(2011) input: {!r}".format(source_datum))
    if "1986" not in destination_datum:
        raise ValueError("NCAT did not return NAD83(1986): {!r}".format(destination_datum))
    if "15" not in str(response.get("utmZone", "")):
        raise ValueError("NCAT did not return UTM zone 15.")
    if str(response.get("nadconVersion", "")) != "5.0":
        raise ValueError("NCAT did not report NADCON 5.0: {!r}".format(response.get("nadconVersion")))
    return {
        "name": name,
        "projectCoordinateEPSG6344": {"easting": easting, "northing": northing},
        "geographicCoordinateNAD832011": {"longitude": longitude, "latitude": latitude},
        "imageCoordinateEPSG26915": {
            "easting": _number(response.get("utmEasting"), "utmEasting"),
            "northing": _number(response.get("utmNorthing"), "utmNorthing"),
        },
        "ncat": {
            "sourceDatum": response.get("srcDatum"),
            "destinationDatum": response.get("destDatum"),
            "nadconVersion": response.get("nadconVersion"),
            "utmZone": response.get("utmZone"),
            "latitudeLocalErrorMeters": response.get("sigLat_m"),
            "longitudeLocalErrorMeters": response.get("sigLon_m"),
            "deltaLatitudeArcSeconds": response.get("deltaLat"),
            "deltaLongitudeArcSeconds": response.get("deltaLon"),
        },
    }


def transform_sample_bbox(
    center_easting: float = DEFAULT_CENTER_EASTING,
    center_northing: float = DEFAULT_CENTER_NORTHING,
    center_label: str = DEFAULT_CENTER_LABEL,
    sample_size_meters: float = SAMPLE_SIZE_METERS,
) -> dict:
    transformer, operation = _verified_project_to_geographic_transform()
    corners = project_sample_corners(center_easting, center_northing, sample_size_meters)
    transformed = [
        query_ncat_project_corner(name, easting, northing, transformer)
        for name, (easting, northing) in corners.items()
    ]
    center_transform = query_ncat_project_corner("CENTER", center_easting, center_northing, transformer)
    all_transforms = transformed + [center_transform]
    eastings = [item["imageCoordinateEPSG26915"]["easting"] for item in transformed]
    northings = [item["imageCoordinateEPSG26915"]["northing"] for item in transformed]
    bbox = [min(eastings), min(northings), max(eastings), max(northings)]
    local_errors = [
        math.hypot(
            _number(item["ncat"]["latitudeLocalErrorMeters"], "sigLat_m"),
            _number(item["ncat"]["longitudeLocalErrorMeters"], "sigLon_m"),
        )
        for item in all_transforms
    ]
    bbox_width = bbox[2] - bbox[0]
    bbox_height = bbox[3] - bbox[1]
    if abs(bbox_width - sample_size_meters) > 1.0 or abs(bbox_height - sample_size_meters) > 1.0:
        raise ValueError("NCAT-transformed sample bbox dimensions are unexpectedly distorted.")
    return {
        "projectCenter": {
            "easting": center_easting,
            "northing": center_northing,
            "crs": PROJECT_CRS,
            "label": center_label,
            "reference": "Locator only; not the approved game world origin or an accuracy control for this image export.",
        },
        "sampleSizeMeters": sample_size_meters,
        "projectBbox": {
            "crs": PROJECT_CRS,
            "xmin": corners["SW"][0],
            "ymin": corners["SW"][1],
            "xmax": corners["NE"][0],
            "ymax": corners["NE"][1],
        },
        "projectToGeographicOperation": operation,
        "corners": transformed,
        "centerImageCoordinate": center_transform["imageCoordinateEPSG26915"],
        "centerNcat": center_transform["ncat"],
        "imageBbox": {
            "crs": IMAGE_CRS,
            "xmin": bbox[0],
            "ymin": bbox[1],
            "xmax": bbox[2],
            "ymax": bbox[3],
        },
        "maximumReportedNcatLatitudeErrorMeters": max(
            _number(item["ncat"]["latitudeLocalErrorMeters"], "sigLat_m") for item in all_transforms
        ),
        "maximumReportedNcatLongitudeErrorMeters": max(
            _number(item["ncat"]["longitudeLocalErrorMeters"], "sigLon_m") for item in all_transforms
        ),
        "maximumReportedNcatHorizontalErrorMeters": max(local_errors),
        "transformedBboxDimensionsMeters": {"width": bbox_width, "height": bbox_height},
    }

def identify_mosaic_catalog_items(point_name: str, point_coordinate: dict) -> dict:
    geometry = {
        "x": point_coordinate["easting"],
        "y": point_coordinate["northing"],
        "spatialReference": {"wkid": 26915},
    }
    params = {
        "geometry": json.dumps(geometry, separators=(",", ":")),
        "geometryType": "esriGeometryPoint",
        "sr": "26915",
        "returnGeometry": "false",
        "returnCatalogItems": "true",
        "maxItemCount": "50",
        "f": "json",
    }
    url = IMAGE_SERVICE_URL + "/identify?" + urlencode(params)
    try:
        response = _request_json(url)
    except Exception as error:
        return {"point": point_name, "querySucceeded": False, "error": str(error), "items": [], "primaryCandidates": []}
    catalog = response.get("catalogItems") or {}
    features = catalog.get("features", []) if isinstance(catalog, dict) else []
    items = [
        {
            "attributes": feature.get("attributes", {}),
            "geometry": feature.get("geometry"),
        }
        for feature in features[:50]
    ]
    primary_candidates = []
    for item in items:
        attributes = item["attributes"]
        try:
            is_primary = int(attributes.get("Category", -1)) == 1
            low_ps = float(attributes.get("LowPS", float("inf")))
            high_ps = float(attributes.get("HighPS", float("inf")))
        except (TypeError, ValueError):
            continue
        if is_primary and low_ps <= EXPECTED_GSD_METERS + 0.001 and high_ps <= EXPECTED_GSD_METERS + 0.001:
            primary_candidates.append(attributes)
    return {
        "point": point_name,
        "querySucceeded": True,
        "catalogItemCount": len(features),
        "fields": catalog.get("fields", []) if isinstance(catalog, dict) else [],
        "items": items,
        "primaryHighResolutionCandidates": primary_candidates,
        "pixelValue": response.get("value"),
        "location": response.get("location"),
    }


def _epsg26915_wkt() -> str:
    try:
        from pyproj import CRS
    except ImportError as error:
        raise RuntimeError("pyproj is required to write the EPSG:26915 projection sidecar.") from error
    return CRS.from_epsg(26915).to_wkt("WKT1_ESRI")


def _write_world_file(image_path: Path, extent: dict, width: int, height: int, projection_wkt: str) -> dict:
    xmin = float(extent["xmin"])
    ymin = float(extent["ymin"])
    xmax = float(extent["xmax"])
    ymax = float(extent["ymax"])
    pixel_x = (xmax - xmin) / width
    pixel_y = (ymax - ymin) / height
    values = [
        pixel_x,
        0.0,
        0.0,
        -pixel_y,
        xmin + pixel_x / 2.0,
        ymax - pixel_y / 2.0,
    ]
    world_file = image_path.with_suffix(".jgw")
    world_file.write_text("".join("{:.12f}\n".format(value) for value in values), encoding="ascii")
    projection_file = image_path.with_suffix(".prj")
    projection_file.write_text(projection_wkt + "\n", encoding="utf-8")
    return {
        "worldFile": world_file.name,
        "projectionFile": projection_file.name,
        "pixelSizeMeters": {"x": pixel_x, "y": pixel_y},
        "worldFileValues": values,
        "spatialReference": IMAGE_CRS,
    }

def export_image_sample(bbox_result: dict, output_dir: Path, sample_name: str = DEFAULT_SAMPLE_NAME) -> dict:
    metadata_url = IMAGE_SERVICE_URL + "?f=pjson"
    service_metadata = _request_json(metadata_url)
    service_sr = service_metadata.get("spatialReference", {})
    service_wkid = service_sr.get("latestWkid", service_sr.get("wkid"))
    if str(service_wkid) not in ("26915", "102384"):
        raise ValueError("Unexpected MSDIS ImageServer spatial reference: {}".format(service_sr))
    max_width = int(service_metadata.get("maxImageWidth") or 4096)
    max_height = int(service_metadata.get("maxImageHeight") or 4096)
    pixel_size_x = abs(float(service_metadata.get("pixelSizeX") or EXPECTED_GSD_METERS))
    pixel_size_y = abs(float(service_metadata.get("pixelSizeY") or EXPECTED_GSD_METERS))
    if not (0 < pixel_size_x <= 1 and 0 < pixel_size_y <= 1):
        raise ValueError("Unexpected ImageServer pixel size.")
    if abs(pixel_size_x - EXPECTED_GSD_METERS) > 0.02 or abs(pixel_size_y - EXPECTED_GSD_METERS) > 0.02:
        raise ValueError("ImageServer source GSD differs materially from the documented 0.15 m pixel size.")
    bbox = bbox_result["imageBbox"]
    width_m = bbox["xmax"] - bbox["xmin"]
    height_m = bbox["ymax"] - bbox["ymin"]
    desired_pixels = int(math.ceil(max(width_m / EXPECTED_GSD_METERS, height_m / EXPECTED_GSD_METERS)))
    image_width = min(desired_pixels, max_width, max_height)
    image_height = image_width
    if image_width < 512:
        raise ValueError("ImageServer maximum dimensions are too small for the planned QA sample.")
    identify_points = {
        item["name"]: item["imageCoordinateEPSG26915"]
        for item in bbox_result["corners"]
    }
    identify_points["CENTER"] = bbox_result["centerImageCoordinate"]
    mosaic_coverage_checks = [
        identify_mosaic_catalog_items(name, coordinate)
        for name, coordinate in identify_points.items()
    ]
    uncovered_points = [
        check["point"] for check in mosaic_coverage_checks
        if not check["querySucceeded"] or not check["primaryHighResolutionCandidates"]
    ]
    center_check = next(check for check in mosaic_coverage_checks if check["point"] == "CENTER")
    center_has_primary = center_check["querySucceeded"] and bool(center_check["primaryHighResolutionCandidates"])
    if not center_has_primary:
        return {
            "imageService": IMAGE_SERVICE_URL,
            "serviceSpatialReference": service_sr,
            "servicePixelSizeMeters": {"x": pixel_size_x, "y": pixel_size_y},
            "mosaicCatalogCoverageChecks": mosaic_coverage_checks,
            "coverageStatus": "unavailable",
            "uncoveredPoints": uncovered_points,
            "imageExportSucceeded": False,
            "failureReason": "No 15 cm primary imagery catalog item identified at the sample center; image export was not attempted.",
            "exportRequest": None,
            "image": None,
            "license": "CC BY 4.0; attribute Missouri Spatial Data Information Service (MSDIS).",
        }
    coverage_status = "partial" if uncovered_points else "full"
    params = {
        "bbox": "{},{},{},{}".format(bbox["xmin"], bbox["ymin"], bbox["xmax"], bbox["ymax"]),
        "bboxSR": "26915",
        "imageSR": "26915",
        "size": "{},{}".format(image_width, image_height),
        "format": "jpg",
        "pixelType": "U8",
        "interpolation": "RSP_BilinearInterpolation",
        "compressionQuality": "95",
        "f": "json",
    }
    export_url = IMAGE_SERVICE_URL + "/exportImage?" + urlencode(params)
    export_metadata = _request_json(export_url)
    returned_pixel_size = export_metadata.get("pixelSize") or {}
    if returned_pixel_size:
        if float(returned_pixel_size.get("x", 0)) > 0.20 or float(returned_pixel_size.get("y", 0)) > 0.20:
            raise ValueError("Returned image pixel size is coarser than the 0.20 m QA limit.")
    href = export_metadata.get("href") or export_metadata.get("url") or export_metadata.get("imageUrl")
    if href:
        image_url = urljoin(IMAGE_SERVICE_URL + "/", href)
        image_bytes, content_type = _download_bytes(image_url)
    else:
        direct_params = dict(params)
        direct_params["f"] = "image"
        image_url = IMAGE_SERVICE_URL + "/exportImage?" + urlencode(direct_params)
        image_bytes, content_type = _download_bytes(image_url)
    if not image_bytes.startswith(b"\xff\xd8\xff"):
        raise ValueError("MSDIS export did not return an RGB JPEG image (Content-Type={!r}).".format(content_type))
    output_dir.mkdir(parents=True, exist_ok=True)
    image_path = output_dir / "msdis-{}-qa-sample.jpg".format(sample_name)
    image_path.write_bytes(image_bytes)
    returned_extent = export_metadata.get("extent") or {
        "xmin": bbox["xmin"], "ymin": bbox["ymin"], "xmax": bbox["xmax"], "ymax": bbox["ymax"]
    }
    returned_width = int(export_metadata.get("width") or image_width)
    returned_height = int(export_metadata.get("height") or image_height)
    returned_sr = returned_extent.get("spatialReference") or export_metadata.get("spatialReference") or {}
    returned_wkid = returned_sr.get("latestWkid", returned_sr.get("wkid"))
    if str(returned_wkid) not in ("26915", "102384"):
        raise ValueError("ImageServer returned an unexpected export spatial reference: {}".format(returned_sr))
    georeferencing = _write_world_file(
        image_path, returned_extent, returned_width, returned_height, _epsg26915_wkt()
    )
    if georeferencing["pixelSizeMeters"]["x"] > 0.20 or georeferencing["pixelSizeMeters"]["y"] > 0.20:
        raise ValueError("Returned JPEG georeferencing is coarser than the 0.20 m QA limit.")
    summary = {
        "imageService": IMAGE_SERVICE_URL,
        "serviceSpatialReference": service_sr,
        "servicePixelSizeMeters": {"x": pixel_size_x, "y": pixel_size_y},
        "mosaicCatalogCoverageChecks": mosaic_coverage_checks,
        "coverageStatus": coverage_status,
        "uncoveredPoints": uncovered_points,
        "imageExportSucceeded": True,
        "serviceMosaicDefaults": {
            "defaultMosaicMethod": service_metadata.get("defaultMosaicMethod"),
            "mosaicOperator": service_metadata.get("mosaicOperator"),
        },
        "serviceMaximumDimensions": {"width": max_width, "height": max_height},
        "exportRequest": params,
        "returnedMetadata": {
            "width": returned_width,
            "height": returned_height,
            "extent": returned_extent,
            "pixelSize": georeferencing["pixelSizeMeters"],
            "spatialReference": returned_sr,
            "bandCount": 3,
            "sourceBandCount": service_metadata.get("bandCount"),
            "sourceBandCombination": "RGBN (seamline metadata)",
            "exportBands": "RGB only; NIR omitted from JPEG visual QA export",
        },
        "image": {
            "fileName": image_path.name,
            "bytes": len(image_bytes),
            "sha256": hashlib.sha256(image_bytes).hexdigest(),
            "contentType": content_type,
            "georeferencing": georeferencing,
        },
        "license": "CC BY 4.0; attribute Missouri Spatial Data Information Service (MSDIS).",
    }
    return summary


def run_export(
    output_dir: Path,
    center_easting: float = DEFAULT_CENTER_EASTING,
    center_northing: float = DEFAULT_CENTER_NORTHING,
    center_label: str = DEFAULT_CENTER_LABEL,
    sample_size_meters: float = SAMPLE_SIZE_METERS,
    sample_name: str = DEFAULT_SAMPLE_NAME,
) -> dict:
    bbox_result = transform_sample_bbox(
        center_easting, center_northing, center_label, sample_size_meters
    )
    image_result = export_image_sample(bbox_result, output_dir, sample_name)
    report = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "MSDIS Missouri Statewide Aerial Imagery Collection",
        "sampleName": sample_name,
        "archDowntownAcquisitionDate": "2024-02-23",
        "sampleAcquisitionDate": "2024-02-23" if sample_name in ("arch", "courthouse") else None,
        "sampleAcquisitionDateNote": (
            "Confirmed by MSDIS seamline metadata for the Arch/downtown AOI."
            if sample_name in ("arch", "courthouse")
            else "Not established for this NGS control sample; the Arch/downtown seamline date must not be generalized."
        ),
        "sourceAccuracyContext": {
            "statewideNssdaAccuracy95Meters": 0.5390397769722253,
            "checkpointCount": 60,
            "scope": "Missouri statewide orthophoto accuracy; not a local sample accuracy estimate.",
            "note": "The 0.539 m NSSDA value is statewide context, not a downtown-local or NGS-mark-specific accuracy guarantee; it does not apply to the Illinois sample. See research/results/missouri-2023-2024-imagery-qa-source.json.",
        },
        "coordinateTransformation": bbox_result,
        "export": image_result,
        "interpretation": [
            "The {} m square is centered on {}; this is a reproducible QA locator, not the approved game world origin.".format(sample_size_meters, center_label),
            "The image is a QA visual reference, not a survey control dataset or a source of 3D heights.",
            "The ImageServer high-resolution primary imagery catalog was checked at all four sample corners and the center. A JPEG is exported only when the sample center has confirmed 15 cm primary imagery; missing corner coverage is recorded as partial coverage.",
            "The source imagery is RGBN; the JPEG deliberately preserves RGB only and does not mislabel NIR as alpha.",
            "The RGB JPEG, world file, projection file, and this report are temporary CI artifacts and must not be committed as source assets.",
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "msdis-{}-qa-sample.json".format(sample_name)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "report": str(report_path),
        "image": image_result.get("image"),
        "coverageStatus": image_result.get("coverageStatus"),
        "bboxEPSG26915": bbox_result["imageBbox"],
        "ncatErrorMeters": {
            "latitude": bbox_result["maximumReportedNcatLatitudeErrorMeters"],
            "longitude": bbox_result["maximumReportedNcatLongitudeErrorMeters"],
            "horizontal": bbox_result["maximumReportedNcatHorizontalErrorMeters"],
        },
    }, indent=2))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/msdis-arch-qa"))
    parser.add_argument("--sample-name", default=DEFAULT_SAMPLE_NAME)
    parser.add_argument("--center-east", type=float, default=DEFAULT_CENTER_EASTING)
    parser.add_argument("--center-north", type=float, default=DEFAULT_CENTER_NORTHING)
    parser.add_argument("--center-label", default=DEFAULT_CENTER_LABEL)
    parser.add_argument("--sample-size", type=float, default=SAMPLE_SIZE_METERS)
    args = parser.parse_args()
    sample_name = re.sub(r"[^a-z0-9-]+", "-", args.sample_name.lower()).strip("-")
    if not sample_name:
        parser.error("--sample-name must contain at least one alphanumeric character.")
    run_export(
        args.output_dir,
        args.center_east,
        args.center_north,
        args.center_label,
        args.sample_size,
        sample_name,
    )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
