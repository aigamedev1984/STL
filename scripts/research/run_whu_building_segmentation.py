#!/usr/bin/env python3
"""Run pinned open-source building segmentation on the local MSDIS aerial chip.

This is research-only candidate generation. The model output is never accepted
as production geometry without independent imagery, topology, and source QA.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

MODEL_REPO = "giswqs/whu-building-unetplusplus-efficientnet-b4"
MODEL_REVISION = "09df9efd323bbd3d56b98b4857129eb9b5baa2d3"
MODEL_LICENSE = "Apache-2.0"
TRAINING_DATASET = "giswqs/WHU-Building-Dataset"
TRAINING_DATASET_LICENSE = "CC BY 4.0"
IMAGERY_ATTRIBUTION = "Missouri Spatial Data Information Service (MSDIS), 2023/2024 6-inch statewide aerial imagery"
IMAGERY_LICENSE = "CC BY 4.0"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_projected_geotiff(
    image_png: Path,
    audit_json: Path,
    output_tif: Path,
    resolution_m: float = 0.3,
) -> dict[str, Any]:
    import numpy as np
    import rasterio
    from PIL import Image
    from pyproj import Transformer
    from rasterio.transform import from_bounds, from_origin
    from rasterio.warp import Resampling, reproject

    report = json.loads(audit_json.read_text(encoding="utf-8"))
    longitude = float(report["query"]["longitude"])
    latitude = float(report["query"]["latitude"])
    half_width_m = float(report["imagery"]["halfWidthMeters"])
    lat_delta = half_width_m / 110_500.0
    lon_delta = half_width_m / (110_500.0 * math.cos(math.radians(latitude)))
    west, south, east, north = (
        longitude - lon_delta,
        latitude - lat_delta,
        longitude + lon_delta,
        latitude + lat_delta,
    )

    rgb = np.asarray(Image.open(image_png).convert("RGB"), dtype=np.uint8)
    height, width, _ = rgb.shape
    src_transform = from_bounds(west, south, east, north, width, height)

    transformer = Transformer.from_crs(4326, 26915, always_xy=True, allow_ballpark=False)
    left, bottom = transformer.transform(west, south)
    right, top = transformer.transform(east, north)
    output_width = int(math.ceil((right - left) / resolution_m))
    output_height = int(math.ceil((top - bottom) / resolution_m))
    dst_transform = from_origin(left, top, resolution_m, resolution_m)

    output_tif.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        output_tif,
        "w",
        driver="GTiff",
        width=output_width,
        height=output_height,
        count=3,
        dtype="uint8",
        crs="EPSG:26915",
        transform=dst_transform,
        compress="deflate",
        predictor=2,
        tiled=True,
    ) as destination:
        for band in range(3):
            reproject(
                source=rgb[:, :, band],
                destination=rasterio.band(destination, band + 1),
                src_transform=src_transform,
                src_crs="EPSG:4326",
                dst_transform=dst_transform,
                dst_crs="EPSG:26915",
                resampling=Resampling.bilinear,
            )

    return {
        "crs": "EPSG:26915",
        "resolution_m": resolution_m,
        "width": output_width,
        "height": output_height,
        "bounds_m": [left, bottom, right, top],
        "source_bounds_wgs84": [west, south, east, north],
        "image_png_sha256": sha256(image_png),
        "audit_json_sha256": sha256(audit_json),
        "geotiff_sha256": sha256(output_tif),
        "geotiff_bytes": output_tif.stat().st_size,
    }


def run_pinned_model(
    input_tif: Path,
    mask_tif: Path,
    probability_tif: Path,
) -> dict[str, Any]:
    """Run the pinned SMP checkpoint with GeoAI-compatible tiled preprocessing."""
    import os
    import numpy as np
    import rasterio
    import torch
    import segmentation_models_pytorch as smp
    from huggingface_hub import hf_hub_download

    model_path = Path(hf_hub_download(
        repo_id=MODEL_REPO, filename="model.pth", revision=MODEL_REVISION
    ))
    config_path = Path(hf_hub_download(
        repo_id=MODEL_REPO, filename="config.json", revision=MODEL_REVISION
    ))
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if (
        config.get("encoder_name") != "efficientnet-b4"
        or config.get("architecture") != "unetplusplus"
        or config.get("num_channels") != 3
        or config.get("num_classes") != 2
    ):
        raise RuntimeError("Pinned WHU model configuration differs from the expected architecture.")

    torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
    model = smp.UnetPlusPlus(
        encoder_name=config["encoder_name"],
        encoder_weights=None,
        in_channels=config["num_channels"],
        classes=config["num_classes"],
    )
    checkpoint = torch.load(model_path, map_location="cpu", weights_only=True)
    if isinstance(checkpoint, dict):
        for key in ("state_dict", "model_state_dict", "model"):
            if key in checkpoint:
                checkpoint = checkpoint[key]
                break
    if any(key.startswith("module.") for key in checkpoint):
        checkpoint = {key.removeprefix("module."): value for key, value in checkpoint.items()}
    model.load_state_dict(checkpoint, strict=True)
    model.eval()

    window_size = 512
    overlap = 256
    stride = window_size - overlap
    mask_tif.parent.mkdir(parents=True, exist_ok=True)
    probability_tif.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(input_tif) as source:
        if source.count < 3:
            raise RuntimeError("Aerial input must contain three RGB bands.")
        height, width = source.height, source.width
        profile = source.profile.copy()
        probability_sums = np.zeros((2, height, width), dtype=np.float32)
        weight_sums = np.zeros((height, width), dtype=np.float32)
        n_rows = max(1, int(math.ceil((height - overlap) / stride)))
        n_cols = max(1, int(math.ceil((width - overlap) / stride)))

        with torch.inference_mode():
            for row_index in range(n_rows):
                top = row_index * stride
                bottom = min(top + window_size, height)
                for col_index in range(n_cols):
                    left = col_index * stride
                    right = min(left + window_size, width)
                    tile = source.read(
                        (1, 2, 3), window=((top, bottom), (left, right))
                    )
                    tile_height, tile_width = tile.shape[1:]
                    if tile_height < window_size or tile_width < window_size:
                        padded = np.zeros(
                            (3, window_size, window_size), dtype=np.float32
                        )
                        padded[:, :tile_height, :tile_width] = (
                            tile.astype(np.float32) / 255.0
                        )
                        tensor = padded
                    else:
                        tensor = tile.astype(np.float32) / 255.0

                    logits = model(torch.from_numpy(tensor[None, ...]))
                    probabilities = torch.softmax(logits, dim=1)[0].cpu().numpy()
                    probabilities = probabilities[:, :tile_height, :tile_width]

                    # Match GeoAI's overlap-edge weighting and legacy /255 scaling.
                    y_grid, x_grid = np.mgrid[0:tile_height, 0:tile_width]
                    full = np.full(
                        (tile_height, tile_width), overlap / 2.0, dtype=np.float32
                    )
                    dist_left = x_grid.astype(np.float32) if left > 0 else full
                    dist_right = (
                        (tile_width - x_grid - 1).astype(np.float32)
                        if right < width else full
                    )
                    dist_top = y_grid.astype(np.float32) if top > 0 else full
                    dist_bottom = (
                        (tile_height - y_grid - 1).astype(np.float32)
                        if bottom < height else full
                    )
                    edge_distance = np.minimum.reduce(
                        [dist_left, dist_right, dist_top, dist_bottom]
                    )
                    edge_distance = np.minimum(edge_distance, overlap / 2.0)
                    weights = np.maximum(
                        edge_distance / (overlap / 2.0), 0.1
                    ).astype(np.float32)

                    region = np.s_[top:bottom, left:right]
                    probability_sums[:, region[0], region[1]] += (
                        probabilities * weights[None, ...]
                    )
                    weight_sums[region] += weights

    if np.any(weight_sums <= 0):
        raise RuntimeError("Sliding-window inference left uncovered image pixels.")
    normalized_probabilities = probability_sums / weight_sums[None, ...]
    building = normalized_probabilities[1]
    mask = (building >= 0.5).astype(np.uint8)

    profile.update(count=1, dtype="uint8", compress="deflate", predictor=2, nodata=None)
    with rasterio.open(mask_tif, "w", **profile) as destination:
        destination.write(mask, 1)

    probability_profile = profile.copy()
    probability_profile.update(count=2, dtype="float32", nodata=None, predictor=3)
    with rasterio.open(probability_tif, "w", **probability_profile) as destination:
        destination.write(normalized_probabilities.astype(np.float32))

    return {
        "model_repo": MODEL_REPO,
        "model_revision": MODEL_REVISION,
        "model_license": MODEL_LICENSE,
        "training_dataset": TRAINING_DATASET,
        "training_dataset_license": TRAINING_DATASET_LICENSE,
        "inference_backend": "PyTorch + segmentation-models-pytorch + timm",
        "torch_version": torch.__version__,
        "model_file_sha256": sha256(model_path),
        "config_file_sha256": sha256(config_path),
        "mask_sha256": sha256(mask_tif),
        "probability_sha256": sha256(probability_tif),
        "threshold": 0.5,
        "window_size": window_size,
        "overlap": overlap,
        "device": "cpu",
        "normalization": "legacy RGB scaling by 255, matching model inference contract",
        "overlap_blending": "edge-distance weighted probability average",
    }


def vectorize_predictions(
    mask_tif: Path,
    probability_tif: Path,
    output_geojson: Path,
    min_area_m2: float = 20.0,
) -> dict[str, Any]:
    import numpy as np
    import rasterio
    from pyproj import Transformer
    from rasterio.features import geometry_mask, shapes
    from shapely.geometry import shape, mapping
    from shapely import transform as shapely_transform

    with rasterio.open(mask_tif) as mask_ds:
        mask = mask_ds.read(1)
        mask_transform = mask_ds.transform
        crs = mask_ds.crs
        mask_meta = mask_ds.meta.copy()
    if crs is None or crs.to_epsg() != 26915:
        raise RuntimeError("Segmentation mask must preserve EPSG:26915 georeferencing.")

    with rasterio.open(probability_tif) as prob_ds:
        if (
            prob_ds.crs != crs
            or prob_ds.width != mask_meta["width"]
            or prob_ds.height != mask_meta["height"]
            or prob_ds.transform != mask_transform
            or prob_ds.count < 2
        ):
            raise RuntimeError("Probability raster must align exactly with the segmentation mask.")
        probabilities = prob_ds.read(2)

    transformer = Transformer.from_crs(26915, 4326, always_xy=True, allow_ballpark=False)
    features = []
    for geometry_json, value in shapes(mask.astype("uint8"), mask=(mask == 1), transform=mask_transform):
        if int(value) != 1:
            continue
        geometry = shape(geometry_json)
        area = float(geometry.area)
        if area < min_area_m2:
            continue
        inside = geometry_mask(
            [mapping(geometry)],
            out_shape=probabilities.shape,
            transform=mask_transform,
            invert=True,
        )
        mean_probability = float(np.mean(probabilities[inside])) if np.any(inside) else None
        centroid = geometry.centroid
        centroid_lon, centroid_lat = transformer.transform(centroid.x, centroid.y)
        geographic = shapely_transform(geometry, transformer.transform, interleaved=False)
        features.append({
            "type": "Feature",
            "id": "whu-segmentation:" + str(len(features)),
            "geometry": mapping(geographic),
            "properties": {
                "area_m2": area,
                "centroid_lon": centroid_lon,
                "centroid_lat": centroid_lat,
                "centroid_easting_26915": centroid.x,
                "centroid_northing_26915": centroid.y,
                "mean_building_probability": mean_probability,
                "model_repo": MODEL_REPO,
                "model_revision": MODEL_REVISION,
                "source_imagery": "MSDIS Missouri 2023/2024 6-inch",
                "source_imagery_license": IMAGERY_LICENSE,
                "source_imagery_attribution": IMAGERY_ATTRIBUTION,
                "status": "research-candidate-not-approved-runtime-geometry",
            },
        })

    output_geojson.parent.mkdir(parents=True, exist_ok=True)
    collection = {"type": "FeatureCollection", "features": features}
    output_geojson.write_text(json.dumps(collection, separators=(",", ":")) + "\n", encoding="utf-8")
    areas = [feature["properties"]["area_m2"] for feature in features]
    probabilities_mean = [
        feature["properties"]["mean_building_probability"]
        for feature in features
        if feature["properties"]["mean_building_probability"] is not None
    ]
    candidates = [
        {
            "id": feature["id"],
            "area_m2": feature["properties"]["area_m2"],
            "mean_building_probability": feature["properties"]["mean_building_probability"],
            "centroid_lon": feature["properties"]["centroid_lon"],
            "centroid_lat": feature["properties"]["centroid_lat"],
        }
        for feature in features
    ]
    return {
        "feature_count": len(features),
        "candidates": candidates,
        "coordinate_transform_accuracy_m": transformer.accuracy,
        "minimum_area_m2": min_area_m2,
        "area_m2": {
            "min": min(areas, default=0),
            "median": float(np.median(areas)) if areas else 0,
            "max": max(areas, default=0),
        },
        "mean_probability": float(np.mean(probabilities_mean)) if probabilities_mean else None,
        "geojson_sha256": sha256(output_geojson),
    }



def compare_with_fema_candidates(
    geojson_path: Path,
    audit_json: Path,
) -> dict[str, Any]:
    """Correlate image-derived roof masks with nearby FEMA/ORNL source polygons."""
    from pyproj import Transformer
    from shapely.geometry import Point, shape
    from shapely import transform as shapely_transform

    audit = json.loads(audit_json.read_text(encoding="utf-8"))
    query = audit.get("query") or {}
    address_lon = float(query["longitude"])
    address_lat = float(query["latitude"])
    to_projected = Transformer.from_crs(
        4326, 26915, always_xy=True, allow_ballpark=False
    )
    address_x, address_y = to_projected.transform(address_lon, address_lat)
    address_point = Point(address_x, address_y)

    fema_features = []
    nearest_fema_to_address = []
    for feature in (audit.get("result") or {}).get("features") or []:
        geometry_json = feature.get("geometry")
        if not geometry_json:
            continue
        geometry = shape(geometry_json)
        if geometry.is_empty or not geometry.is_valid:
            continue
        projected = shapely_transform(geometry, to_projected.transform, interleaved=False)
        if projected.is_empty or not projected.is_valid:
            continue
        attributes = feature.get("attributes") or {}
        fema_features.append((projected, attributes))
        nearest_fema_to_address.append({
            "uuid": attributes.get("UUID"),
            "source": attributes.get("SOURCE"),
            "occupancy": attributes.get("OCC_CLS"),
            "primary_occupancy": attributes.get("PRIM_OCC"),
            "validation_method": attributes.get("VAL_METHOD"),
            "imagery_date": attributes.get("IMAGE_DATE"),
            "area_m2": float(projected.area),
            "distance_to_address_point_m": float(projected.distance(address_point)),
        })
    nearest_fema_to_address.sort(key=lambda item: item["distance_to_address_point_m"])

    collection = json.loads(geojson_path.read_text(encoding="utf-8"))
    comparisons = []
    for feature in collection.get("features") or []:
        geometry = shape(feature["geometry"])
        projected = shapely_transform(geometry, to_projected.transform, interleaved=False)
        best_iou = 0.0
        best_iou_attributes = {}
        nearest_distance = float("inf")
        nearest_attributes = {}
        for fema_geometry, attributes in fema_features:
            distance = float(projected.distance(fema_geometry))
            if distance < nearest_distance:
                nearest_distance = distance
                nearest_attributes = attributes
            intersection_area = float(projected.intersection(fema_geometry).area)
            if intersection_area > 0:
                union_area = float(projected.union(fema_geometry).area)
                iou = intersection_area / union_area if union_area > 0 else 0.0
                if iou > best_iou:
                    best_iou = iou
                    best_iou_attributes = attributes

        props = feature.setdefault("properties", {})
        props["distance_to_address_point_m"] = float(projected.distance(address_point))
        props["nearest_fema_uuid"] = nearest_attributes.get("UUID")
        props["nearest_fema_distance_m"] = (
            nearest_distance if math.isfinite(nearest_distance) else None
        )
        props["nearest_fema_source"] = nearest_attributes.get("SOURCE")
        props["nearest_fema_validation_method"] = nearest_attributes.get("VAL_METHOD")
        props["nearest_fema_imagery_date"] = nearest_attributes.get("IMAGE_DATE")
        props["best_fema_iou"] = best_iou
        props["best_iou_fema_uuid"] = best_iou_attributes.get("UUID")
        comparisons.append({
            "id": feature.get("id"),
            "area_m2": props.get("area_m2"),
            "distance_to_address_point_m": props["distance_to_address_point_m"],
            "nearest_fema_uuid": props["nearest_fema_uuid"],
            "nearest_fema_distance_m": props["nearest_fema_distance_m"],
            "nearest_fema_source": props["nearest_fema_source"],
            "nearest_fema_validation_method": props["nearest_fema_validation_method"],
            "nearest_fema_imagery_date": props["nearest_fema_imagery_date"],
            "best_fema_iou": best_iou,
            "best_iou_fema_uuid": props["best_iou_fema_uuid"],
        })

    geojson_path.write_text(
        json.dumps(collection, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    return {
        "fema_feature_count": len(fema_features),
        "nearest_fema_to_address": nearest_fema_to_address[:10],
        "image_candidate_count": len(comparisons),
        "candidates": comparisons,
        "geojson_sha256": sha256(geojson_path),
    }


def run_pipeline(
    image_png: Path,
    audit_json: Path,
    output_dir: Path,
    resolution_m: float = 0.3,
    min_area_m2: float = 20.0,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    geotiff = output_dir / "clifton-aerial-epsg26915-30cm.tif"
    mask = output_dir / "whu-building-mask.tif"
    probability = output_dir / "whu-building-probability.tif"
    geojson = output_dir / "whu-building-candidates.geojson"

    imagery = create_projected_geotiff(image_png, audit_json, geotiff, resolution_m)
    model = run_pinned_model(geotiff, mask, probability)
    vector = vectorize_predictions(mask, probability, geojson, min_area_m2)
    fema_comparison = compare_with_fema_candidates(geojson, audit_json)
    report = {
        "schema_version": "1.0.0",
        "status": "research-only-not-approved-runtime-geometry",
        "imagery": {
            **imagery,
            "provider": "Missouri Spatial Data Information Service",
            "license": IMAGERY_LICENSE,
            "attribution": IMAGERY_ATTRIBUTION,
        },
        "model": model,
        "vectorization": vector,
        "fema_comparison": fema_comparison,
        "limitations": [
            "The model's published 0.9054 IoU is measured on the WHU benchmark, not Saint Louis.",
            "Predicted masks may confuse roofs, trees, shadows, roads, vehicles, and accessory structures.",
            "Predicted polygons are candidates only and require local imagery/source validation.",
            "This single 200m address-area chip is a feasibility test, not citywide model validation.",
        ],
    }
    (output_dir / "summary.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image-png", type=Path, required=True)
    parser.add_argument("--audit-json", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resolution-m", type=float, default=0.3)
    parser.add_argument("--min-area-m2", type=float, default=20.0)
    args = parser.parse_args()
    report = run_pipeline(
        args.image_png, args.audit_json, args.output_dir, args.resolution_m, args.min_area_m2
    )
    print(json.dumps({
        "vectorization": report["vectorization"],
        "fema_comparison": report["fema_comparison"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
