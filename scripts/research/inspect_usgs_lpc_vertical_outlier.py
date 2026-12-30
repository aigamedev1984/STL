#!/usr/bin/env python3
"""Inspect classified USGS 3DEP point returns at the OPR/preview outlier clusters.

The LAZ tile is downloaded to a temporary directory and is never committed or
uploaded. Only source provenance, classification counts, and elevation
statistics are retained. This is a research-only diagnostic.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
from pyproj import CRS
from pyproj.enums import TransformDirection
from shapely.geometry import Point, box
from shapely.ops import unary_union

from scripts.research.query_usgs_lidar import fetch_features, load_aoi
from scripts.research.inspect_usgs_lidar_resources import DirectoryLinkParser
from scripts.world.coordinate_transform import build_transform

USER_AGENT = "STL-3D-Explorer-Research/1.0"
METRES_PER_US_SURVEY_FOOT = 0.30480060960121924
MAX_DOWNLOAD_BYTES = 500_000_000
DOWNLOAD_CHUNK_BYTES = 1024 * 1024
POINT_CHUNK_SIZE = 500_000
CLUSTER_RADIUS_M = 20.0
POINT_RADIUS_M = 5.0


def _tile_id_from_outliers(outliers: list[dict]) -> str:
    tiles = sorted({str(item.get("tile", "")) for item in outliers})
    if len(tiles) != 1:
        raise ValueError(f"outlier points must resolve to one OPR tile, got {tiles}")
    match = re.search(r"_(\d{4}_\d{4})\.tif$", tiles[0], re.IGNORECASE)
    if not match:
        raise ValueError(f"unable to derive tile ID from source OPR tile name: {tiles[0]}")
    return match.group(1)


def _select_workunit(features: list[dict], expected_workunit_id: str) -> dict:
    matches = []
    for feature in features:
        attributes = feature.get("attributes") or {}
        if str(attributes.get("workunit_id", "")) == expected_workunit_id:
            matches.append(attributes)
    unique = {
        (item.get("lpc_link"), item.get("horiz_crs"), item.get("geoid")): item
        for item in matches
    }
    if len(unique) != 1:
        raise ValueError(
            f"expected one USGS 3DEP point-cloud work unit {expected_workunit_id}, "
            f"found {len(unique)} unique source records"
        )
    selected = next(iter(unique.values()))
    if not selected.get("lpc_link"):
        raise ValueError("USGS 3DEP index record has no point-cloud directory link")
    return selected


def _select_tile(files: list[dict], tile_id: str) -> dict:
    matches = [
        item for item in files
        if tile_id in str(item.get("name", "")) and str(item.get("name", "")).lower().endswith(".laz")
    ]
    if len(matches) != 1:
        raise ValueError(
            f"expected one LAZ tile matching {tile_id}, found "
            f"{[item.get('name') for item in matches]}"
        )
    return matches[0]


def _request_directory_bytes(url: str, limit: int = 5_000_000) -> bytes:
    request = Request(
        url,
        headers={"Accept": "application/xml,text/html,*/*", "User-Agent": USER_AGENT},
    )
    for attempt in range(5):
        try:
            with urlopen(request, timeout=60) as response:
                payload = response.read(limit + 1)
            if len(payload) > limit:
                raise ValueError("USGS point-cloud directory listing exceeded the size limit")
            return payload
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 4:
                raise
            time.sleep(_retry_delay(error, attempt))
        except (URLError, TimeoutError):
            if attempt == 4:
                raise
            time.sleep(min(2 ** (attempt + 1), 30))
    raise RuntimeError("USGS point-cloud directory request retry budget exhausted")


def _find_tile_in_directory_tree(directory_url: str, tile_id: str) -> tuple[dict, list[str]]:
    base = urlparse(directory_url)
    queue = [(directory_url.rstrip("/") + "/", 0)]
    visited: list[str] = []
    directory_children: dict[str, list[str]] = {}
    matches = []
    seen_urls = set()
    while queue and len(visited) < 10:
        current, depth = queue.pop(0)
        if current in seen_urls:
            continue
        seen_urls.add(current)
        visited.append(current)
        html = _request_directory_bytes(current, limit=5_000_000).decode("utf-8", errors="replace")
        parser = DirectoryLinkParser()
        parser.feed(html)
        child_names = []
        for href in parser.links:
            absolute = urljoin(current, href)
            parsed = urlparse(absolute)
            if parsed.netloc != base.netloc or not parsed.path.startswith(base.path):
                continue
            name = unquote(parsed.path.rstrip("/").rsplit("/", 1)[-1])
            if not name or name in (".", ".."):
                continue
            if href.endswith("/"):
                child_names.append(name)
                relevant_directory = any(
                    token in name.lower()
                    for token in ("laz", "las", "dist_3", "3_2019", "block_2_west", "west")
                )
                if depth < 3 and relevant_directory and absolute not in seen_urls:
                    queue.append((absolute.rstrip("/") + "/", depth + 1))
                continue
            if tile_id in name and parsed.path.lower().endswith((".laz", ".las")):
                matches.append({"name": name, "url": absolute})
        directory_children[current] = sorted(child_names)
    print(json.dumps({
        "point_cloud_directory_root": directory_url,
        "searched_directories": visited,
        "child_directories": directory_children,
        "matching_tile_names": [item["name"] for item in matches],
    }, sort_keys=True))
    if len(matches) != 1:
        raise ValueError(
            f"expected one point-cloud tile matching {tile_id}; found "
            f"{[item['name'] for item in matches]} after inspecting {visited}"
        )
    return matches[0], visited

def _select_preview_source_tile(
    inventory_path: Path,
    outliers: list[dict],
    preview_header: dict,
) -> dict:
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    frame = preview_header["preview_frame"]
    anchor_e = float(frame["anchor_easting"])
    anchor_n = float(frame["anchor_northing"])
    points = [
        (
            anchor_e + float(item["local_east_m"]),
            anchor_n + float(item["local_north_m"]),
        )
        for item in outliers
    ]
    tiles = []
    for inspection in inventory.get("candidateResourceInspections", []):
        tiles.extend((inspection.get("vpcInventory") or {}).get("intersectingTiles", []))
    matches = []
    for tile in tiles:
        bounds = tile.get("projectedBbox") or []
        if len(bounds) < 5:
            continue
        min_x, min_y, max_x, max_y = (
            float(bounds[0]), float(bounds[1]), float(bounds[3]), float(bounds[4])
        )
        if all(min_x <= x <= max_x and min_y <= y <= max_y for x, y in points):
            matches.append(tile)
    if len(matches) != 1:
        raise ValueError(
            "expected one pinned 2017 source LAZ tile to contain all residual points; "
            f"found {[item.get('id') for item in matches]}"
        )
    return matches[0]


def _retry_delay(error: HTTPError, attempt: int) -> int:
    try:
        return min(max(int(error.headers.get("Retry-After", "")), 1), 60)
    except (TypeError, ValueError):
        return min(2 ** (attempt + 1), 30)


def _download(url: str, destination: Path, expected_bytes: int | None = None) -> dict:
    pinned_expected_bytes = expected_bytes
    head_request = Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
    content_length = 0
    for attempt in range(5):
        try:
            with urlopen(head_request, timeout=60) as response:
                content_length = int(response.headers.get("Content-Length", "0"))
            break
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 4:
                raise
            time.sleep(_retry_delay(error, attempt))
        except (URLError, TimeoutError):
            if attempt == 4:
                raise
            time.sleep(min(2 ** (attempt + 1), 30))
    if content_length <= 0 or content_length > MAX_DOWNLOAD_BYTES:
        raise ValueError(f"LAZ tile has invalid or excessive Content-Length: {content_length}")
    if pinned_expected_bytes is not None and content_length != pinned_expected_bytes:
        raise ValueError(
            f"LAZ Content-Length differs from the pinned inventory: "
            f"{content_length} != {pinned_expected_bytes}"
        )

    for attempt in range(5):
        request = Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
        )
        digest = hashlib.sha256()
        received = 0
        try:
            with urlopen(request, timeout=180) as response, destination.open("wb") as output:
                while True:
                    block = response.read(DOWNLOAD_CHUNK_BYTES)
                    if not block:
                        break
                    received += len(block)
                    if received > MAX_DOWNLOAD_BYTES:
                        raise ValueError("LAZ download exceeded the configured size limit")
                    output.write(block)
                    digest.update(block)
            if received != content_length:
                raise ValueError(
                    f"LAZ download size mismatch: expected {content_length}, got {received}"
                )
            return {
                "bytes": received,
                "sha256": digest.hexdigest(),
                "http_content_length": content_length,
                "download_attempt": attempt + 1,
            }
        except HTTPError as error:
            destination.unlink(missing_ok=True)
            if error.code not in {429, 500, 502, 503, 504} or attempt == 4:
                raise
            time.sleep(_retry_delay(error, attempt))
        except (URLError, TimeoutError):
            destination.unlink(missing_ok=True)
            if attempt == 4:
                raise
            time.sleep(min(2 ** (attempt + 1), 30))
    raise RuntimeError("LAZ download retry budget exhausted")

def _cluster_windows(outliers: list[dict]) -> list[dict]:
    boxes = [
        box(
            float(item["local_east_m"]) - CLUSTER_RADIUS_M,
            float(item["local_north_m"]) - CLUSTER_RADIUS_M,
            float(item["local_east_m"]) + CLUSTER_RADIUS_M,
            float(item["local_north_m"]) + CLUSTER_RADIUS_M,
        )
        for item in outliers
    ]
    merged = unary_union(boxes)
    clusters = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    clusters.sort(key=lambda geometry: (geometry.bounds[0], geometry.bounds[1]))
    result = []
    for index, geometry in enumerate(clusters, start=1):
        members = [
            item for item in outliers
            if geometry.covers(Point(float(item["local_east_m"]), float(item["local_north_m"])))
        ]
        result.append({
            "id": f"cluster_{index}",
            "geometry": geometry,
            "outliers": members,
        })
    return result


def _statistics(values: list[float]) -> dict:
    if not values:
        return {"count": 0}
    array = np.asarray(values, dtype=np.float64)
    return {
        "count": int(array.size),
        "minimum_m": float(np.min(array)),
        "p05_m": float(np.percentile(array, 5)),
        "median_m": float(np.median(array)),
        "p95_m": float(np.percentile(array, 95)),
        "maximum_m": float(np.max(array)),
    }


def _inspect_laz(
    laz_path: Path,
    horizontal_crs: str,
    grid_dir: Path,
    preview_header: dict,
    clusters: list[dict],
) -> dict:
    try:
        import laspy
    except ImportError as error:
        raise RuntimeError("Install requirements-research-lidar.txt to inspect LAZ") from error

    with laspy.open(laz_path) as reader:
        header = reader.header
        source_crs = header.parse_crs()
        if source_crs is None:
            raise ValueError("LAZ header has no parseable coordinate reference system")
        if source_crs.is_compound:
            horizontal_source = source_crs.sub_crs_list[0]
            vertical_source = source_crs.sub_crs_list[1]
        else:
            raise ValueError("LAZ header must declare horizontal and vertical CRS components")
        index_horizontal_crs = CRS.from_user_input(horizontal_crs)
        header_epsg = horizontal_source.to_epsg(min_confidence=0)
        index_epsg = index_horizontal_crs.to_epsg(min_confidence=0)
        if (
            header_epsg != index_epsg
            or horizontal_source.datum.name != index_horizontal_crs.datum.name
        ):
            raise ValueError(
                "LAZ horizontal CRS does not match the USGS index record: "
                f"header EPSG:{header_epsg} datum={horizontal_source.datum.name}, "
                f"index EPSG:{index_epsg} datum={index_horizontal_crs.datum.name}"
            )
        if "GEOID12B" not in source_crs.to_wkt().upper():
            raise ValueError("LAZ vertical CRS does not explicitly declare GEOID12B")
        unit_factor = float(horizontal_source.axis_info[0].unit_conversion_factor)
        expected_horizontal_factor = float(CRS.from_epsg(header_epsg).axis_info[0].unit_conversion_factor)
        if not np.isclose(unit_factor, expected_horizontal_factor, rtol=0.0, atol=1e-12):
            raise ValueError("LAZ horizontal unit conversion does not match its EPSG CRS")
        vertical_factor = float(vertical_source.axis_info[0].unit_conversion_factor)
        vertical_epsg = vertical_source.to_epsg(min_confidence=0)
        if vertical_epsg is None:
            raise ValueError("LAZ vertical CRS has no resolvable EPSG identifier")
        expected_vertical_factor = float(CRS.from_epsg(vertical_epsg).axis_info[0].unit_conversion_factor)
        if not np.isclose(vertical_factor, expected_vertical_factor, rtol=0.0, atol=1e-12):
            raise ValueError("LAZ vertical unit conversion does not match its EPSG CRS")

        transformer = None
        if header_epsg != 6344:
            transformer, _ = build_transform(horizontal_source.to_string(), grid_dir=str(grid_dir))
        frame = preview_header["preview_frame"]
        anchor_e = float(frame["anchor_easting"])
        anchor_n = float(frame["anchor_northing"])
        point_centres = []
        for cluster in clusters:
            centres = []
            for item in cluster["outliers"]:
                target_x = anchor_e + float(item["local_east_m"])
                target_y = anchor_n + float(item["local_north_m"])
                if transformer is None:
                    x, y = target_x, target_y
                else:
                    x, y = transformer.transform(
                        target_x, target_y, direction=TransformDirection.INVERSE
                    )
                centres.append((float(x) * unit_factor, float(y) * unit_factor))
            point_centres.append(centres)

        cluster_z = [defaultdict(list) for _ in clusters]
        cluster_counts = [Counter() for _ in clusters]
        point_counts = [Counter() for _ in sum((cluster["outliers"] for cluster in clusters), [])]
        point_z_values = [defaultdict(list) for _ in sum((cluster["outliers"] for cluster in clusters), [])]
        point_offsets = []
        offset = 0
        for cluster in clusters:
            point_offsets.append(offset)
            offset += len(cluster["outliers"])

        points_read = 0
        for points in reader.chunk_iterator(POINT_CHUNK_SIZE):
            points_read += len(points)
            x_m = np.asarray(points.x, dtype=np.float64) * unit_factor
            y_m = np.asarray(points.y, dtype=np.float64) * unit_factor
            z_m = np.asarray(points.z, dtype=np.float64) * vertical_factor
            classes = np.asarray(points.classification, dtype=np.uint8)

            for cluster_index, centres in enumerate(point_centres):
                min_distance_squared = np.full(len(points), np.inf, dtype=np.float64)
                for centre_x, centre_y in centres:
                    distance_squared = (x_m - centre_x) ** 2 + (y_m - centre_y) ** 2
                    np.minimum(min_distance_squared, distance_squared, out=min_distance_squared)
                selected = min_distance_squared <= CLUSTER_RADIUS_M ** 2
                if np.any(selected):
                    for classification in np.unique(classes[selected]):
                        values = z_m[selected & (classes == classification)]
                        cluster_counts[cluster_index][int(classification)] += int(values.size)
                        cluster_z[cluster_index][int(classification)].extend(values.tolist())

                for local_index, (centre_x, centre_y) in enumerate(centres):
                    near = (x_m - centre_x) ** 2 + (y_m - centre_y) ** 2 <= POINT_RADIUS_M ** 2
                    if np.any(near):
                        sample_index = point_offsets[cluster_index] + local_index
                        point_counts[sample_index].update(int(value) for value in classes[near])
                        for classification in np.unique(classes[near]):
                            selected_z = z_m[near & (classes == classification)]
                            point_z_values[sample_index][int(classification)].extend(selected_z.tolist())

        cluster_reports = []
        for index, cluster in enumerate(clusters):
            class_reports = {}
            for classification in sorted(cluster_counts[index]):
                class_reports[str(classification)] = {
                    "count": int(cluster_counts[index][classification]),
                    "elevation": _statistics(cluster_z[index][classification]),
                }
            samples = []
            for local_index, item in enumerate(cluster["outliers"]):
                samples.append({
                    "grid_row": item.get("grid_row"),
                    "grid_col": item.get("grid_col"),
                    "residual_source_minus_preview_m": item.get("residual_source_minus_preview_m"),
                    "opr_elevation_m": item.get("opr_elevation_m"),
                    "preview_elevation_m": item.get("preview_elevation_m"),
                    "point_cloud_class_counts_within_5m": {
                        str(key): int(value)
                        for key, value in sorted(point_counts[point_offsets[index] + local_index].items())
                    },
                    "point_cloud_elevation_statistics_within_5m_by_class": {
                        str(key): _statistics(values)
                        for key, values in sorted(point_z_values[point_offsets[index] + local_index].items())
                    },
                })
            cluster_reports.append({
                "id": cluster["id"],
                "outlier_count": len(cluster["outliers"]),
                "residual_range_m": [
                    min(float(item["residual_source_minus_preview_m"]) for item in cluster["outliers"]),
                    max(float(item["residual_source_minus_preview_m"]) for item in cluster["outliers"]),
                ],
                "point_cloud_class_counts_within_20m": {
                    str(key): int(value) for key, value in sorted(cluster_counts[index].items())
                },
                "elevation_statistics_by_class": class_reports,
                "outlier_samples": samples,
            })

        return {
            "las_version": str(header.version),
            "point_format": int(header.point_format.id),
            "point_count": int(header.point_count),
            "points_read": points_read,
            "horizontal_crs_epsg": header_epsg,
            "vertical_crs_epsg": vertical_epsg,
            "horizontal_unit_to_metres": unit_factor,
            "vertical_unit_to_metres": vertical_factor,
            "clusters": cluster_reports,
        }


def inspect_lpc_outlier_tile(
    aoi_path: Path,
    vertical_report_path: Path,
    preview_header_path: Path,
    preview_lidar_inventory_path: Path,
    grid_dir: Path,
    expected_workunit_id: str = "222509",
) -> dict:
    vertical_report = json.loads(vertical_report_path.read_text(encoding="utf-8"))
    outliers = (
        vertical_report.get("vertical_overlap_comparison_source_minus_preview", {})
        .get("largest_land_residual_outliers", [])
    )
    if not outliers:
        raise ValueError("vertical report contains no land residual outliers")
    tile_id = _tile_id_from_outliers(outliers)
    clusters = _cluster_windows(outliers)

    ring, aoi_properties = load_aoi(aoi_path)
    features, query_metadata = fetch_features(ring)
    workunit = _select_workunit(features, expected_workunit_id)
    print(json.dumps({key: workunit.get(key) for key in ("project", "workunit", "workunit_id", "horiz_crs", "vert_crs", "geoid", "lpc_link")}, sort_keys=True))
    tile, searched_directories = _find_tile_in_directory_tree(str(workunit["lpc_link"]), tile_id)
    preview_header = json.loads(preview_header_path.read_text(encoding="utf-8"))
    preview_source_tile = _select_preview_source_tile(
        preview_lidar_inventory_path, outliers, preview_header
    )
    preview_source_url = str(preview_source_tile["dataUrl"])
    preview_source_name = preview_source_url.rsplit("/", 1)[-1]
    preview_source_expected_bytes = int(
        preview_source_tile["availability"]["contentLength"]
    )

    with tempfile.TemporaryDirectory(prefix="stl-lpc-outlier-") as directory:
        root = Path(directory)
        laz_path = root / str(tile["name"])
        download = _download(str(tile["url"]), laz_path)
        point_report = _inspect_laz(
            laz_path, str(workunit["horiz_crs"]), grid_dir, preview_header, clusters
        )

        preview_source_laz_path = root / preview_source_name
        preview_source_download = _download(
            preview_source_url, preview_source_laz_path, preview_source_expected_bytes
        )
        preview_source_point_report = _inspect_laz(
            preview_source_laz_path, "6344", grid_dir, preview_header, clusters
        )

    return {
        "schema_version": "1.0.0",
        "status": "completed",
        "research_only": True,
        "source": {
            "provider": "USGS 3DEP Lidar Point Cloud index",
            "workunit_id": expected_workunit_id,
            "project": workunit.get("project"),
            "workunit": workunit.get("workunit"),
            "horizontal_crs": workunit.get("horiz_crs"),
            "vertical_crs": workunit.get("vert_crs"),
            "geoid": workunit.get("geoid"),
            "point_cloud_directory": workunit.get("lpc_link"),
            "aoi_properties": aoi_properties,
            "query": query_metadata,
        },
        "tile": {
            "tile_id": tile_id,
            "filename": tile["name"],
            "url": tile["url"],
            "searched_directories": searched_directories,
            "download": download,
        },
        "point_cloud": point_report,
        "preview_source_point_cloud_2017": {
            "project": "MO_Saint_Louis_Lidar_2017_B17",
            "workunit": "MO_StLouis_2017",
            "horizontal_crs": "EPSG:6344",
            "vertical_crs": "EPSG:5703 NAVD88 height - GEOID12B",
            "tile_id": preview_source_tile.get("id"),
            "filename": preview_source_name,
            "url": preview_source_url,
            "download": preview_source_download,
            "point_cloud": preview_source_point_report,
        },
        "interpretation": [
            "The 2020 USGS project uses class 2 for ground and class 17 for bridge deck; class 1 is processed but unclassified.",
            "The 2017 St. Louis project uses class 2 for ground, class 6 for buildings, class 10 for rail, and class 17 for bridge decks.",
            "Compare class-specific point elevations at the same residual nodes across both acquisition years; a class-17 or class-6 cluster can explain why a bare-earth DEM differs from a surface-like preview.",
            "The report is a local source cross-check only; it does not authorize production terrain replacement.",
            "Both LAZ source tiles are deleted after inspection and are not uploaded or committed.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aoi", type=Path, default=Path("research/aois/arch-downtown-preflight.geojson"))
    parser.add_argument("--vertical-report", type=Path, default=Path("artifacts/terrain-water-grade-audit.json"))
    parser.add_argument("--preview-header", type=Path, default=Path("public/data/terrain-preview.ce4b89f810288e4f.json"))
    parser.add_argument("--preview-lidar-inventory", type=Path, default=Path("research/results/usgs-2017-arch-aoi-vpc-inventory.json"))
    parser.add_argument("--grid-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("artifacts/terrain-lpc-outlier-audit.json"))
    parser.add_argument("--expected-workunit-id", default="222509")
    args = parser.parse_args()
    report = inspect_lpc_outlier_tile(
        args.aoi, args.vertical_report, args.preview_header, args.preview_lidar_inventory, args.grid_dir,
        args.expected_workunit_id,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
