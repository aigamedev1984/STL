#!/usr/bin/env python3
"""Research-only USA Mask R-CNN building extraction from Missouri aerial imagery.

The checkpoint is MIT-licensed and was trained for US building detection using
NAIP imagery and Overture-derived building labels. It is a complementary model
experiment, not an independent authoritative footprint source.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

MODEL_REPO = "giswqs/geoai"
MODEL_REVISION = "dc505797fb4042afdbd2503300e68128a8eee7cb"
MODEL_FILENAME = "building_footprints_usa.pth"
MODEL_SHA256 = "0a6b80a78475be37a9bb58aa0549276a66461f6fdfa1d959f26d040c4443351b"
MODEL_LICENSE = "MIT"
TRAINING_IMAGERY = "USDA NAIP RGB aerial imagery"
TRAINING_LABELS = "Overture Maps building footprints"
TRAINING_LABEL_LICENSE = "CDLA-Permissive-2.0"
IMAGERY_ATTRIBUTION = "Missouri Spatial Data Information Service (MSDIS), 2023/2024 6-inch statewide aerial imagery"
IMAGERY_LICENSE = "CC BY 4.0"


def sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resample_to_one_meter(input_tif: Path, output_tif: Path) -> dict[str, Any]:
    """Match the model's nominal 1m NAIP training pixel scale."""
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import Resampling, reproject

    with rasterio.open(input_tif) as source:
        if source.crs is None or source.crs.to_epsg() != 26915 or source.count < 3:
            raise RuntimeError("Input imagery must be RGB in EPSG:26915.")
        left, bottom, right, top = source.bounds
        resolution = 1.0
        width = int(math.ceil((right - left) / resolution))
        height = int(math.ceil((top - bottom) / resolution))
        transform = from_origin(left, top, resolution, resolution)
        profile = source.profile.copy()
        profile.update(
            width=width,
            height=height,
            transform=transform,
            count=3,
            dtype="uint8",
            compress="deflate",
            predictor=2,
            tiled=True,
        )
        output_tif.parent.mkdir(parents=True, exist_ok=True)
        with rasterio.open(output_tif, "w", **profile) as destination:
            for band in range(1, 4):
                reproject(
                    source=rasterio.band(source, band),
                    destination=rasterio.band(destination, band),
                    src_transform=source.transform,
                    src_crs=source.crs,
                    dst_transform=transform,
                    dst_crs=source.crs,
                    resampling=Resampling.bilinear,
                )
    return {
        "resolution_m": resolution,
        "width": width,
        "height": height,
        "crs": "EPSG:26915",
        "input_sha256": sha256(input_tif),
        "resampled_sha256": sha256(output_tif),
    }


def vectorize_instance_masks(
    masks: list[Any],
    scores: list[float],
    labels: list[int],
    transform: Any,
    output_geojson: Path,
    min_area_m2: float = 12.0,
    confidence_threshold: float = 0.5,
) -> dict[str, Any]:
    """Convert per-instance masks into unsmoothed footprint candidates."""
    import numpy as np
    from pyproj import Transformer
    from rasterio.features import shapes
    from shapely.geometry import mapping, shape
    from shapely import transform as shapely_transform
    from shapely.ops import unary_union

    transformer = Transformer.from_crs(26915, 4326, always_xy=True, allow_ballpark=False)
    features = []
    for index, (raw_mask, score, label) in enumerate(zip(masks, scores, labels)):
        score = float(score)
        if int(label) != 1 or score < confidence_threshold:
            continue
        mask = np.asarray(raw_mask)
        if mask.ndim == 3:
            mask = mask[0]
        binary = (mask >= 0.5).astype(np.uint8)
        if not np.any(binary):
            continue
        parts = [
            shape(geometry_json)
            for geometry_json, value in shapes(
                binary, mask=(binary == 1), transform=transform
            )
            if int(value) == 1
        ]
        if not parts:
            continue
        geometry = unary_union(parts)
        if geometry.is_empty or not geometry.is_valid:
            continue
        area = float(geometry.area)
        if area < min_area_m2:
            continue
        centroid = geometry.centroid
        lon, lat = transformer.transform(centroid.x, centroid.y)
        geographic = shapely_transform(geometry, transformer.transform, interleaved=False)
        features.append({
            "type": "Feature",
            "id": "usa-maskrcnn:" + str(index),
            "geometry": mapping(geographic),
            "properties": {
                "area_m2": area,
                "confidence": score,
                "centroid_lon": lon,
                "centroid_lat": lat,
                "centroid_easting_26915": centroid.x,
                "centroid_northing_26915": centroid.y,
                "model_repo": MODEL_REPO,
                "model_revision": MODEL_REVISION,
                "model_license": MODEL_LICENSE,
                "training_imagery": TRAINING_IMAGERY,
                "training_labels": TRAINING_LABELS,
                "training_label_license": TRAINING_LABEL_LICENSE,
                "source_imagery": "MSDIS Missouri 2023/2024 6-inch",
                "source_imagery_license": IMAGERY_LICENSE,
                "source_imagery_attribution": IMAGERY_ATTRIBUTION,
                "status": "research-candidate-not-approved-runtime-geometry",
            },
        })

    output_geojson.parent.mkdir(parents=True, exist_ok=True)
    collection = {"type": "FeatureCollection", "features": features}
    output_geojson.write_text(
        json.dumps(collection, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    areas = [feature["properties"]["area_m2"] for feature in features]
    return {
        "feature_count": len(features),
        "area_m2": {
            "min": min(areas, default=0),
            "median": float(np.median(areas)) if areas else 0,
            "max": max(areas, default=0),
        },
        "candidates": [
            {
                "id": feature["id"],
                "area_m2": feature["properties"]["area_m2"],
                "confidence": feature["properties"]["confidence"],
                "centroid_lon": feature["properties"]["centroid_lon"],
                "centroid_lat": feature["properties"]["centroid_lat"],
            }
            for feature in features
        ],
        "geojson_sha256": sha256(output_geojson),
    }


def run_pinned_model(input_tif: Path) -> tuple[list[Any], list[float], list[int], Any, dict[str, Any]]:
    import os
    import numpy as np
    import rasterio
    import torch
    from huggingface_hub import hf_hub_download
    from torchvision.models.detection import maskrcnn_resnet50_fpn

    model_path = Path(hf_hub_download(
        repo_id=MODEL_REPO,
        filename=MODEL_FILENAME,
        revision=MODEL_REVISION,
    ))
    actual_hash = sha256(model_path)
    if actual_hash != MODEL_SHA256:
        raise RuntimeError(
            f"USA Mask R-CNN checkpoint SHA-256 mismatch: expected {MODEL_SHA256}, got {actual_hash}"
        )

    torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
    model = maskrcnn_resnet50_fpn(
        weights=None,
        weights_backbone=None,
        num_classes=2,
        image_mean=[0.485, 0.456, 0.406],
        image_std=[0.229, 0.224, 0.225],
    )
    state_dict = torch.load(model_path, map_location="cpu", weights_only=True)
    model.load_state_dict(state_dict, strict=True)
    model.eval()

    with rasterio.open(input_tif) as source:
        if source.width > 512 or source.height > 512:
            raise RuntimeError("The address audit chip must fit within one 512px NAIP-scale tile.")
        image = source.read((1, 2, 3)).astype(np.float32) / 255.0
        height, width = image.shape[1:]
        tile = np.zeros((3, 512, 512), dtype=np.float32)
        tile[:, :height, :width] = image
        with torch.inference_mode():
            prediction = model([torch.from_numpy(tile)])[0]

        masks = prediction["masks"].cpu().numpy()[:, :, :height, :width]
        scores = prediction["scores"].cpu().numpy().tolist()
        labels = prediction["labels"].cpu().numpy().tolist()
        transform = source.transform

    return masks, scores, labels, transform, {
        "model_repo": MODEL_REPO,
        "model_revision": MODEL_REVISION,
        "model_file_sha256": actual_hash,
        "model_license": MODEL_LICENSE,
        "training_imagery": TRAINING_IMAGERY,
        "training_labels": TRAINING_LABELS,
        "training_label_license": TRAINING_LABEL_LICENSE,
        "torch_version": torch.__version__,
        "device": "cpu",
        "input_pixel_size_m": 1.0,
        "window_size": 512,
        "confidence_threshold": 0.5,
        "mask_threshold": 0.5,
        "note": "One padded tile; single-chip feasibility test only.",
    }


def run_pipeline(input_tif: Path, audit_json: Path, output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    one_meter_tif = output_dir / "clifton-aerial-epsg26915-1m.tif"
    geojson = output_dir / "usa-maskrcnn-building-candidates.geojson"
    imagery = resample_to_one_meter(input_tif, one_meter_tif)
    masks, scores, labels, transform, model = run_pinned_model(one_meter_tif)
    vector = vectorize_instance_masks(
        masks, scores, labels, transform, geojson,
        min_area_m2=12.0,
        confidence_threshold=0.5,
    )
    from scripts.research.run_whu_building_segmentation import compare_with_fema_candidates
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
            "This US-specific model was trained on NAIP imagery and Overture-derived building labels; its predictions are not independent authoritative source data.",
            "The source model's training scale is approximately 1m per pixel; the Missouri imagery is resampled to 1m for this experiment.",
            "The 200m address chip is padded to one 512px tile, so context is limited compared with full training tiles.",
            "Predicted masks can confuse roofs, trees, shadows, vehicles, and accessory structures.",
            "This single address-area chip is a feasibility test, not citywide validation.",
        ],
    }
    (output_dir / "summary.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-tif", type=Path, required=True)
    parser.add_argument("--audit-json", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = run_pipeline(args.input_tif, args.audit_json, args.output_dir)
    print(json.dumps({
        "vectorization": report["vectorization"],
        "fema_comparison": report["fema_comparison"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
