#!/usr/bin/env python3
"""Experimental footprint-constrained roof candidate extraction from USGS LAZ.

This research-only tool does not treat LAS class 1 as buildings. It samples
first-return class-1 points only where they fall inside source-linked Overture
building footprints, estimates local ground from class-2 returns, and compares
experimental height percentiles with Overture's explicit height attributes.
Raw LAZ files and point records remain temporary and are never written to the
repository or uploaded as artifacts.
"""
from __future__ import annotations

import argparse
import json
import math
import tempfile
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version as package_version
from pathlib import Path

if __package__:
    from .compare_overture_osm_geometry import _polygonal, overture_record_geometry
    from .inspect_overture_buildings import AOI, OVERTURE_RELEASE, query_feature_type
    from .inspect_usgs_lidar_points import POINT_CHUNK_SIZE, download_tile
else:
    from compare_overture_osm_geometry import _polygonal, overture_record_geometry
    from inspect_overture_buildings import AOI, OVERTURE_RELEASE, query_feature_type
    from inspect_usgs_lidar_points import POINT_CHUNK_SIZE, download_tile


def select_analysis_records(buildings: list[dict], parts: list[dict]) -> tuple[list[tuple[str, dict]], set[str]]:
    """Replace a parent footprint with its parts whenever usable parts exist."""
    parents_with_parts = {
        str(part.get("building_id"))
        for part in parts
        if part.get("building_id") is not None and part.get("geometry") is not None
    }
    selected = []
    for building in buildings:
        feature_id = building.get("id")
        if feature_id is None or str(feature_id) not in parents_with_parts:
            selected.append(("building", building))
    for part in parts:
        if part.get("geometry") is not None:
            selected.append(("building_part", part))
    return selected, parents_with_parts


def _project_geometry(geometry, transformer):
    from shapely import transform as transform_geometry

    polygon = _polygonal(geometry)
    if polygon is None:
        return None
    projected = transform_geometry(polygon, transformer.transform, interleaved=False)
    return _polygonal(projected)


def build_analysis_footprints(
    buildings: list[dict],
    parts: list[dict],
    analysis_area,
    transformer,
    minimum_area_coverage: float = 0.98,
) -> tuple[list[dict], list[dict], dict]:
    selected, parents_with_parts = select_analysis_records(buildings, parts)
    footprints = []
    skipped = []
    parent_footprints_used = 0
    part_footprints_used = 0
    invalid_before_repair = 0

    for feature_type, record in selected:
        feature_id = record.get("id")
        try:
            raw_geometry = overture_record_geometry(record)
        except (TypeError, ValueError):
            raw_geometry = None
        if raw_geometry is None:
            skipped.append({"featureType": feature_type, "featureId": feature_id, "reason": "missing_or_unreadable_geometry"})
            continue

        original_valid = bool(raw_geometry.is_valid)
        if not original_valid:
            invalid_before_repair += 1
        projected = _project_geometry(raw_geometry, transformer)
        if projected is None or projected.area <= 0:
            skipped.append({"featureType": feature_type, "featureId": feature_id, "reason": "non_polygonal_or_zero_area_geometry"})
            continue

        clipped = _polygonal(projected.intersection(analysis_area))
        coverage = clipped.area / projected.area if clipped is not None and projected.area > 0 else 0.0
        if clipped is None or clipped.area <= 0 or coverage < minimum_area_coverage:
            skipped.append({
                "featureType": feature_type,
                "featureId": feature_id,
                "reason": "insufficient_lidar_coverage",
                "footprintCoverageFraction": round(coverage, 6),
            })
            continue

        height = record.get("height")
        if not isinstance(height, (int, float)) or not math.isfinite(float(height)):
            height = None
        else:
            height = float(height)
        source_height_valid = height is not None and 1.0 <= height <= 300.0
        if height is None:
            height_rejection = "not_explicit"
        elif height < 1.0:
            height_rejection = "below_one_meter"
        elif height > 300.0:
            height_rejection = "above_300_meters"
        else:
            height_rejection = None

        sources = record.get("sources") or []
        source_datasets = sorted({
            str(source.get("dataset"))
            for source in sources
            if isinstance(source, dict) and source.get("dataset")
        })
        source_record_ids = sorted({
            str(source.get("record_id"))
            for source in sources
            if isinstance(source, dict) and source.get("record_id")
        })

        parent_id = record.get("building_id") if feature_type == "building_part" else feature_id
        analysis_id = "{}:{}".format(feature_type, feature_id)
        footprint = {
            "analysisId": analysis_id,
            "featureType": feature_type,
            "featureId": feature_id,
            "parentBuildingId": parent_id,
            "geometry": clipped,
            "footprintAreaSquareMeters": float(clipped.area),
            "footprintCoverageFraction": float(coverage),
            "geometryValidBeforeRepair": original_valid,
            "sourceHeightMeters": height,
            "sourceHeightUsableForComparison": source_height_valid,
            "sourceHeightRejectionReason": height_rejection,
            "sourceHeightDatasetNames": source_datasets,
            "sourceRecordIds": source_record_ids,
            "numFloors": record.get("num_floors"),
            "minHeightMeters": record.get("min_height"),
            "roofHeightMeters": record.get("roof_height"),
            "roofShape": record.get("roof_shape"),
            "subtype": record.get("subtype"),
            "class": record.get("class"),
            "hasParts": record.get("has_parts"),
        }
        footprints.append(footprint)
        if feature_type == "building":
            parent_footprints_used += 1
        else:
            part_footprints_used += 1

    # Stable ordering makes reports reproducible across Overture query batches.
    footprints.sort(key=lambda item: item["analysisId"])
    return footprints, skipped, {
        "parentFeaturesWithParts": len(parents_with_parts),
        "parentFootprintsUsed": parent_footprints_used,
        "buildingPartFootprintsUsed": part_footprints_used,
        "analysisFootprintCount": len(footprints),
        "invalidGeometryCountBeforeRepair": invalid_before_repair,
        "skippedFootprintCount": len(skipped),
    }


def build_ground_grid(
    tile_paths: list[Path],
    bounds: tuple[float, float, float, float],
    cell_size_meters: float,
    chunk_size: int,
) -> tuple[object, object, dict]:
    import laspy
    import numpy as np
    from scipy.spatial import cKDTree

    min_x, min_y, max_x, max_y = bounds
    origin_x = math.floor(min_x)
    origin_y = math.floor(min_y)
    columns = int(math.ceil((max_x - origin_x) / cell_size_meters))
    rows = int(math.ceil((max_y - origin_y) / cell_size_meters))
    cell_count = rows * columns
    ground_sum = np.zeros(cell_count, dtype=np.float64)
    ground_count = np.zeros(cell_count, dtype=np.uint32)
    ground_points_used = 0

    for tile_path in tile_paths:
        with laspy.open(tile_path) as reader:
            for points in reader.chunk_iterator(chunk_size):
                classes = np.asarray(points.classification, dtype=np.uint8)
                mask = (
                    (classes == 2)
                    & ~np.asarray(points.withheld, dtype=bool)
                    & ~np.asarray(points.overlap, dtype=bool)
                    & ~np.asarray(points.synthetic, dtype=bool)
                )
                if not np.any(mask):
                    continue
                x = np.asarray(points.x, dtype=np.float64)[mask]
                y = np.asarray(points.y, dtype=np.float64)[mask]
                z = np.asarray(points.z, dtype=np.float64)[mask]
                inside = (
                    (x >= min_x) & (x < max_x)
                    & (y >= min_y) & (y < max_y)
                )
                if not np.any(inside):
                    continue
                x, y, z = x[inside], y[inside], z[inside]
                column = np.floor((x - origin_x) / cell_size_meters).astype(np.int32)
                row = np.floor((y - origin_y) / cell_size_meters).astype(np.int32)
                cell_indices = row * columns + column
                ground_sum += np.bincount(cell_indices, weights=z, minlength=cell_count)
                ground_count += np.bincount(cell_indices, minlength=cell_count).astype(np.uint32)
                ground_points_used += len(z)

    valid_cells = np.flatnonzero(ground_count)
    if len(valid_cells) < 4:
        raise RuntimeError("Not enough class-2 ground cells to build a local ground model.")

    valid_rows = valid_cells // columns
    valid_columns = valid_cells % columns
    ground_xy = np.column_stack((
        origin_x + (valid_columns + 0.5) * cell_size_meters,
        origin_y + (valid_rows + 0.5) * cell_size_meters,
    ))
    ground_z = ground_sum[valid_cells] / ground_count[valid_cells]
    tree = cKDTree(ground_xy, leafsize=32, compact_nodes=True, balanced_tree=True)
    return tree, ground_z, {
        "cellSizeMeters": cell_size_meters,
        "gridRows": rows,
        "gridColumns": columns,
        "gridCellCount": cell_count,
        "validGroundCellCount": int(len(valid_cells)),
        "validGroundCellPercent": round(100.0 * len(valid_cells) / cell_count, 3),
        "groundPointCountUsed": int(ground_points_used),
        "verticalCRS": "EPSG:5703 / NAVD88 height using GEOID12B",
        "method": "Mean class-2 z per 2D grid cell; overlap, withheld, and synthetic returns excluded.",
    }


def interpolate_ground(
    ground_tree,
    ground_z,
    query_xy,
    max_distance_meters: float = 15.0,
    neighbours: int = 4,
):
    import numpy as np

    distances, indices = ground_tree.query(
        query_xy,
        k=neighbours,
        distance_upper_bound=max_distance_meters,
        workers=-1,
    )
    if distances.ndim == 1:
        distances = distances.reshape(-1, 1)
        indices = indices.reshape(-1, 1)
    valid_neighbours = np.isfinite(distances) & (indices < len(ground_z))
    safe_indices = np.minimum(indices, len(ground_z) - 1)
    weights = np.where(valid_neighbours, 1.0 / (distances * distances + 0.25), 0.0)
    weight_sum = np.sum(weights, axis=1)
    estimated = np.full(len(query_xy), np.nan, dtype=np.float64)
    valid = weight_sum > 0
    if np.any(valid):
        estimated[valid] = (
            np.sum(ground_z[safe_indices[valid]] * weights[valid], axis=1)
            / weight_sum[valid]
        )
    nearest_distance = distances[:, 0]
    return estimated, nearest_distance, valid


def resolve_overlapping_footprint_matches(
    point_indices,
    footprint_indices,
    footprint_areas: list[float],
):
    """Assign each point to one deterministic, most-specific footprint.

    If a point falls inside multiple selected polygons, choose the smallest
    footprint area. Ties are resolved by stable footprint index. NumPy arrays
    use a vectorized lexicographic sort to keep million-point chunks bounded;
    plain lists use a dependency-free path for standard-library tests.
    """
    if len(point_indices) != len(footprint_indices):
        raise ValueError("Point and footprint match arrays must have equal lengths.")
    if len(point_indices) == 0:
        return [], [], 0, 0

    if hasattr(point_indices, "dtype") and hasattr(footprint_indices, "dtype"):
        import numpy as np

        point_array = np.asarray(point_indices, dtype=np.int64)
        footprint_array = np.asarray(footprint_indices, dtype=np.int64)
        areas = np.asarray(footprint_areas, dtype=np.float64)
        order = np.lexsort((footprint_array, areas[footprint_array], point_array))
        ordered_points = point_array[order]
        group_starts_mask = np.empty(len(order), dtype=bool)
        group_starts_mask[0] = True
        group_starts_mask[1:] = ordered_points[1:] != ordered_points[:-1]
        selected_order = order[group_starts_mask]
        group_starts = np.flatnonzero(group_starts_mask)
        group_sizes = np.diff(np.append(group_starts, len(order)))
        return (
            point_array[selected_order],
            footprint_array[selected_order],
            int(len(order) - len(selected_order)),
            int(np.count_nonzero(group_sizes > 1)),
        )

    matches = sorted(
        (
            int(point_index),
            float(footprint_areas[int(footprint_index)]),
            int(footprint_index),
        )
        for point_index, footprint_index in zip(point_indices, footprint_indices)
    )
    assigned_points: list[int] = []
    assigned_footprints: list[int] = []
    duplicate_matches = 0
    overlapping_points = 0
    current_point = None
    matches_for_point = 0
    for point_index, _area, footprint_index in matches:
        if point_index != current_point:
            if matches_for_point > 1:
                overlapping_points += 1
            current_point = point_index
            matches_for_point = 0
            assigned_points.append(point_index)
            assigned_footprints.append(footprint_index)
        matches_for_point += 1
        if matches_for_point > 1:
            duplicate_matches += 1
    if matches_for_point > 1:
        overlapping_points += 1
    return assigned_points, assigned_footprints, duplicate_matches, overlapping_points

def extract_footprint_returns(
    tile_paths: list[Path],
    footprints: list[dict],
    ground_tree,
    ground_z,
    bounds: tuple[float, float, float, float],
    chunk_size: int,
    max_ground_distance_meters: float,
) -> tuple[list[dict], dict]:
    import laspy
    import numpy as np
    from shapely import points
    from shapely.strtree import STRtree

    geometries = [item["geometry"] for item in footprints]
    footprint_tree = STRtree(geometries)
    count = len(footprints)
    candidate_counts = np.zeros(count, dtype=np.uint64)
    referenced_counts = np.zeros(count, dtype=np.uint64)
    negative_height_counts = np.zeros(count, dtype=np.uint64)
    positive_height_counts = np.zeros(count, dtype=np.uint64)
    height_samples = [[] for _ in range(count)]
    ground_distance_samples = [[] for _ in range(count)]
    total_class1_first_returns = 0
    total_point_matches = 0
    duplicate_point_matches = 0
    overlapping_point_count = 0
    footprint_areas = [float(item["footprintAreaSquareMeters"]) for item in footprints]

    min_x, min_y, max_x, max_y = bounds
    for tile_path in tile_paths:
        with laspy.open(tile_path) as reader:
            for chunk in reader.chunk_iterator(chunk_size):
                classes = np.asarray(chunk.classification, dtype=np.uint8)
                returns = np.asarray(chunk.return_number, dtype=np.uint8)
                mask = (
                    (classes == 1)
                    & (returns == 1)
                    & ~np.asarray(chunk.withheld, dtype=bool)
                    & ~np.asarray(chunk.overlap, dtype=bool)
                    & ~np.asarray(chunk.synthetic, dtype=bool)
                )
                if not np.any(mask):
                    continue
                x = np.asarray(chunk.x, dtype=np.float64)[mask]
                y = np.asarray(chunk.y, dtype=np.float64)[mask]
                z = np.asarray(chunk.z, dtype=np.float64)[mask]
                inside = (
                    (x >= min_x) & (x < max_x)
                    & (y >= min_y) & (y < max_y)
                )
                if not np.any(inside):
                    continue
                x, y, z = x[inside], y[inside], z[inside]
                total_class1_first_returns += len(x)
                point_geometries = points(x, y)
                matches = footprint_tree.query(point_geometries, predicate="within")
                if matches.size == 0:
                    continue

                raw_point_indices = matches[0]
                raw_footprint_indices = matches[1]
                total_point_matches += len(raw_point_indices)
                (
                    assigned_point_indices,
                    assigned_footprint_indices,
                    duplicate_matches,
                    overlapping_points,
                ) = resolve_overlapping_footprint_matches(
                    raw_point_indices,
                    raw_footprint_indices,
                    footprint_areas,
                )
                duplicate_point_matches += duplicate_matches
                overlapping_point_count += overlapping_points
                point_indices = np.asarray(assigned_point_indices, dtype=np.int64)
                footprint_indices = np.asarray(assigned_footprint_indices, dtype=np.int64)
                candidate_counts += np.bincount(footprint_indices, minlength=count).astype(np.uint64)

                query_xy = np.column_stack((x[point_indices], y[point_indices]))
                estimated_ground, nearest_distance, valid_ground = interpolate_ground(
                    ground_tree,
                    ground_z,
                    query_xy,
                    max_distance_meters=max_ground_distance_meters,
                )
                above_ground = z[point_indices] - estimated_ground
                valid_ground &= np.isfinite(above_ground)
                referenced_counts += np.bincount(
                    footprint_indices[valid_ground], minlength=count
                ).astype(np.uint64)
                positive = valid_ground & (above_ground > 0)
                negative = valid_ground & (above_ground <= 0)
                positive_height_counts += np.bincount(
                    footprint_indices[positive], minlength=count
                ).astype(np.uint64)
                negative_height_counts += np.bincount(
                    footprint_indices[negative], minlength=count
                ).astype(np.uint64)

                for footprint_index in np.unique(footprint_indices):
                    in_footprint = footprint_indices == footprint_index
                    valid = in_footprint & valid_ground
                    if np.any(valid):
                        height_samples[int(footprint_index)].append(
                            above_ground[valid].astype(np.float32)
                        )
                        ground_distance_samples[int(footprint_index)].append(
                            nearest_distance[valid].astype(np.float32)
                        )

    audit = []
    for index, footprint in enumerate(footprints):
        heights = (
            np.concatenate(height_samples[index]).astype(np.float64)
            if height_samples[index] else np.empty(0, dtype=np.float64)
        )
        positive_heights = heights[heights > 0]
        distances = (
            np.concatenate(ground_distance_samples[index]).astype(np.float64)
            if ground_distance_samples[index] else np.empty(0, dtype=np.float64)
        )
        p50 = float(np.percentile(positive_heights, 50)) if len(positive_heights) else None
        p90 = float(np.percentile(positive_heights, 90)) if len(positive_heights) else None
        p95 = float(np.percentile(positive_heights, 95)) if len(positive_heights) else None
        nearest_median = float(np.median(distances)) if len(distances) else None
        nearest_p95 = float(np.percentile(distances, 95)) if len(distances) else None
        source_height = footprint["sourceHeightMeters"]
        source_height_valid = footprint["sourceHeightUsableForComparison"]
        enough_points = int(referenced_counts[index]) >= 20 and len(positive_heights) >= 20

        audit_item = {
            key: value
            for key, value in footprint.items()
            if key != "geometry"
        }
        audit_item.update({
            "candidateFirstReturnClass1PointCount": int(candidate_counts[index]),
            "groundReferencedPointCount": int(referenced_counts[index]),
            "groundReferenceCoveragePercent": round(
                100.0 * referenced_counts[index] / candidate_counts[index], 3
            ) if candidate_counts[index] else 0.0,
            "positiveAboveGroundPointCount": int(positive_height_counts[index]),
            "nonPositiveAboveGroundPointCount": int(negative_height_counts[index]),
            "candidatePointsPerSquareMeter": round(
                candidate_counts[index] / footprint["footprintAreaSquareMeters"], 4
            ) if footprint["footprintAreaSquareMeters"] else None,
            "heightAboveGroundP50Meters": round(p50, 3) if p50 is not None else None,
            "heightAboveGroundP90Meters": round(p90, 3) if p90 is not None else None,
            "heightAboveGroundP95Meters": round(p95, 3) if p95 is not None else None,
            "nearestGroundDistanceMedianMeters": round(nearest_median, 3) if nearest_median is not None else None,
            "nearestGroundDistanceP95Meters": round(nearest_p95, 3) if nearest_p95 is not None else None,
            "sourceHeightComparisonEligible": bool(source_height_valid and enough_points),
            "p95MinusSourceHeightMeters": round(p95 - source_height, 3) if source_height_valid and p95 is not None else None,
            "p90MinusSourceHeightMeters": round(p90 - source_height, 3) if source_height_valid and p90 is not None else None,
        })
        audit.append(audit_item)

    return audit, {
        "class1FirstReturnPointCountInAnalysisBounds": int(total_class1_first_returns),
        "pointToFootprintMatchCount": int(total_point_matches),
        "duplicatePointToFootprintMatches": int(duplicate_point_matches),
        "pointsMatchingMultipleFootprints": int(overlapping_point_count),
        "uniqueCandidatePointsInsideFootprints": int(np.sum(candidate_counts)),
        "candidatePointsInsideFootprints": int(np.sum(candidate_counts)),
        "overlapAssignment": "Each point is assigned once to the smallest containing footprint; equal-area ties use stable footprint order.",
        "groundReferencedCandidatePoints": int(np.sum(referenced_counts)),
        "candidatePointsWithoutGroundReferenceWithinLimit": int(np.sum(candidate_counts) - np.sum(referenced_counts)),
        "maxGroundDistanceMeters": max_ground_distance_meters,
        "groundInterpolation": "Inverse-distance weighted z from the nearest four valid 2 m class-2 ground grid cells.",
        "candidateFilter": "LAS class 1, first return only; withheld, overlap, and synthetic flags excluded.",
    }


def _numeric_summary(values: list[float]) -> dict | None:
    import numpy as np

    clean = np.asarray([value for value in values if value is not None and math.isfinite(float(value))], dtype=np.float64)
    if len(clean) == 0:
        return None
    return {
        "count": int(len(clean)),
        "minimum": round(float(np.min(clean)), 3),
        "median": round(float(np.median(clean)), 3),
        "p90": round(float(np.percentile(clean, 90)), 3),
        "p95": round(float(np.percentile(clean, 95)), 3),
        "maximum": round(float(np.max(clean)), 3),
    }


def run_experiment(
    inventory_path: Path,
    point_summary_path: Path,
    output_path: Path,
    release: str,
    chunk_size: int,
    ground_cell_size_meters: float,
    max_ground_distance_meters: float,
) -> dict:
    import laspy
    import numpy as np
    from pyproj import Transformer
    from shapely.geometry import box
    from shapely.ops import unary_union

    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    point_summary = json.loads(point_summary_path.read_text(encoding="utf-8"))
    candidate = inventory["candidateResourceInspections"][0]
    tiles = candidate["vpcInventory"]["intersectingTiles"]
    point_tiles = {tile["id"]: tile for tile in point_summary["tiles"]}
    tile_bounds = [
        (
            float(tile["projectedBbox"][0]),
            float(tile["projectedBbox"][1]),
            float(tile["projectedBbox"][3]),
            float(tile["projectedBbox"][4]),
        )
        for tile in tiles
    ]
    tile_union = unary_union([box(*bounds) for bounds in tile_bounds])
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:6344", always_xy=True)
    aoi_wgs84 = box(AOI["west"], AOI["south"], AOI["east"], AOI["north"])
    from shapely import transform as transform_geometry
    aoi_projected = transform_geometry(aoi_wgs84, transformer.transform, interleaved=False)
    analysis_area = aoi_projected.buffer(25.0).intersection(tile_union)
    if analysis_area.is_empty:
        raise RuntimeError("The projected AOI does not intersect the approved LiDAR tile union.")
    analysis_bounds = tuple(float(value) for value in analysis_area.bounds)

    building_records, _ = query_feature_type("building", release, (
        AOI["west"], AOI["south"], AOI["east"], AOI["north"]
    ))
    part_records, _ = query_feature_type("building_part", release, (
        AOI["west"], AOI["south"], AOI["east"], AOI["north"]
    ))
    footprints, skipped_footprints, footprint_summary = build_analysis_footprints(
        building_records,
        part_records,
        analysis_area,
        transformer,
    )
    if not footprints:
        raise RuntimeError("No valid Overture analysis footprints intersect the approved AOI.")

    with tempfile.TemporaryDirectory(prefix="stl-roof-extraction-") as temporary:
        temporary_path = Path(temporary)
        tile_paths = []
        download_results = []
        for tile in tiles:
            suffix = "_".join(tile["id"].split("_")[-2:])
            expected_summary = point_tiles.get(suffix)
            if expected_summary is None:
                raise ValueError("Point inventory summary has no checksum for tile {}".format(suffix))
            local_path = temporary_path / (suffix + ".laz")
            download = download_tile(
                tile["dataUrl"],
                local_path,
                int(tile["availability"]["contentLength"]),
            )
            if download["sha256"] != expected_summary["sha256"]:
                raise ValueError("LAZ SHA-256 differs from the validated point inventory for {}".format(suffix))
            tile_paths.append(local_path)
            download_results.append({
                "tile": suffix,
                "bytes": download["bytes"],
                "sha256": download["sha256"],
            })

        ground_tree, ground_z, ground_summary = build_ground_grid(
            tile_paths,
            analysis_bounds,
            ground_cell_size_meters,
            chunk_size,
        )
        footprint_audit, extraction_summary = extract_footprint_returns(
            tile_paths,
            footprints,
            ground_tree,
            ground_z,
            analysis_bounds,
            chunk_size,
            max_ground_distance_meters,
        )

    minimum_comparison_points = 20
    eligible = [
        item for item in footprint_audit
        if item["sourceHeightComparisonEligible"]
        and item["p95MinusSourceHeightMeters"] is not None
    ]
    eligible_p95_errors = [item["p95MinusSourceHeightMeters"] for item in eligible]
    eligible_p90_errors = [item["p90MinusSourceHeightMeters"] for item in eligible if item["p90MinusSourceHeightMeters"] is not None]
    arch_parts = [
        item for item in footprint_audit
        if item["featureType"] == "building_part"
        and item["parentBuildingId"] == "a185e8da-ec77-4bbb-bb7e-55b882691d51"
    ]
    report = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "provider": "USGS 3DEP 2017 LiDAR and Overture Maps Foundation",
        "overtureRelease": release,
        "horizontalCRS": "EPSG:6344",
        "verticalCRS": "EPSG:5703 / NAVD88 height using GEOID12B",
        "aoiWgs84": AOI,
        "analysisAreaBoundsMeters": {
            "minX": analysis_bounds[0],
            "minY": analysis_bounds[1],
            "maxX": analysis_bounds[2],
            "maxY": analysis_bounds[3],
        },
        "source": {
            "project": candidate["project"],
            "workunit": candidate["workunit"],
            "tileCount": len(tiles),
            "downloadedTiles": download_results,
            "pointInventorySummary": str(point_summary_path),
        },
        "footprints": {
            "parentFeatureCount": len(building_records),
            "buildingPartFeatureCount": len(part_records),
            **footprint_summary,
            "skipped": skipped_footprints,
        },
        "groundModel": ground_summary,
        "extraction": extraction_summary,
        "heightComparison": {
            "minimumReferencedPointsPerFootprint": minimum_comparison_points,
            "eligibleFootprintCount": len(eligible),
            "p95MinusOvertureHeightMeters": _numeric_summary(eligible_p95_errors),
            "p90MinusOvertureHeightMeters": _numeric_summary(eligible_p90_errors),
            "archBuildingPartCount": len(arch_parts),
            "archBuildingPartsWithAtLeast20GroundReferencedReturns": sum(
                1 for item in arch_parts if item["groundReferencedPointCount"] >= minimum_comparison_points
            ),
            "archBuildingPartHeightSamples": arch_parts,
        },
        "footprintAudit": footprint_audit,
        "method": {
            "groundModel": "Mean class-2 z per 2 m grid cell; nearest four cells inverse-distance weighted; 15 m maximum default distance.",
            "candidateReturns": "LAS class 1 first returns inside source-linked Overture footprints; overlap, withheld, and synthetic points excluded.",
            "parentPartPolicy": "Use building parts instead of their parent footprint whenever at least one part geometry is present; otherwise use the parent.",
            "heightStatistics": "Positive candidate z minus interpolated ground p50/p90/p95; experimental and not production building heights.",
            "limitations": [
                "LAS class 1 is unclassified and may include vegetation or other above-ground objects; footprint containment does not prove a point is on a roof.",
                "The ground model is derived from the same 2017 LiDAR acquisition and is an interpolation, not independent survey control.",
                "Overture geometry is source-linked to OSM; the prior OSM/Overture geometry comparison is not independent positional validation.",
                "Explicit Overture heights are mixed-source attributes and are comparison references, not ground truth.",
                "The result is a feasibility experiment only. Do not publish these candidate heights as authoritative or use them in production until landmark and per-building QA passes.",
            ],
            "rawSourceRetention": "LAZ files are downloaded to a temporary directory, checksummed against the validated inventory, and deleted after processing. No raw points or geometries are uploaded.",
        },
        "processingVersions": {
            "laspy": package_version("laspy"),
            "lazrs": package_version("lazrs"),
            "numpy": np.__version__,
            "scipy": package_version("scipy"),
            "shapely": package_version("shapely"),
            "pyproj": package_version("pyproj"),
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("LiDAR roof candidate report written to {}".format(output_path))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", default="research/results/usgs-2017-arch-aoi-vpc-inventory.json")
    parser.add_argument("--point-summary", default="research/results/usgs-2017-lidar-point-inventory-summary.json")
    parser.add_argument("--release", default=OVERTURE_RELEASE)
    parser.add_argument("--output", default="artifacts/usgs-2017-footprint-roof-candidates.json")
    parser.add_argument("--chunk-size", type=int, default=POINT_CHUNK_SIZE)
    parser.add_argument("--ground-cell-size", type=float, default=2.0)
    parser.add_argument("--max-ground-distance", type=float, default=15.0)
    args = parser.parse_args()
    if args.chunk_size < 10_000:
        parser.error("--chunk-size must be at least 10,000 points")
    if args.ground_cell_size <= 0 or args.max_ground_distance <= 0:
        parser.error("Ground grid cell size and maximum ground distance must be positive")
    run_experiment(
        Path(args.inventory),
        Path(args.point_summary),
        Path(args.output),
        args.release,
        args.chunk_size,
        args.ground_cell_size,
        args.max_ground_distance,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
