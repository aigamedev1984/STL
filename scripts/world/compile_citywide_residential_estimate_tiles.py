#!/usr/bin/env python3
"""Compile the separate ODbL residential-estimate layer into streamable tiles.

The source geometry is the manually validated FEMA/ORNL residential candidate
polygon. Estimated height/roof attributes remain explicitly approximate.
The output stays separate from Microsoft CDLA tiles and uses the same projected
preview frame so both layers can stream together without license conflation.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from pyproj import CRS
from shapely.affinity import translate
from shapely.geometry import mapping, shape
from shapely import transform as geometry_transform

from scripts.world.compile_citywide_microsoft_building_tiles import (
    PREVIEW_ANCHOR,
    TARGET_CRS,
    _sha256,
    _transformer,
    _write_deterministic_gzip,
)

TILE_SIZE_M = 1000.0
SOURCE_LICENSE = "ODbL-1.0"


class ResidentialEstimateTileError(ValueError):
    """Raised when residential estimates cannot be safely compiled."""


def _read_features(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise ResidentialEstimateTileError("residential estimate input file does not exist")
    features = []
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                try:
                    feature = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ResidentialEstimateTileError(
                        f"invalid JSON on input line {line_number}: {error}"
                    ) from error
                if not isinstance(feature, dict) or feature.get("type") != "Feature":
                    raise ResidentialEstimateTileError(f"input line {line_number} is not a GeoJSON feature")
                features.append(feature)
    except (OSError, EOFError) as error:
        raise ResidentialEstimateTileError(f"unable to read compressed estimate layer: {error}") from error
    if not features:
        raise ResidentialEstimateTileError("residential estimate input is empty")
    return features


def _read_verified_features(path: Path, manifest_path: Path) -> list[dict[str, Any]]:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ResidentialEstimateTileError(f"unable to read estimate source manifest: {error}") from error
    if (manifest.get("package_type") != "STLResidentialEstimatedAttributes"
            or manifest.get("status") != "research_only_not_measured_or_runtime_approved"
            or not str(manifest.get("license", "")).startswith("ODbL-1.0")
            or manifest.get("output") != path.name):
        raise ResidentialEstimateTileError("estimate source manifest provenance/license is invalid")
    if manifest.get("output_sha256") != _sha256(path.read_bytes()):
        raise ResidentialEstimateTileError("estimate source file checksum does not match its manifest")
    features = _read_features(path)
    if manifest.get("feature_count") != len(features):
        raise ResidentialEstimateTileError("estimate source feature count does not match its manifest")
    return features


def _feature_record(
    feature: dict[str, Any],
    transformer,
    anchor_e: float,
    anchor_n: float,
    tile_size_m: float,
) -> tuple[dict[str, Any], dict[str, Any], tuple[int, int], list[float]]:
    feature_id = feature.get("id")
    properties = feature.get("properties") or {}
    if not isinstance(feature_id, str) or not feature_id.startswith("fema-usa-structures:"):
        raise ResidentialEstimateTileError("estimated residential feature lacks a stable FEMA/ORNL identity")
    source = properties.get("SOURCE")
    validation_method = properties.get("source_validation_method") or properties.get("VAL_METHOD")
    source_tier = properties.get("source_tier")
    if source_tier is None and source == "ORNL" and validation_method == "Manual":
        source_tier = "ornl_manual_2024"
    valid_ornl = source_tier == "ornl_manual_2024" and source == "ORNL" and validation_method == "Manual"
    valid_nga = source_tier == "legacy_nga_unverified_2012" and source == "NGA" and validation_method == "Unverified"
    if properties.get("OCC_CLS") != "Residential" or not (valid_ornl or valid_nga):
        raise ResidentialEstimateTileError(f"{feature_id} is not an approved residential estimate source tier")
    if properties.get("estimate_status") != "research_only_not_measured":
        raise ResidentialEstimateTileError(f"{feature_id} has no explicit approximate-estimate status")
    if properties.get("source_license") not in {"U.S. Government Works (Data.gov catalog)", "ODbL-1.0"}:
        raise ResidentialEstimateTileError(f"{feature_id} has an unexpected source license")

    height = properties.get("estimated_height_m")
    confidence = properties.get("estimate_confidence")
    if isinstance(height, bool) or not isinstance(height, (int, float)) or not math.isfinite(float(height)):
        raise ResidentialEstimateTileError(f"{feature_id} has no finite estimated height")
    if not 3.4 <= float(height) <= 12.0:
        raise ResidentialEstimateTileError(f"{feature_id} estimated height is outside the residential range")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0.0 < float(confidence) <= 1.0:
        raise ResidentialEstimateTileError(f"{feature_id} has invalid estimate confidence")

    geometry_data = feature.get("geometry")
    if not isinstance(geometry_data, dict):
        raise ResidentialEstimateTileError(f"{feature_id} has no polygon geometry")
    try:
        source_geometry = shape(geometry_data)
        if source_geometry.is_empty or not source_geometry.is_valid or source_geometry.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ResidentialEstimateTileError(f"{feature_id} has invalid residential polygon geometry")
        projected = geometry_transform(source_geometry, transformer.transform, interleaved=False)
        if projected.is_empty or not projected.is_valid:
            raise ResidentialEstimateTileError(f"{feature_id} became invalid during projection")
        local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
        representative = local.representative_point()
        tile = (math.floor(representative.x / tile_size_m), math.floor(representative.y / tile_size_m))
        bounds = [float(value) for value in local.bounds]
        if not all(math.isfinite(value) for value in bounds):
            raise ResidentialEstimateTileError(f"{feature_id} has non-finite local bounds")
    except ResidentialEstimateTileError:
        raise
    except Exception as error:
        raise ResidentialEstimateTileError(f"{feature_id} geometry conversion failed: {error}") from error

    geometry_record = {
        "id": feature_id,
        "geometry": mapping(local),
        "height": {
            "metres": round(float(height), 2),
            "method": properties.get("estimate_method", "residential_typology_prior"),
            "confidence": "low",
            "review_state": "approximate_not_measured",
            "model_version": properties.get("estimate_model_version", "residential-typology-priors-1.0.0"),
        },
        "height_status": "estimated_residential",
    }
    semantic_record = {
        "feature_id": feature_id,
        "source_feature_id": properties.get("source_feature_id") or properties.get("UUID"),
        "source_provider": properties.get("source_provider", "National Geospatial-Intelligence Agency via FEMA USA Structures" if source_tier == "legacy_nga_unverified_2012" else "FEMA / Oak Ridge National Laboratory USA Structures"),
        "source_release": properties.get("source_release", "2025-09-13"),
        "source_license": SOURCE_LICENSE,
        "source_original_license": properties.get("source_license", "U.S. Government Works (Data.gov catalog)"),
        "source_attribution": ("National Geospatial-Intelligence Agency; FEMA Geospatial Response Office" if source_tier == "legacy_nga_unverified_2012" else "Oak Ridge National Laboratory; FEMA Geospatial Response Office"),
        "source_validation_method": validation_method,
        "source_tier": source_tier,
        "source_image_date": properties.get("IMAGE_DATE"),
        "occupancy_class": properties.get("PRIM_OCC", "Residential"),
        "gap_review_class": properties.get("gap_review_class"),
        "nearest_existing_footprint_distance_m": properties.get("nearest_existing_footprint_distance_m"),
        "estimated_storeys": properties.get("estimated_storeys"),
        "estimated_roof_type": properties.get("estimated_roof_type"),
        "estimated_roof_pitch_degrees": properties.get("estimated_roof_pitch_degrees"),
        "estimate_method": properties.get("estimate_method"),
        "estimate_confidence": float(confidence),
        "estimate_model_version": properties.get("estimate_model_version"),
        "estimate_status": "approximate_not_measured",
    }
    return geometry_record, semantic_record, tile, bounds


def compile_tiles(features: list[dict[str, Any]], output_dir: Path, tile_size_m: float = TILE_SIZE_M) -> dict[str, Any]:
    if isinstance(tile_size_m, bool) or not isinstance(tile_size_m, (int, float)) or not math.isfinite(tile_size_m) or tile_size_m < 250:
        raise ResidentialEstimateTileError("tile size must be finite and at least 250 metres")
    transformer, anchor_e, anchor_n = _transformer()
    if not transformer.description or "ballpark" in transformer.description.casefold():
        raise ResidentialEstimateTileError("residential estimate projection requires a non-ballpark coordinate operation")

    by_tile: dict[tuple[int, int], list[dict[str, Any]]] = {}
    semantics_by_tile: dict[tuple[int, int], list[dict[str, Any]]] = {}
    seen: set[str] = set()
    height_methods = Counter()
    gap_classes = Counter()
    source_tiers = Counter()
    for feature in features:
        feature_id = feature.get("id")
        if feature_id in seen:
            raise ResidentialEstimateTileError(f"duplicate residential estimate identity: {feature_id}")
        seen.add(feature_id)
        geometry, semantic, tile, _bounds = _feature_record(
            feature, transformer, anchor_e, anchor_n, float(tile_size_m)
        )
        by_tile.setdefault(tile, []).append(geometry)
        semantics_by_tile.setdefault(tile, []).append(semantic)
        height_methods[semantic["estimate_method"]] += 1
        gap_classes[semantic["gap_review_class"]] += 1
        source_tiers[semantic["source_tier"]] += 1

    output_dir.mkdir(parents=True, exist_ok=True)
    tile_dir = output_dir / "tiles"
    tile_dir.mkdir(parents=True, exist_ok=True)
    for stale in tile_dir.glob("*.json.gz"):
        stale.unlink()

    entries = []
    for tile in sorted(by_tile):
        tx, ty = tile
        tile_id = f"preview-residential-estimates/{tx}/{ty}"
        geometry_features = sorted(by_tile[tile], key=lambda item: item["id"])
        semantic_features = sorted(semantics_by_tile[tile], key=lambda item: item["feature_id"])
        bounds = [
            tx * float(tile_size_m), ty * float(tile_size_m),
            (tx + 1) * float(tile_size_m), (ty + 1) * float(tile_size_m),
        ]
        frame = {
            "status": "temporary-simulation-frame-not-production-world-origin",
            "anchor": PREVIEW_ANCHOR,
            "anchor_projected_m": [anchor_e, anchor_n],
            "projected_crs": TARGET_CRS,
            "axis_order": ["east", "north"],
        }
        geometry_payload = {
            "type": "STLResidentialEstimateGeometryTile",
            "schema_version": "1.0.0",
            "tile_id": tile_id,
            "tile_size_m": float(tile_size_m),
            "preview_frame": frame,
            "feature_count": len(geometry_features),
            "features": geometry_features,
        }
        semantic_payload = {
            "type": "STLResidentialEstimateSemanticTile",
            "schema_version": "1.0.0",
            "tile_id": tile_id,
            "feature_count": len(semantic_features),
            "license": SOURCE_LICENSE,
            "features": semantic_features,
        }
        geometry_bytes = (json.dumps(geometry_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        semantic_bytes = (json.dumps(semantic_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        geometry_asset = _write_deterministic_gzip(output_dir / "tiles" / f"geometry_{tx}_{ty}.json.gz", geometry_bytes)
        semantic_asset = _write_deterministic_gzip(output_dir / "tiles" / f"semantic_{tx}_{ty}.json.gz", semantic_bytes)
        geometry_asset["file"] = f"tiles/{geometry_asset['file']}"
        semantic_asset["file"] = f"tiles/{semantic_asset['file']}"
        entries.append({
            "tile_id": tile_id, "tile_x": tx, "tile_y": ty, "bounds_local_m": bounds,
            "feature_count": len(geometry_features),
            "geometry_asset": geometry_asset, "semantic_asset": semantic_asset,
        })

    index = {
        "type": "STLResidentialEstimateTileIndex",
        "schema_version": "1.0.0",
        "tile_size_m": float(tile_size_m),
        "coordinate_reference": {"projected": TARGET_CRS, "units": "metres", "axis_order": ["east", "north"]},
        "preview_frame": {
            "status": "temporary-simulation-frame-not-production-world-origin",
            "anchor": PREVIEW_ANCHOR,
            "anchor_projected_m": [anchor_e, anchor_n],
        },
        "source": {
            "provider": "FEMA USA Structures (ORNL Manual and NGA Unverified residential sources)",
            "release": "2025-09-13",
            "license": SOURCE_LICENSE,
            "attribution": "National Geospatial-Intelligence Agency; Oak Ridge National Laboratory; FEMA Geospatial Response Office",
            "geometry": "source-specific residential polygons; ORNL Manual 2024 and NGA Unverified 2012",
            "estimated_attributes": "deterministic residential typology priors; not measured; legacy NGA receives lower confidence",
        },
        "tiles": entries,
        "summary": {
            "tile_count": len(entries),
            "feature_count": len(seen),
            "height_method_counts": dict(sorted(height_methods.items())),
            "gap_review_class_counts": dict(sorted(gap_classes.items())),
            "source_tier_counts": dict(sorted(source_tiers.items())),
        },
    }
    index_bytes = (json.dumps(index, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    (output_dir / "residential-estimate-tile-index.json").write_bytes(index_bytes)
    manifest = {
        **index,
        "index_sha256": _sha256(index_bytes),
        "package_status": "approximate_residential_layer_separate_from_observed_source_layers",
        "runtime_height_policy": "estimated_residential heights are low-confidence rendering priors, not measured building heights",
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def validate_package(package_dir: Path) -> dict[str, Any]:
    manifest_path = package_dir / "manifest.json"
    index_path = package_dir / "residential-estimate-tile-index.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        index_bytes = index_path.read_bytes()
        index = json.loads(index_bytes)
    except (OSError, json.JSONDecodeError) as error:
        raise ResidentialEstimateTileError(f"unable to read residential estimate tile package: {error}") from error
    if manifest.get("type") != "STLResidentialEstimateTileIndex" or index.get("type") != manifest.get("type"):
        raise ResidentialEstimateTileError("unsupported residential estimate tile index")
    if manifest.get("schema_version") != "1.0.0" or manifest.get("source", {}).get("license") != SOURCE_LICENSE:
        raise ResidentialEstimateTileError("residential estimate package license/schema metadata is invalid")
    if manifest.get("index_sha256") != _sha256(index_bytes):
        raise ResidentialEstimateTileError("residential estimate tile index checksum mismatch")
    if manifest.get("tiles") != index.get("tiles") or manifest.get("summary") != index.get("summary"):
        raise ResidentialEstimateTileError("residential estimate manifest and index disagree")

    feature_count = 0
    for tile in index.get("tiles", []):
        if not isinstance(tile.get("tile_id"), str) or tile.get("feature_count", 0) <= 0:
            raise ResidentialEstimateTileError("residential estimate tile entry is invalid")
        payloads = []
        for asset_key in ("geometry_asset", "semantic_asset"):
            asset = tile.get(asset_key) or {}
            relative = asset.get("file")
            if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts:
                raise ResidentialEstimateTileError("residential estimate asset path is unsafe")
            compressed = (package_dir / relative).read_bytes()
            if len(compressed) != asset.get("bytes") or _sha256(compressed) != asset.get("sha256"):
                raise ResidentialEstimateTileError("residential estimate compressed asset checksum mismatch")
            raw = gzip.decompress(compressed)
            if len(raw) != asset.get("uncompressed_bytes") or _sha256(raw) != asset.get("uncompressed_sha256"):
                raise ResidentialEstimateTileError("residential estimate uncompressed asset checksum mismatch")
            payloads.append(json.loads(raw))
        geometry, semantic = payloads
        if geometry.get("type") != "STLResidentialEstimateGeometryTile" or semantic.get("type") != "STLResidentialEstimateSemanticTile":
            raise ResidentialEstimateTileError("residential estimate tile payload type is invalid")
        if geometry.get("tile_id") != tile["tile_id"] or semantic.get("tile_id") != tile["tile_id"]:
            raise ResidentialEstimateTileError("residential estimate tile payload identity mismatch")
        if geometry.get("feature_count") != tile["feature_count"] or semantic.get("feature_count") != tile["feature_count"]:
            raise ResidentialEstimateTileError("residential estimate tile feature count mismatch")
        geometry_ids = {feature.get("id") for feature in geometry.get("features", [])}
        semantic_ids = {feature.get("feature_id") for feature in semantic.get("features", [])}
        if len(geometry_ids) != tile["feature_count"] or geometry_ids != semantic_ids:
            raise ResidentialEstimateTileError("residential estimate semantic sidecar does not align with geometry")
        if any(feature.get("height_status") != "estimated_residential"
               or not 3.4 <= float(feature.get("height", {}).get("metres", 0)) <= 12.0
               for feature in geometry.get("features", [])):
            raise ResidentialEstimateTileError("residential estimate geometry contains invalid height metadata")
        if any("geometry" in feature for feature in semantic.get("features", [])):
            raise ResidentialEstimateTileError("residential estimate semantic sidecar must not contain geometry")
        feature_count += tile["feature_count"]
    if feature_count != manifest.get("summary", {}).get("feature_count"):
        raise ResidentialEstimateTileError("residential estimate feature total mismatch")
    return {
        "tile_count": len(index.get("tiles", [])),
        "feature_count": feature_count,
        "index_sha256": manifest["index_sha256"],
        "license": SOURCE_LICENSE,
        "status": manifest.get("package_status"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--input-manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tile-size-m", type=float, default=TILE_SIZE_M)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.validate_only:
        print(json.dumps(validate_package(args.output_dir), indent=2, sort_keys=True))
        return 0
    features = _read_verified_features(args.input, args.input_manifest)
    manifest = compile_tiles(features, args.output_dir, args.tile_size_m)
    print(json.dumps(manifest["summary"], indent=2, sort_keys=True))
    print(json.dumps(validate_package(args.output_dir), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
