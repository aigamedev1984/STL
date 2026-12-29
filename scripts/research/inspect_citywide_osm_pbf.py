#!/usr/bin/env python3
"""Aggregate-only citywide OpenStreetMap PBF preflight for Saint Louis.

Downloads a public Geofabrik regional PBF, extracts the Census St. Louis city
boundary plus context using Osmium's smart strategy, and records aggregate
feature/tag/geometry counts. Raw PBF and extracted PBF files stay in the
working directory and are never copied into the report or repository.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

if __package__:
    from .inspect_citywide_overture import build_city_aoi
else:
    from inspect_citywide_overture import build_city_aoi


DEFAULT_PBF_URL = "https://download.geofabrik.de/north-america/us/missouri-latest.osm.pbf"
ALLOWED_PBF_HOSTS = {"download.geofabrik.de"}
MAX_PBF_BYTES = 1024 * 1024 * 1024
TAG_KEYS = (
    "highway",
    "railway",
    "waterway",
    "building",
    "building:part",
    "height",
    "building:levels",
    "building:levels:underground",
    "min_height",
    "roof:height",
    "roof:shape",
    "roof:levels",
    "building:material",
    "building:colour",
    "building:use",
    "building:architecture",
    "lanes",
    "width",
    "surface",
    "maxspeed",
    "sidewalk",
    "lit",
    "bridge",
    "tunnel",
    "layer",
    "access",
    "landuse",
    "leisure",
    "natural",
    "water",
    "amenity",
    "tourism",
    "historic",
    "shop",
    "public_transport",
    "man_made",
    "barrier",
    "power",
    "place",
    "aeroway",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_pbf_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_PBF_HOSTS:
        raise ValueError("PBF URL must use HTTPS on download.geofabrik.de")


def download_pbf(
    url: str,
    destination: Path,
    timeout_seconds: int = 180,
    max_attempts: int = 4,
    backoff_seconds: float = 2.0,
) -> dict:
    """Download the public regional PBF with bounded retries for transient network faults."""
    validate_pbf_url(url)
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least one")
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "STL-Citywide-Research/1.0 (+https://github.com/aigamedev1984/STL)"},
    )
    retryable_http_statuses = {408, 425, 429, 500, 502, 503, 504}
    last_error: BaseException | None = None

    for attempt in range(1, max_attempts + 1):
        digest = hashlib.sha256()
        byte_count = 0
        destination.unlink(missing_ok=True)
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                headers = {key.lower(): value for key, value in response.headers.items()}
                final_url = response.geturl()
                validate_pbf_url(final_url)
                expected_length = headers.get("content-length")
                if expected_length and int(expected_length) > MAX_PBF_BYTES:
                    raise RuntimeError(f"Geofabrik PBF exceeds the {MAX_PBF_BYTES}-byte safety limit")
                with destination.open("wb") as output:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        byte_count += len(chunk)
                        if byte_count > MAX_PBF_BYTES:
                            raise RuntimeError(f"Geofabrik PBF exceeds the {MAX_PBF_BYTES}-byte safety limit")
                        output.write(chunk)
                        digest.update(chunk)

            if expected_length and byte_count != int(expected_length):
                raise http.client.IncompleteRead(
                    b"", int(expected_length) - byte_count
                )
            if byte_count < 1024 * 1024:
                raise RuntimeError(f"Geofabrik PBF is unexpectedly small ({byte_count} bytes)")

            return {
                "url": final_url,
                "requested_url": url,
                "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
                "last_modified": headers.get("last-modified"),
                "etag": headers.get("etag"),
                "content_length_header": expected_length,
                "bytes": byte_count,
                "sha256": digest.hexdigest(),
                "filename": destination.name,
                "download_attempts": attempt,
                "license": "OpenStreetMap data, ODbL-1.0; Geofabrik extract omits contributor usernames, user IDs, and changeset IDs.",
            }
        except urllib.error.HTTPError as error:
            destination.unlink(missing_ok=True)
            if error.code not in retryable_http_statuses or attempt >= max_attempts:
                raise
            last_error = error
        except (
            urllib.error.URLError,
            socket.timeout,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,
        ) as error:
            destination.unlink(missing_ok=True)
            if attempt >= max_attempts:
                raise RuntimeError(
                    f"Geofabrik PBF download failed after {attempt} attempts: {error}"
                ) from error
            last_error = error
        except Exception:
            destination.unlink(missing_ok=True)
            raise

        time.sleep(backoff_seconds * (2 ** (attempt - 1)))

    raise RuntimeError(f"Geofabrik PBF download failed: {last_error}")


def run_osmium_extract(
    osmium_executable: str,
    input_path: Path,
    polygon_path: Path,
    output_path: Path,
) -> dict:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fileinfo_result = subprocess.run(
        [osmium_executable, "fileinfo", str(input_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    command = [
        osmium_executable,
        "extract",
        "--verbose",
        "--polygon",
        str(polygon_path),
        "--strategy",
        "smart",
        "--output",
        str(output_path),
        "--overwrite",
        str(input_path),
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    version_result = subprocess.run(
        [osmium_executable, "--version"],
        check=True,
        capture_output=True,
        text=True,
    )
    check_refs_result = subprocess.run(
        [osmium_executable, "check-refs", str(output_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("Osmium extract completed without producing a non-empty PBF")
    return {
        "command": command,
        "osmium_version": (version_result.stdout or version_result.stderr).strip(),
        "input_fileinfo": fileinfo_result.stdout.strip(),
        "way_node_reference_check": {
            "passed": True,
            "command": [osmium_executable, "check-refs", str(output_path)],
            "stdout": check_refs_result.stdout.strip(),
            "stderr": check_refs_result.stderr.strip(),
            "scope": "All nodes referenced by ways; relation member completeness is strategy-dependent.",
        },
        "strategy": "smart",
        "bytes": output_path.stat().st_size,
        "sha256": sha256_file(output_path),
        "stdout": result.stdout.strip(),
        "stderr": result.stderr.strip(),
        "geometry_clipped": False,
        "reference_completeness": (
            "Ways and multipolygon relations are made reference-complete by the smart strategy. "
            "OSM objects are not geometrically clipped; exact polygon clipping remains a later compiler step."
        ),
    }


def _tag_value(tags, key: str):
    try:
        return tags.get(key)
    except AttributeError:
        return dict(tags).get(key)



def _tag_is_present(tags, key: str) -> bool:
    value = _tag_value(tags, key)
    return bool(value) and str(value).strip().lower() not in {"no", "false", "none"}


def classify_tagged_object(object_kind: str, tags) -> list[str]:
    """Return aggregate feature categories for one OSM object without retaining it."""
    categories = []
    if object_kind == "area":
        if _tag_is_present(tags, "building"):
            categories.append("building_areas")
        if _tag_is_present(tags, "building:part"):
            categories.append("building_part_areas")
        for key in (
            "landuse", "leisure", "natural", "water", "amenity",
            "tourism", "historic", "man_made", "aeroway", "highway",
        ):
            if _tag_is_present(tags, key):
                categories.append(f"{key}_areas")
    elif object_kind == "way":
        for key in ("highway", "railway", "waterway", "barrier", "power", "man_made"):
            if _tag_is_present(tags, key):
                categories.append(f"{key}_ways")
    elif object_kind == "node":
        for key in (
            "amenity", "tourism", "historic", "shop", "place",
            "public_transport", "power", "man_made",
        ):
            if _tag_is_present(tags, key):
                categories.append(f"{key}_nodes")
        if _tag_value(tags, "natural") == "tree":
            categories.append("tree_nodes")
        if _tag_value(tags, "highway") == "bus_stop":
            categories.append("bus_stop_nodes")
    elif object_kind == "relation":
        relation_type = _tag_value(tags, "type")
        if relation_type == "multipolygon":
            categories.append("multipolygon_relations")
        elif relation_type == "route":
            categories.append("route_relations")
        elif relation_type == "restriction":
            categories.append("restriction_relations")
        if _tag_value(tags, "boundary") == "administrative":
            categories.append("administrative_boundary_relations")
    return categories

def _record_tag_values(tags, counters: dict[str, Counter]) -> None:
    for key in TAG_KEYS:
        value = _tag_value(tags, key)
        if value:
            counters[key][str(value)] += 1


def _valid_way_node_counts(way) -> tuple[int, int]:
    valid = 0
    invalid = 0
    for node in way.nodes:
        try:
            if node.location.valid():
                valid += 1
            else:
                invalid += 1
        except Exception:
            invalid += 1
    return valid, invalid


def _ring_quality(area) -> tuple[int, int, int]:
    ring_count = 0
    ring_nodes = 0
    invalid_nodes = 0
    for outer in area.outer_rings():
        ring_count += 1
        valid_in_ring = 0
        total_in_ring = 0
        for node in outer:
            total_in_ring += 1
            try:
                if node.location.valid():
                    valid_in_ring += 1
                else:
                    invalid_nodes += 1
            except Exception:
                invalid_nodes += 1
        ring_nodes += total_in_ring
        if valid_in_ring < 4:
            invalid_nodes += 1
        try:
            for inner in area.inner_rings(outer):
                for node in inner:
                    ring_nodes += 1
                    try:
                        if not node.location.valid():
                            invalid_nodes += 1
                    except Exception:
                        invalid_nodes += 1
        except TypeError:
            # Older PyOsmium versions expose inner_rings without an outer-ring
            # argument; the pinned 4.4.0 build uses the documented argument.
            pass
    return ring_count, ring_nodes, invalid_nodes


def scan_clipped_pbf(path: Path) -> dict:
    try:
        import osmium
    except ImportError as exc:
        raise RuntimeError(
            "PyOsmium is required. Install requirements-research-osm.txt (osmium==4.4.0)."
        ) from exc

    object_counts = Counter()
    feature_counts = Counter()
    tag_values = {key: Counter() for key in TAG_KEYS}
    geometry_quality = Counter()

    processor = osmium.FileProcessor(str(path)).with_locations().with_areas()
    for obj in processor:
        if obj.is_area():
            object_counts["area"] += 1
            tags = obj.tags
            _record_tag_values(tags, tag_values)

            for category in classify_tagged_object("area", tags):
                feature_counts[category] += 1

            is_building = _tag_is_present(tags, "building")
            is_part = _tag_is_present(tags, "building:part")
            if is_building or is_part:
                prefix = "building_part" if is_part else "building"
                feature_counts[f"{prefix}_areas_with_height_tag"] += int(_tag_is_present(tags, "height"))
                feature_counts[f"{prefix}_areas_with_levels_tag"] += int(_tag_is_present(tags, "building:levels"))
                feature_counts[f"{prefix}_areas_with_min_height_tag"] += int(_tag_is_present(tags, "min_height"))
                feature_counts[f"{prefix}_areas_with_roof_shape_tag"] += int(_tag_is_present(tags, "roof:shape"))
                feature_counts[f"{prefix}_areas_with_roof_height_tag"] += int(_tag_is_present(tags, "roof:height"))
                feature_counts[f"{prefix}_areas_with_material_tag"] += int(_tag_is_present(tags, "building:material"))
                feature_counts[f"{prefix}_areas_with_colour_tag"] += int(_tag_is_present(tags, "building:colour"))

            rings, nodes, invalid = _ring_quality(obj)
            geometry_quality["area_outer_rings"] += rings
            geometry_quality["area_ring_nodes"] += nodes
            geometry_quality["area_invalid_ring_nodes_or_rings"] += invalid
            if rings == 0 or invalid:
                geometry_quality["areas_with_ring_quality_warnings"] += 1

        elif obj.is_node():
            object_counts["node"] += 1
            tags = obj.tags
            _record_tag_values(tags, tag_values)
            for category in classify_tagged_object("node", tags):
                feature_counts[category] += 1
            try:
                if not obj.location.valid():
                    geometry_quality["nodes_with_invalid_location"] += 1
            except Exception:
                geometry_quality["nodes_with_invalid_location"] += 1

        elif obj.is_way():
            object_counts["way"] += 1
            tags = obj.tags
            _record_tag_values(tags, tag_values)
            for category in classify_tagged_object("way", tags):
                feature_counts[category] += 1

            if _tag_is_present(tags, "highway"):
                valid_nodes, invalid_nodes = _valid_way_node_counts(obj)
                geometry_quality["highway_way_nodes"] += valid_nodes + invalid_nodes
                geometry_quality["highway_way_invalid_nodes"] += invalid_nodes
                if valid_nodes < 2:
                    geometry_quality["highway_ways_with_fewer_than_2_valid_nodes"] += 1
                if obj.is_closed():
                    geometry_quality["closed_highway_ways"] += 1

        elif obj.is_relation():
            object_counts["relation"] += 1
            tags = obj.tags
            _record_tag_values(tags, tag_values)
            for category in classify_tagged_object("relation", tags):
                feature_counts[category] += 1

    return {
        "objects_by_type": dict(sorted(object_counts.items())),
        "features": dict(sorted(feature_counts.items())),
        "tag_value_counts": {
            key: dict(counter.most_common(30))
            for key, counter in tag_values.items()
            if counter
        },
        "geometry_quality": dict(sorted(geometry_quality.items())),
        "pyosmium_version": getattr(osmium, "__version__", "unknown"),
    }


def build_report(
    pbf_metadata: dict,
    extract_metadata: dict,
    inventory: dict,
    aoi: dict,
) -> dict:
    return {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": pbf_metadata,
        "aoi": {
            "boundary_source": "2026 U.S. Census TIGER/Line St. Louis city county-equivalent boundary",
            "census_geoid": aoi["properties"]["census_geoid"],
            "context_margin_m": aoi["properties"]["context_margin_m"],
            "buffer_crs": aoi["properties"]["buffer_crs"],
            "production_project_crs": aoi["properties"]["production_project_crs"],
            "bbox_wgs84": aoi["bbox_wgs84"],
            "boundary_transform_accuracy_m": aoi["properties"]["boundary_transform_accuracy_m"],
            "bbox_transform_accuracy_m": aoi["properties"]["bbox_transform_accuracy_m"],
            "query_buffer_extra_m": aoi["properties"]["query_buffer_extra_m"],
            "boundary_transform_operation": aoi["properties"]["boundary_transform_operation"],
        },
        "extract": extract_metadata,
        "inventory": inventory,
        "limitations": [
            "Counts describe objects included by Osmium's smart polygon extraction, not exact post-clip feature totals.",
            "Osmium smart extraction makes ways and relevant multipolygon relations reference-complete but does not geometrically clip OSM objects.",
            "The extract passes osmium check-refs for way-to-node references; other relation types are not guaranteed complete.",
            "Exact AOI intersection, strict project-CRS transformation, and duplicate reconciliation are later compiler stages.",
            "OSM tags are community-contributed and must not be represented as surveyed measurements.",
            "The report contains aggregate counts only; it omits OSM IDs, names, addresses, raw tags, and geometry.",
            "The Geofabrik PBF extract omits contributor usernames, user IDs, and changeset IDs.",
        ],
    }


def run(args: argparse.Namespace) -> dict:
    working_dir = Path(args.working_dir)
    raw_path = working_dir / "raw" / "missouri-latest.osm.pbf"
    extract_path = working_dir / "extract" / "stl-city-context.osm.pbf"
    aoi_output_path = Path(args.aoi_output)
    report_path = Path(args.output)

    aoi = build_city_aoi(
        args.boundary_year,
        args.context_margin_m,
        proj_data_dir=getattr(args, "proj_data_dir", None),
    )
    aoi_output_path.parent.mkdir(parents=True, exist_ok=True)
    aoi_feature = {
        key: value for key, value in aoi.items()
        if key in {"type", "id", "geometry", "properties"}
    }
    aoi_document = {"type": "FeatureCollection", "features": [aoi_feature]}
    aoi_output_path.write_text(json.dumps(aoi_document, separators=(",", ":")) + "\n", encoding="utf-8")

    pbf_metadata = download_pbf(args.pbf_url, raw_path)
    extract_metadata = run_osmium_extract(
        args.osmium_executable,
        raw_path,
        aoi_output_path,
        extract_path,
    )
    inventory = scan_clipped_pbf(extract_path)
    report = build_report(pbf_metadata, extract_metadata, inventory, aoi)

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pbf-url", default=DEFAULT_PBF_URL)
    parser.add_argument("--working-dir", default=".cache/citywide-osm")
    parser.add_argument("--output", default="artifacts/citywide-osm-inventory.json")
    parser.add_argument("--aoi-output", default="artifacts/stl-city-aoi.geojson")
    parser.add_argument("--boundary-year", type=int, default=2026)
    parser.add_argument("--context-margin-m", type=float, default=1500.0)
    parser.add_argument("--proj-data-dir", default=None, help="Directory containing pinned local PROJ grids")
    parser.add_argument("--osmium-executable", default="osmium")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if not shutil.which(args.osmium_executable):
        raise RuntimeError(
            f"Could not find '{args.osmium_executable}'. Install osmium-tool before running this preflight."
        )
    report = run(args)
    print(json.dumps({
        "source_bytes": report["source"]["bytes"],
        "source_sha256": report["source"]["sha256"],
        "extract_bytes": report["extract"]["bytes"],
        "objects_by_type": report["inventory"]["objects_by_type"],
        "features": report["inventory"]["features"],
        "geometry_quality": report["inventory"]["geometry_quality"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
