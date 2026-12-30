#!/usr/bin/env python3
"""Compare the preview NoData OSM water mask with USGS 3DHP waterbodies.

Build-time research only. Queries the public USGS 3DHP Waterbody layer, saves
the exact returned geometry and metadata, and compares it with the OSM mask.
No runtime assets are changed.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from pyproj.enums import TransformDirection
import numpy as np
import shapely
from shapely.affinity import translate
from shapely.geometry import Polygon, box, mapping, shape
from shapely.ops import transform as transform_geometry, unary_union

from scripts.world.coordinate_transform import build_transform

SERVICE_LAYER = "https://3dhp.nationalmap.gov/arcgis/rest/services/usgs_3dhp_all/FeatureServer/60"
FIELDS = "OBJECTID,id3dhp,featuredate,mainstemid,gnisid,gnisidlabel,featuretype,featuretypelabel,workunitid,areasqkm"
MAX_IDS_PER_REQUEST = 500


class HydrographyAuditError(ValueError):
    """Raised when the authoritative waterbody query cannot be verified."""


def _request_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    query = urllib.parse.urlencode({key: str(value) for key, value in params.items()})
    request = urllib.request.Request(
        f"{url}?{query}",
        headers={"User-Agent": "STL-world-data-research/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            if response.status != 200:
                raise HydrographyAuditError(f"USGS 3DHP returned HTTP {response.status}")
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
        raise HydrographyAuditError(f"USGS 3DHP query failed: {error}") from error
    if not isinstance(payload, dict) or payload.get("error"):
        raise HydrographyAuditError(f"USGS 3DHP returned an error payload: {payload.get('error') if isinstance(payload, dict) else 'invalid JSON root'}")
    return payload


def _feature_polygon(feature: dict[str, Any]):
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict):
        raise HydrographyAuditError("3DHP feature has no geometry")
    if geometry.get("type") in {"Polygon", "MultiPolygon"}:
        result = shape(geometry)
    else:
        raise HydrographyAuditError(f"unsupported 3DHP geometry type: {geometry.get('type')}")
    if result.is_empty or not result.is_valid:
        raise HydrographyAuditError("3DHP returned an empty or invalid waterbody polygon")
    return result


def _query_waterbodies(bounds_lonlat: tuple[float, float, float, float]) -> list[dict[str, Any]]:
    xmin, ymin, xmax, ymax = bounds_lonlat
    spatial = {
        "xmin": xmin,
        "ymin": ymin,
        "xmax": xmax,
        "ymax": ymax,
        "spatialReference": {"wkid": 4326},
    }
    base = {
        "where": "1=1",
        "geometry": json.dumps(spatial, separators=(",", ":")),
        "geometryType": "esriGeometryEnvelope",
        "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
        "returnIdsOnly": "true",
        "returnGeometry": "false",
        "f": "json",
    }
    ids_payload = _request_json(f"{SERVICE_LAYER}/query", base)
    object_ids = ids_payload.get("objectIds") or []
    if not isinstance(object_ids, list) or any(isinstance(value, bool) or not isinstance(value, int) for value in object_ids):
        raise HydrographyAuditError("3DHP returned an invalid objectIds collection")
    object_ids = sorted(set(object_ids))
    features: list[dict[str, Any]] = []
    for start in range(0, len(object_ids), MAX_IDS_PER_REQUEST):
        chunk = object_ids[start:start + MAX_IDS_PER_REQUEST]
        payload = _request_json(
            f"{SERVICE_LAYER}/query",
            {
                "objectIds": ",".join(str(value) for value in chunk),
                "outFields": FIELDS,
                "returnGeometry": "true",
                "outSR": 4326,
                "f": "geojson",
            },
        )
        batch = payload.get("features")
        if not isinstance(batch, list):
            raise HydrographyAuditError("3DHP feature response is missing features")
        features.extend(batch)
    if len(features) != len(object_ids):
        raise HydrographyAuditError(f"3DHP returned {len(features)} features for {len(object_ids)} object IDs")
    return features


def _audit_grid_overlap(
    preview_header_path: Path,
    candidate_grid_path: Path,
    osm_union,
    hydro_union,
) -> dict[str, Any]:
    header_bytes = preview_header_path.read_bytes()
    header = json.loads(header_bytes)
    width, height = int(header["width"]), int(header["height"])
    if width <= 0 or height <= 0:
        raise HydrographyAuditError("preview terrain grid dimensions are invalid")
    original_path = preview_header_path.parent / header["data_file"]
    original_compressed = original_path.read_bytes()
    if hashlib.sha256(original_compressed).hexdigest() != header["data_gzip_sha256"]:
        raise HydrographyAuditError("preview terrain compressed checksum mismatch")
    original_raw = gzip.decompress(original_compressed)
    if hashlib.sha256(original_raw).hexdigest() != header["data_sha256"]:
        raise HydrographyAuditError("preview terrain uncompressed checksum mismatch")
    original = np.frombuffer(original_raw, dtype="<f4")
    if original.size != width * height:
        raise HydrographyAuditError("preview terrain grid byte count does not match dimensions")
    original = original.reshape((height, width))

    candidate_raw = gzip.decompress(candidate_grid_path.read_bytes())
    candidate = np.frombuffer(candidate_raw, dtype="<f4")
    if candidate.size != width * height:
        raise HydrographyAuditError("candidate terrain grid byte count does not match preview dimensions")
    candidate = candidate.reshape((height, width))
    original_nodata = ~np.isfinite(original)
    candidate_filled = original_nodata & np.isfinite(candidate)
    remaining_nodata = original_nodata & ~np.isfinite(candidate)
    if int(np.count_nonzero(original_nodata)) != int(header["no_data_count"]):
        raise HydrographyAuditError("preview terrain NoData count does not match its header")

    rows, cols = np.indices((height, width))
    east = float(header["origin_east"]) + cols * float(header["spacing_east"])
    north = float(header["origin_north"]) - rows * float(header["spacing_north"])
    points = shapely.points(east, north)
    osm_mask = shapely.covers(osm_union, points) if osm_union is not None else np.zeros((height, width), dtype=bool)
    hydro_mask = shapely.covers(hydro_union, points) if hydro_union is not None else np.zeros((height, width), dtype=bool)
    osm_only = osm_union.difference(hydro_union) if osm_union is not None and hydro_union is not None else None
    hydro_only = hydro_union.difference(osm_union) if osm_union is not None and hydro_union is not None else None
    osm_only_mask = shapely.covers(osm_only, points) if osm_only is not None and not osm_only.is_empty else np.zeros((height, width), dtype=bool)
    hydro_only_mask = shapely.covers(hydro_only, points) if hydro_only is not None and not hydro_only.is_empty else np.zeros((height, width), dtype=bool)

    def counts(mask: np.ndarray) -> dict[str, int]:
        return {
            "original_nodata_nodes_inside": int(np.count_nonzero(original_nodata & mask)),
            "candidate_filled_nodes_inside": int(np.count_nonzero(candidate_filled & mask)),
            "remaining_nodata_nodes_inside": int(np.count_nonzero(remaining_nodata & mask)),
        }

    return {
        "preview_header_sha256": hashlib.sha256(header_bytes).hexdigest(),
        "candidate_grid_sha256": hashlib.sha256(candidate_grid_path.read_bytes()).hexdigest(),
        "grid_shape": [height, width],
        "original_nodata_nodes": int(np.count_nonzero(original_nodata)),
        "candidate_filled_nodes": int(np.count_nonzero(candidate_filled)),
        "remaining_nodata_nodes": int(np.count_nonzero(remaining_nodata)),
        "osm_water_polygon": counts(osm_mask),
        "usgs_3dhp_water_polygon": counts(hydro_mask),
        "osm_only_difference": counts(osm_only_mask),
        "usgs_3dhp_only_difference": counts(hydro_only_mask),
        "candidate_filled_nodes_inside_any_usgs_3dhp_water": int(
            np.count_nonzero(candidate_filled & hydro_mask)
        ),
        "policy_result": (
            "passed_no_candidate_fill_overlaps_3dhp_water"
            if not np.any(candidate_filled & hydro_mask)
            else "review_required_candidate_fill_overlaps_3dhp_water"
        ),
        "boundary_rule": "polygon covers grid-node centres; boundary points count as water",
    }


def audit_3dhp_water_mask(\n    osm_snapshot_path: Path, grid_dir: Path, output_path: Path,\n    preview_header_path: Path | None = None, candidate_grid_path: Path | None = None,\n) -> dict[str, Any]:
    snapshot_bytes = osm_snapshot_path.read_bytes()
    snapshot = json.loads(snapshot_bytes)
    if snapshot.get("schema_version") != "1.0.0" or snapshot.get("license") != "ODbL-1.0":
        raise HydrographyAuditError("OSM water-mask snapshot schema/license is invalid")
    frame = snapshot.get("coordinate_reference") or {}
    if frame.get("crs") != "EPSG:6344-local-preview-frame":
        raise HydrographyAuditError("OSM water-mask snapshot coordinate frame is invalid")
    anchor_e = float(frame["anchor_easting"])
    anchor_n = float(frame["anchor_northing"])
    bounds = snapshot["no_data_region_local_m"]
    region = box(bounds["east_min"], bounds["north_min"], bounds["east_max"], bounds["north_max"])
    world_bounds = (
        anchor_e + bounds["east_min"],
        anchor_n + bounds["north_min"],
        anchor_e + bounds["east_max"],
        anchor_n + bounds["north_max"],
    )
    transformer, _source_crs = build_transform("OGC:CRS84", grid_dir=str(grid_dir))
    grid_manifest = Path(__file__).resolve().parents[2] / "research" / "NADCON5_GRID_MANIFEST.json"
    grid_manifest_sha256 = hashlib.sha256(grid_manifest.read_bytes()).hexdigest()
    world_corners = [
        (world_bounds[0], world_bounds[1]),
        (world_bounds[0], world_bounds[3]),
        (world_bounds[2], world_bounds[1]),
        (world_bounds[2], world_bounds[3]),
    ]
    lon, lat = transformer.transform(
        [point[0] for point in world_corners],
        [point[1] for point in world_corners],
        direction=TransformDirection.INVERSE,
        errcheck=True,
    )
    query_bounds = (min(lon), min(lat), max(lon), max(lat))
    features = _query_waterbodies(query_bounds)

    local_features = []
    for feature in features:
        polygon_wgs84 = _feature_polygon(feature)
        projected = transform_geometry(transformer.transform, polygon_wgs84)
        local = translate(projected, xoff=-anchor_e, yoff=-anchor_n)
        clipped = local.intersection(region)
        if clipped.is_empty or clipped.area <= 0:
            continue
        if not clipped.is_valid:
            raise HydrographyAuditError("3DHP polygon clipping produced invalid geometry")
        attributes = feature.get("properties") or {}
        local_features.append({
            "object_id": attributes.get("OBJECTID"),
            "id3dhp": attributes.get("id3dhp"),
            "gnis_id": attributes.get("gnisid"),
            "name": attributes.get("gnisidlabel"),
            "feature_type": attributes.get("featuretype"),
            "feature_type_label": attributes.get("featuretypelabel"),
            "workunit_id": attributes.get("workunitid"),
            "feature_date": attributes.get("featuredate"),
            "area_sq_km": attributes.get("areasqkm"),
            "intersection_area_m2": float(clipped.area),
            "geometry_local_m": mapping(clipped),
        })
    hydro_union = unary_union([shape(item["geometry_local_m"]) for item in local_features]) if local_features else None
    osm_features = snapshot.get("water_features") or []
    osm_geometries = [shape(item["geometry"]) for item in osm_features if item.get("geometry")]
    osm_union = unary_union(osm_geometries) if osm_geometries else None
    hydro_area = float(hydro_union.area) if hydro_union is not None else 0.0
    osm_area = float(osm_union.area) if osm_union is not None else 0.0
    overlap = float(hydro_union.intersection(osm_union).area) if hydro_union is not None and osm_union is not None else 0.0
    hydro_only = float(hydro_union.difference(osm_union).area) if hydro_union is not None else 0.0
    osm_only = float(osm_union.difference(hydro_union).area) if osm_union is not None else 0.0
    union_area = float(hydro_union.union(osm_union).area) if hydro_union is not None and osm_union is not None else hydro_area + osm_area
    grid_overlap = None
    if preview_header_path is not None or candidate_grid_path is not None:
        if preview_header_path is None or candidate_grid_path is None:
            raise HydrographyAuditError("preview header and candidate grid must be supplied together")
        grid_overlap = _audit_grid_overlap(preview_header_path, candidate_grid_path, osm_union, hydro_union)
    result = {
        "schema_version": "1.0.0",
        "status": "completed",
        "research_only": True,
        "source": {
            "agency": "U.S. Geological Survey",
            "program": "3D Hydrography Program",
            "service": SERVICE_LAYER,
            "service_refresh": "2026-09-04",
            "layer_id": 60,
            "layer_name": "Waterbody",
            "license": "open and non-proprietary",
            "attribution": "U.S. Geological Survey",
            "query_bounds_wgs84": list(query_bounds),
            "query_object_id_count": len(features),
            "coordinate_transform": {
                "operation": transformer.description,
                "accuracy_m": transformer.accuracy if transformer.accuracy is not None and transformer.accuracy >= 0 else None,
                "grid_manifest_sha256": grid_manifest_sha256,
            },
        },
        "osm_snapshot_sha256": hashlib.sha256(snapshot_bytes).hexdigest(),
        "coordinate_reference": frame,
        "region_local_m": bounds,
        "waterbody_feature_count_intersecting_region": len(local_features),
        "waterbodies": local_features,
        "comparison": {
            "osm_polygon_area_m2": osm_area,
            "usgs_3dhp_polygon_area_m2": hydro_area,
            "intersection_area_m2": overlap,
            "usgs_3dhp_only_area_m2": hydro_only,
            "osm_only_area_m2": osm_only,
            "intersection_over_union": overlap / union_area if union_area else 1.0,
            "interpretation": "Area agreement is a geometric comparison, not proof that either dataset fully captures all water or breaklines.",
        },
        "grid_node_overlap_audit": grid_overlap,\n        "safety": [
            "3DHP is the independent hydrography cross-check; it may combine EDH and legacy NHD sources depending on coverage.",
            "No candidate water mask is automatically replaced by this result.",
            "No runtime, production terrain, road assets, or deployment are changed.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm-snapshot", type=Path, required=True)
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("artifacts/terrain-3dhp-water-mask-audit.json"))\n    parser.add_argument("--preview-header", type=Path, default=Path("public/data/terrain-preview.ce4b89f810288e4f.json"))\n    parser.add_argument("--candidate-grid", type=Path, default=Path("artifacts/candidate-terrain-preview.bin.gz"))
    args = parser.parse_args()
    result = audit_3dhp_water_mask(args.osm_snapshot, args.grid_dir, args.output, args.preview_header, args.candidate_grid)
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
