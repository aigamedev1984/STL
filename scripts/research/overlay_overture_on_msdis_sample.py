#!/usr/bin/env python3
"""Create a temporary Overture footprint overlay on the downtown MSDIS orthophoto sample."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def geometry_from_payload(payload):
    if not payload:
        return None
    from shapely import from_wkb
    from shapely.geometry import shape

    geometry_format = payload.get("format")
    data = payload.get("data")
    if geometry_format == "geojson":
        return shape(data)
    if geometry_format == "wkb_hex":
        return from_wkb(bytes.fromhex(data))
    raise ValueError("Unsupported serialized geometry format: {!r}".format(geometry_format))


def world_to_pixel(x: float, y: float, world_values: list[float]) -> tuple[float, float]:
    a, d, b, e, c, f = world_values
    determinant = a * e - b * d
    if determinant == 0:
        raise ValueError("World file affine transform is singular.")
    delta_x = x - c
    delta_y = y - f
    column = (e * delta_x - b * delta_y) / determinant
    row = (-d * delta_x + a * delta_y) / determinant
    return column, row


def iter_polygons(geometry):
    if geometry is None or geometry.is_empty:
        return
    if geometry.geom_type == "Polygon":
        yield geometry
    elif geometry.geom_type in ("MultiPolygon", "GeometryCollection"):
        for child in geometry.geoms:
            yield from iter_polygons(child)


def draw_ring(draw, coordinates, world_values, width, height, color, line_width):
    points = []
    for x, y in coordinates:
        column, row = world_to_pixel(x, y, world_values)
        px = max(0, min(width - 1, int(round(column))))
        py = max(0, min(height - 1, int(round(row))))
        points.append((px, py))
    if len(points) >= 2:
        draw.line(points, fill=color, width=line_width, joint="curve")


def draw_geometry(draw, geometry, world_values, width, height, color, line_width=2):
    polygon_count = 0
    for polygon in iter_polygons(geometry):
        draw_ring(draw, polygon.exterior.coords, world_values, width, height, color, line_width)
        for interior in polygon.interiors:
            draw_ring(draw, interior.coords, world_values, width, height, color, line_width)
        polygon_count += 1
    return polygon_count


def _numeric(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def build_overlay(overture_path: Path, sample_path: Path, output_path: Path) -> dict:
    try:
        from PIL import Image, ImageDraw
        from pyproj import CRS
        from pyproj.transformer import TransformerGroup
        from shapely import make_valid
        from shapely.geometry import box
        from shapely.ops import transform as transform_geometry
    except ImportError as error:
        raise RuntimeError("Install requirements-research-overlay.txt before creating the overlay.") from error

    overture = json.loads(overture_path.read_text(encoding="utf-8"))
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    feature_audit = overture["aoiResults"]["building"]["featureAudit"]
    export = sample["export"]
    image_info = export["image"]
    image_path = sample_path.parent / image_info["fileName"]
    world_path = sample_path.parent / image_info["georeferencing"]["worldFile"]
    projection_path = sample_path.parent / image_info["georeferencing"]["projectionFile"]

    image = Image.open(image_path).convert("RGB")
    width, height = image.size
    world_values = [float(value) for value in world_path.read_text(encoding="ascii").splitlines()]
    if len(world_values) != 6:
        raise ValueError("World file must contain six affine coefficients.")
    image_crs = CRS.from_wkt(projection_path.read_text(encoding="utf-8"))
    image_epsg = image_crs.to_epsg()
    if image_epsg != 26915:
        raise ValueError("Expected EPSG:26915 image projection, received {!r}.".format(image_epsg))

    extent = export["returnedMetadata"]["extent"]
    sample_bounds = (
        float(extent["xmin"]),
        float(extent["ymin"]),
        float(extent["xmax"]),
        float(extent["ymax"]),
    )
    sample_polygon = box(*sample_bounds)

    # Overture/OSM coordinates are WGS84. This transformation is for qualitative
    # overlay only; it is not a sub-metre validation operation.
    group = TransformerGroup(CRS.from_epsg(4326), image_crs, always_xy=True)
    if not group.transformers:
        raise RuntimeError("No WGS84-to-image-CRS transformation is available.")
    usable = [item for item in group.transformers if item.accuracy >= 0]
    transformer = min(usable, key=lambda item: item.accuracy) if usable else group.transformers[0]

    draw = ImageDraw.Draw(image)
    counts = {
        "featuresInOvertureAudit": len(feature_audit),
        "featuresWithoutGeometry": 0,
        "featuresInvalidRepaired": 0,
        "featuresIntersectingSample": 0,
        "featuresDrawn": 0,
        "lowRiseCandidatesDrawn": 0,
        "polygonPartsDrawn": 0,
        "unsupportedGeometry": 0,
    }
    geometry_formats = {}
    source_datasets = {}
    errors = []

    for feature in feature_audit:
        payload = feature.get("geometry")
        if not payload:
            counts["featuresWithoutGeometry"] += 1
            continue
        geometry_format = payload.get("format", "unknown")
        geometry_formats[geometry_format] = geometry_formats.get(geometry_format, 0) + 1
        try:
            geometry = geometry_from_payload(payload)
            if geometry is None or geometry.is_empty:
                counts["featuresWithoutGeometry"] += 1
                continue
            if not geometry.is_valid:
                geometry = make_valid(geometry)
                counts["featuresInvalidRepaired"] += 1
            projected = transform_geometry(transformer.transform, geometry)
            if projected.is_empty or not projected.intersects(sample_polygon):
                continue
            clipped = projected.intersection(sample_polygon)
            if clipped.is_empty:
                continue
            counts["featuresIntersectingSample"] += 1
            height_m = _numeric(feature.get("heightMeters"))
            floors = _numeric(feature.get("numFloors"))
            if height_m is not None and floors is not None:
                low_rise = 2.5 <= height_m <= 20.0 and floors <= 5.0
            elif height_m is not None:
                low_rise = 2.5 <= height_m <= 20.0
            else:
                low_rise = floors is not None and 1.0 <= floors <= 5.0
            color = (255, 224, 0) if low_rise else (0, 220, 255)
            polygons = draw_geometry(draw, clipped, world_values, width, height, color, line_width=2)
            if polygons:
                counts["featuresDrawn"] += 1
                counts["polygonPartsDrawn"] += polygons
                if low_rise:
                    counts["lowRiseCandidatesDrawn"] += 1
            for source in feature.get("sources") or []:
                dataset = source.get("dataset") if isinstance(source, dict) else None
                if dataset:
                    source_datasets[dataset] = source_datasets.get(dataset, 0) + 1
        except Exception as error:
            counts["unsupportedGeometry"] += 1
            if len(errors) < 20:
                errors.append({"featureId": feature.get("id"), "error": str(error)})

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="PNG", optimize=True)
    image_bytes = output_path.read_bytes()
    report = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "input": {
            "overtureRelease": overture.get("release"),
            "overtureSchemaVersion": overture.get("schemaVersion"),
            "overtureBuildingFeatureCount": overture.get("aoiResults", {}).get("building", {}).get("featureCount"),
            "overtureBuildingPartFeatureCount": overture.get("aoiResults", {}).get("building_part", {}).get("featureCount"),
            "overtureFile": str(overture_path),
            "sampleName": sample.get("sampleName"),
            "sampleFile": str(sample_path),
            "imageFile": image_info["fileName"],
            "worldFile": world_path.name,
            "projectionFile": projection_path.name,
        },
        "sample": {
            "crs": "EPSG:26915",
            "extent": sample_bounds,
            "widthPixels": width,
            "heightPixels": height,
            "pixelSizeMeters": image_info["georeferencing"]["pixelSizeMeters"],
        },
        "geometryTransformation": {
            "sourceCrs": "EPSG:4326",
            "targetCrs": "EPSG:26915",
            "bestAvailableOperation": group.best_available,
            "operationDescription": transformer.description,
            "operationAccuracyMeters": transformer.accuracy,
            "operationDefinition": transformer.definition,
            "interpretation": "WGS84-to-NAD83(1986) transformation is used only for qualitative overlay; it does not support sub-metre positional accuracy claims.",
        },
        "counts": counts,
        "geometryFormats": geometry_formats,
        "sourceDatasetFeatureCounts": source_datasets,
        "overlayLegend": {
            "yellow": "Candidate low-rise parent footprints (height 2.5–20 m and <= 5 floors when both values exist; otherwise the available value is used)",
            "cyan": "Other parent building footprints",
            "lineWidthPixels": 2,
        },
        "output": {
            "fileName": output_path.name,
            "bytes": len(image_bytes),
            "sha256": hashlib.sha256(image_bytes).hexdigest(),
            "format": "PNG",
        },
        "errors": errors,
        "limitations": [
            "This is a qualitative visual overlay, not a positional accuracy assessment or numeric footprint-offset measurement.",
            "The WGS84-to-EPSG:26915 operation may be less accurate than the imagery; Overture/OSM source geometry has its own unknown horizontal accuracy.",
            "Orthophoto roof edges can be displaced from ground-level building footprints by building height and image acquisition geometry.",
            "The overlay and Overture geometry are temporary research artifacts; ODbL attribution/share-alike obligations must be reviewed before redistribution.",
        ],
    }
    report_path = output_path.with_suffix(".json")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(report_path), "output": report["output"], "counts": counts,
                      "transformAccuracyMeters": transformer.accuracy, "bestAvailable": group.best_available}, indent=2))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overture-json", type=Path, required=True)
    parser.add_argument("--sample-json", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build_overlay(args.overture_json, args.sample_json, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
