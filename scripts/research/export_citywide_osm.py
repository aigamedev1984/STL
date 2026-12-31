#!/usr/bin/env python3
"""Export a filtered, topology-preserving citywide OpenStreetMap source snapshot.

The pipeline reuses the validated Geofabrik smart-extract preflight, uses
osmium export for OSM-to-GIS geometry conversion, preserves way node IDs and
turn/route relation members, and clips non-network context layers to the
Census city-plus-context polygon. No raw PBF or unfiltered export is retained.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import sqlite3
import subprocess
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely import transform as shapely_transform
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiLineString,
    MultiPoint,
    MultiPolygon,
    Point,
    Polygon,
    mapping,
    shape,
)
from shapely.errors import GEOSException
from shapely.validation import explain_validity

from scripts.research.export_citywide_overture import prepare_extract_aoi
from scripts.world.address_matching import address_match_keys_from_osm_tags
from scripts.research.inspect_citywide_osm_pbf import run as run_osm_preflight

PROVIDER = "OpenStreetMap contributors"
LICENSE = "ODbL-1.0"
ATTRIBUTION = "© OpenStreetMap contributors"
MAX_ACCEPTED_OPERATION_ACCURACY_M = 5.0

OSM_TAG_WHITELIST = {
    "name", "name:en", "official_name", "short_name", "alt_name", "ref",
    "operator", "brand", "network", "route", "type", "restriction", "except",
    "highway", "railway", "waterway", "landuse", "leisure", "natural", "water",
    "wetland", "wood", "amenity", "tourism", "historic", "shop", "office", "craft", "place",
    "public_transport", "man_made", "barrier", "power", "aeroway", "sport",
    "building", "building:part", "building:levels", "building:levels:underground",
    "height", "min_height", "roof:height", "roof:shape", "roof:levels",
    "building:material", "building:colour", "building:use", "building:architecture",
    "material", "colour", "lanes", "width", "surface", "smoothness", "tracktype",
    "maxspeed", "sidewalk", "cycleway", "lit", "bridge", "tunnel", "layer",
    "access", "foot", "bicycle", "motor_vehicle", "vehicle", "service", "junction",
    "oneway", "embankment", "cutting", "incline", "crossing", "destination",
    "turn:lanes", "ele", "boundary", "admin_level", "construction", "disused",
    "abandoned", "covered", "indoor", "area", "ford", "barrier", "entrance",
    "crossing", "bus", "tram", "subway", "train", "ferry", "wheelchair",
}
RELATION_TYPES_TO_PRESERVE = {"restriction", "route", "route_master"}
NETWORK_LAYERS = {"transportation", "railways"}


class OSMExportError(ValueError):
    """Raised when the OSM snapshot cannot be safely exported."""


def _finite_operation_accuracy(transformer: Transformer, label: str) -> float:
    accuracy = float(transformer.accuracy)
    if not math.isfinite(accuracy) or accuracy < 0 or accuracy > MAX_ACCEPTED_OPERATION_ACCURACY_M:
        raise OSMExportError(f"{label} accuracy is unavailable or exceeds {MAX_ACCEPTED_OPERATION_ACCURACY_M} m")
    return accuracy


def sanitize_tags(tags: dict[str, Any]) -> dict[str, str]:
    """Retain gameplay-relevant public tags; exclude addresses and contact data."""
    return {
        str(key): str(value)
        for key, value in tags.items()
        if key in OSM_TAG_WHITELIST and value is not None and str(value).strip()
    }


def classify_osm_layers(geometry_type: str, tags: dict[str, str]) -> list[str]:
    polygon = geometry_type in ("Polygon", "MultiPolygon")
    line = geometry_type in ("LineString", "MultiLineString")
    point = geometry_type in ("Point", "MultiPoint")
    layers: list[str] = []

    highway = tags.get("highway")
    if highway and line:
        layers.append("transportation")
    elif highway and polygon:
        layers.append("transportation_areas")
    elif highway == "bus_stop" and point:
        layers.append("transit")

    if tags.get("railway"):
        layers.append("railways" if line else "railway_features")
    if tags.get("waterway"):
        layers.append("waterways" if line else "water_features")
    if polygon and tags.get("building"):
        layers.append("buildings")
    if polygon and tags.get("building:part"):
        layers.append("building_parts")
    if polygon and tags.get("landuse"):
        layers.append("landuse")
    if tags.get("leisure"):
        layers.append("leisure")
    if tags.get("natural"):
        layers.append("vegetation" if tags.get("natural") in ("tree", "tree_row") else "natural")
    if tags.get("water") or tags.get("natural") == "water":
        layers.append("water_areas" if polygon else "water_features")
    if tags.get("amenity"):
        layers.append("amenities")
    if tags.get("tourism") or tags.get("historic"):
        layers.append("landmarks")
    if tags.get("public_transport"):
        layers.append("transit")
    if tags.get("barrier"):
        layers.append("barriers")
    if tags.get("power"):
        layers.append("power")
    if tags.get("man_made"):
        layers.append("man_made")
    if tags.get("aeroway"):
        layers.append("aeroway")
    if tags.get("shop"):
        layers.append("shops")
    if tags.get("office"):
        layers.append("offices")
    if tags.get("craft"):
        layers.append("crafts")
    return sorted(set(layers))


def classify_projected_geometry(geometry: Any, city: Any, context: Any) -> str | None:
    if geometry.is_empty or not geometry.is_valid:
        raise OSMExportError("invalid projected geometry: " + explain_validity(geometry))
    if not geometry.intersects(context):
        return None
    if city.covers(geometry):
        return "inside"
    if city.intersects(geometry):
        return "crosses"
    return "context"


def _geometry_role(geometry_type: str) -> str:
    if geometry_type in ("Polygon", "MultiPolygon"):
        return "area"
    if geometry_type in ("LineString", "MultiLineString"):
        return "line"
    if geometry_type in ("Point", "MultiPoint"):
        return "point"
    raise OSMExportError(f"unsupported OSM geometry type: {geometry_type}")


def _collect_components(geometry: Any, family: str) -> list[Any]:
    expected = {
        "area": (Polygon, MultiPolygon),
        "line": (LineString, MultiLineString),
        "point": (Point, MultiPoint),
    }[family]
    if isinstance(geometry, expected):
        if isinstance(geometry, (MultiPolygon, MultiLineString, MultiPoint)):
            return list(geometry.geoms)
        return [geometry]
    if isinstance(geometry, GeometryCollection) or hasattr(geometry, "geoms"):
        result = []
        for child in geometry.geoms:
            result.extend(_collect_components(child, family))
        return result
    return []


def _normalize_components(geometry: Any, family: str) -> Any | None:
    components = _collect_components(geometry, family)
    if not components:
        return None
    if family == "area":
        return components[0] if len(components) == 1 else MultiPolygon(components)
    if family == "line":
        return components[0] if len(components) == 1 else MultiLineString(components)
    return components[0] if len(components) == 1 else MultiPoint(components)


def _line_coordinate_count(geometry: Any) -> int:
    if geometry.geom_type == "LineString":
        return len(geometry.coords)
    if geometry.geom_type == "MultiLineString":
        return sum(len(line.coords) for line in geometry.geoms)
    return 0


def build_osm_feature(
    source: dict[str, Any],
    geometry: Any,
    object_type: str,
    object_id: str,
    tags: dict[str, str],
    layers: list[str],
    relation: str,
    uncertainty_m: float,
    clipped: bool,
    address_keys: dict[str, str] | None = None,
) -> dict[str, Any]:
    geometry_type = geometry.geom_type
    role = _geometry_role(geometry_type)
    source_feature_id = f"osm:{object_type}:{object_id}"
    properties = source.get("properties") or {}
    node_ids = properties.get("@way_nodes")
    preserve_nodes = object_type == "way" and role == "line" and bool(set(layers) & NETWORK_LAYERS)
    if preserve_nodes and not isinstance(node_ids, list):
        node_ids = None
    elif not preserve_nodes:
        node_ids = None

    alignment = None
    if node_ids is not None:
        alignment = len(node_ids) == _line_coordinate_count(geometry)

    return {
        "type": "Feature",
        "id": f"{source_feature_id}:{role}",
        "properties": {
            "source_provider": PROVIDER,
            "source_license": LICENSE,
            "source_collection": "osm_geometry",
            "source_feature_id": source_feature_id,
            "source_object_type": object_type,
            "source_object_id": object_id,
            "source_export_id": str(source.get("id") or ""),
            "source_version": properties.get("@version"),
            "source_timestamp": properties.get("@timestamp"),
            "geometry_role": role,
            "geometry_type": geometry_type,
            "layers": layers,
            "boundary_relation": relation,
            "boundary_relation_method": "projected_geometry_intersection",
            "boundary_relation_uncertainty_m": uncertainty_m,
            "geometry_clipped_to_context": clipped,
            "way_node_ids": node_ids,
            "way_node_alignment": alignment,
            "tags": tags,
            "address_base_key_sha256": address_keys.get("base") if address_keys and ((role == "area" and "buildings" in layers) or (role == "point" and "address_points" in layers)) else None,
            "address_unit_key_sha256": address_keys.get("unit") if address_keys and ((role == "area" and "buildings" in layers) or (role == "point" and "address_points" in layers)) else None,
        },
        "geometry": mapping(geometry),
    }


def _member_type_code(value: Any) -> str:
    raw = str(value).lower()
    if raw in ("n", "w", "r"):
        return raw
    if "node" in raw:
        return "n"
    if "way" in raw:
        return "w"
    if "relation" in raw:
        return "r"
    return "?"


def _timestamp_string(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def collect_network_relations(pbf_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    import osmium

    node_ids: set[int] = set()
    way_ids: set[int] = set()
    relation_ids: set[int] = set()
    pending: list[dict[str, Any]] = []

    for obj in osmium.FileProcessor(str(pbf_path)):
        if obj.is_node():
            node_ids.add(int(obj.id))
        elif obj.is_way():
            way_ids.add(int(obj.id))
        elif obj.is_relation():
            relation_ids.add(int(obj.id))
            tags = dict(obj.tags)
            relation_type = tags.get("type")
            if relation_type not in RELATION_TYPES_TO_PRESERVE:
                continue
            members = [
                {
                    "type": _member_type_code(member.type),
                    "ref": int(member.ref),
                    "role": str(member.role or ""),
                }
                for member in obj.members
            ]
            pending.append({
                "id": f"osm:relation:{int(obj.id)}",
                "source_object_id": str(int(obj.id)),
                "source_version": int(getattr(obj, "version", 0) or 0),
                "source_timestamp": _timestamp_string(getattr(obj, "timestamp", None)),
                "relation_type": str(relation_type),
                "tags": sanitize_tags(tags),
                "members": members,
            })

    object_sets = {"n": node_ids, "w": way_ids, "r": relation_ids}
    relation_type_counts = Counter()
    missing_member_counts = Counter()
    for relation in pending:
        missing = [
            member for member in relation["members"]
            if member["type"] not in object_sets or member["ref"] not in object_sets[member["type"]]
        ]
        relation["missing_member_count"] = len(missing)
        relation["missing_members"] = missing
        relation["member_reference_complete"] = not missing
        relation_type_counts[relation["relation_type"]] += 1
        if missing:
            missing_member_counts[relation["relation_type"]] += 1

    return pending, {
        "objects_seen": {
            "nodes": len(node_ids),
            "ways": len(way_ids),
            "relations": len(relation_ids),
        },
        "preserved_relation_counts": dict(sorted(relation_type_counts.items())),
        "relations_with_missing_members": dict(sorted(missing_member_counts.items())),
        "total_preserved_relations": len(pending),
    }


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_table_gzip(connection: sqlite3.Connection, table: str, path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    count = 0
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0, filename="") as compressed:
            for (payload,) in connection.execute(f"SELECT payload FROM {table} ORDER BY feature_id"):
                line = payload.encode("utf-8") + b"\n"
                compressed.write(line)
                digest.update(line)
                count += 1
    return {
        "path": path.name,
        "feature_count": count,
        "compressed_bytes": path.stat().st_size,
        "uncompressed_sha256": digest.hexdigest(),
        "compressed_sha256": _sha256_file(path),
    }


def export_citywide_osm(
    output_dir: Path,
    pbf_url: str,
    boundary_year: int = 2026,
    context_margin_m: float = 1500.0,
    osmium_executable: str = "osmium",
) -> dict[str, Any]:
    if not shutil_which(osmium_executable):
        raise OSMExportError(f"Cannot find Osmium executable: {osmium_executable}")

    output_dir.mkdir(parents=True, exist_ok=True)
    features_path = output_dir / "features.geojsonl.gz"
    relations_path = output_dir / "relations.geojsonl.gz"
    quarantine_path = output_dir / "quarantine.jsonl.gz"
    manifest_path = output_dir / "manifest.json"

    with tempfile.TemporaryDirectory(prefix="stl-citywide-osm-") as temporary:
        working_dir = Path(temporary) / "working"
        preflight_output = Path(temporary) / "preflight.json"
        aoi_output = Path(temporary) / "city-aoi.geojson"
        preflight_args = argparse.Namespace(
            pbf_url=pbf_url,
            working_dir=str(working_dir),
            output=str(preflight_output),
            aoi_output=str(aoi_output),
            boundary_year=boundary_year,
            context_margin_m=context_margin_m,
            osmium_executable=osmium_executable,
        )
        preflight = run_osm_preflight(preflight_args)
        extract_path = working_dir / "extract" / "stl-city-context.osm.pbf"

        aoi = prepare_extract_aoi(boundary_year, context_margin_m)
        uncertainty_m = max(
            aoi["source_transform_accuracy_m"],
            aoi["query_bbox_transform_accuracy_m"],
        )
        raw_export_path = Path(temporary) / "osmium-export.geojsonseq"
        command = [
            osmium_executable, "export", str(extract_path),
            "--output", str(raw_export_path),
            "--output-format", "geojsonseq",
            "--geometry-types", "point,linestring,polygon",
            "--attributes", "type,id,version,timestamp,way_nodes",
            "--add-unique-id", "type_id",
            "--show-errors",
            "--format-option=print_record_separator=false",
            "--overwrite",
        ]
        export_result = subprocess.run(command, capture_output=True, text=True, check=False)
        if export_result.returncode != 0:
            raise OSMExportError(
                f"osmium export failed ({export_result.returncode}): "
                + (export_result.stderr[-4000:] if export_result.stderr else "no stderr")
            )
        if not raw_export_path.is_file() or raw_export_path.stat().st_size == 0:
            raise OSMExportError("osmium export produced no GeoJSONSeq output")

        database_path = Path(temporary) / "features.sqlite3"
        connection = sqlite3.connect(database_path)
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute("PRAGMA temp_store=FILE")
        connection.executescript("""
            CREATE TABLE features (
                feature_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE relations (
                feature_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE quarantine (
                feature_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
        """)

        feature_counts = Counter()
        layer_counts = Counter()
        geometry_type_counts = Counter()
        boundary_relation_counts = Counter()
        object_type_counts = Counter()
        quarantine_counts = Counter()
        exported_rows = 0
        network_way_count = 0
        network_way_alignment_errors = 0
        address_keyed_building_area_count = 0
        address_keyed_point_count = 0
        source_transformer = aoi["source_transformer"]
        inverse_transformer = aoi["inverse_transformer"]

        with raw_export_path.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                line = line.strip().lstrip("\x1e")
                if not line:
                    continue
                exported_rows += 1
                try:
                    source = json.loads(line)
                    props = source.get("properties") or {}
                    object_type = str(props.get("@type") or "")
                    object_id = str(props.get("@id") or "")
                    if object_type not in ("node", "way", "relation") or not object_id:
                        raise OSMExportError("osmium feature is missing @type/@id source attributes")
                    raw_tags = {
                        key: value for key, value in props.items()
                        if not str(key).startswith("@")
                    }
                    tags = sanitize_tags(raw_tags)
                    geometry_data = source.get("geometry")
                    if not isinstance(geometry_data, dict):
                        raise OSMExportError("osmium feature has no GeoJSON geometry")
                    source_geometry = shape(geometry_data)
                    if source_geometry.is_empty or not source_geometry.is_valid:
                        raise OSMExportError("invalid source geometry: " + explain_validity(source_geometry))
                    layers = classify_osm_layers(source_geometry.geom_type, tags)
                    role = "area" if source_geometry.geom_type in ("Polygon", "MultiPolygon") else "line" if source_geometry.geom_type in ("LineString", "MultiLineString") else "point"
                    if role == "point" and raw_tags.get("addr:housenumber") and raw_tags.get("addr:street"):
                        layers = sorted(set(layers) | {"address_points"})
                    if not layers:
                        continue

                    projected = shapely_transform(
                        source_geometry,
                        lambda x, y: source_transformer.transform(x, y, errcheck=True),
                        interleaved=False,
                    )
                    relation = classify_projected_geometry(
                        projected, aoi["city_projected"], aoi["context_projected"]
                    )
                    if relation is None:
                        continue

                    role = _geometry_role(source_geometry.geom_type)
                    preserve_full = (
                        role == "area" and bool(set(layers) & {"buildings", "building_parts"})
                    ) or (
                        role == "line" and bool(set(layers) & NETWORK_LAYERS)
                    )
                    clipped = False
                    output_geometry = source_geometry
                    if not preserve_full and role != "point":
                        clipped_projected = projected.intersection(aoi["context_projected"])
                        clipped_projected = _normalize_components(clipped_projected, role)
                        if clipped_projected is None or clipped_projected.is_empty:
                            continue
                        if not clipped_projected.is_valid:
                            raise OSMExportError("context-clipped geometry is invalid")
                        output_geometry = shapely_transform(
                            clipped_projected,
                            lambda x, y: inverse_transformer.transform(x, y, errcheck=True),
                            interleaved=False,
                        )
                        clipped = True

                    address_keys = (
                        address_match_keys_from_osm_tags(raw_tags)
                        if (role == "area" and "buildings" in layers)
                        or (role == "point" and "address_points" in layers) else None
                    )
                    record = build_osm_feature(
                        source, output_geometry, object_type, object_id, tags, layers,
                        relation, uncertainty_m, clipped, address_keys,
                    )
                    feature_id = record["id"]
                    if record["properties"].get("address_base_key_sha256"):
                        if role == "area":
                            address_keyed_building_area_count += 1
                        elif role == "point":
                            address_keyed_point_count += 1
                    connection.execute(
                        "INSERT INTO features VALUES (?, ?)",
                        (feature_id, _canonical_json(record).decode("utf-8")),
                    )
                    feature_counts["selected"] += 1
                    object_type_counts[object_type] += 1
                    geometry_type_counts[record["properties"]["geometry_type"]] += 1
                    boundary_relation_counts[relation] += 1
                    for layer in layers:
                        layer_counts[layer] += 1
                    if record["properties"]["way_node_ids"] is not None:
                        network_way_count += 1
                        if not record["properties"]["way_node_alignment"]:
                            network_way_alignment_errors += 1

                except sqlite3.IntegrityError as error:
                    raise OSMExportError(f"duplicate stable OSM feature ID on GeoJSONSeq line {line_number}") from error
                except (OSMExportError, ValueError, TypeError, GEOSException, OverflowError) as error:
                    quarantine_counts[type(error).__name__] += 1
                    quarantine_id = f"line:{line_number}"
                    quarantine_record = {
                        "source_line": line_number,
                        "reason": str(error),
                    }
                    connection.execute(
                        "INSERT INTO quarantine VALUES (?, ?)",
                        (quarantine_id, _canonical_json(quarantine_record).decode("utf-8")),
                    )
        connection.commit()

        relation_records, relation_quality = collect_network_relations(extract_path)
        for relation_record in relation_records:
            connection.execute(
                "INSERT INTO relations VALUES (?, ?)",
                (relation_record["id"], _canonical_json(relation_record).decode("utf-8")),
            )
        connection.commit()

        features_stats = _write_table_gzip(connection, "features", features_path)
        relations_stats = _write_table_gzip(connection, "relations", relations_path)
        quarantine_stats = _write_table_gzip(connection, "quarantine", quarantine_path)
        connection.close()

        export_stderr = export_result.stderr or ""
        export_warning_lines = [line for line in export_stderr.splitlines() if line.strip()]
        manifest = {
            "schema_version": "1.1.0",
            "dataset": "stl-citywide-osm-semantic-geometry",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "provider": PROVIDER,
            "source_url": "https://www.openstreetmap.org/",
            "license": LICENSE,
            "license_url": "https://opendatacommons.org/licenses/odbl/1-0/",
            "attribution": ATTRIBUTION,
            "derived_address_fields": {
                "normalization_version": "1.0.0",
                "fields": ["address_base_key_sha256", "address_unit_key_sha256"],
                "policy": "For building area features and address point features, SHA-256 hashes are computed from normalized OSM addr:housenumber/addr:street/addr:unit values. Raw address tags are excluded from the export.",
            },
            "coordinate_reference_system": "OGC:CRS84 (longitude, latitude)",
            "source": preflight["source"],
            "extract": preflight["extract"],
            "boundary": {
                "provider": "U.S. Census Bureau TIGER/Line",
                "year": boundary_year,
                "geoid": preflight["aoi"]["census_geoid"],
                "context_margin_m": context_margin_m,
                "clip_crs": aoi["clip_crs"],
                "boundary_transform_accuracy_m": aoi["boundary_transform_accuracy_m"],
                "source_transform_accuracy_m": aoi["source_transform_accuracy_m"],
                "query_bbox_transform_accuracy_m": aoi["query_bbox_transform_accuracy_m"],
                "boundary_relation_uncertainty_m": uncertainty_m,
                "query_bbox_wgs84": preflight["aoi"]["bbox_wgs84"],
                "boundary_sha256": aoi["boundary_sha256"],
                "note": "Research boundary classification only; not a legal parcel determination or production EPSG:6344 bake.",
            },
            "preflight_inventory": {
                "objects_by_type": preflight["inventory"]["objects_by_type"],
                "features": preflight["inventory"]["features"],
                "geometry_quality": preflight["inventory"]["geometry_quality"],
            },
            "osmium_export": {
                "command": command,
                "version": preflight["extract"]["osmium_version"],
                "raw_geojsonseq_bytes": raw_export_path.stat().st_size,
                "raw_geojsonseq_sha256": _sha256_file(raw_export_path),
                "exported_rows": exported_rows,
                "warning_line_count": len(export_warning_lines),
                "warning_messages": export_warning_lines[:100],
                "warning_stderr_sha256": hashlib.sha256(export_stderr.encode("utf-8")).hexdigest(),
                "geometry_types": dict(sorted(geometry_type_counts.items())),
                "source_object_types": dict(sorted(object_type_counts.items())),
                "boundary_relation_counts": dict(sorted(boundary_relation_counts.items())),
                "layer_counts": dict(sorted(layer_counts.items())),
                "network_way_count": network_way_count,
                "address_keyed_building_area_count": address_keyed_building_area_count,
                "address_keyed_point_count": address_keyed_point_count,
                "network_way_node_alignment_errors": network_way_alignment_errors,
                "relations": relation_quality,
            },
            "quarantine": {
                "feature_count": quarantine_stats["feature_count"],
                "reason_counts": dict(sorted(quarantine_counts.items())),
                "compressed_sha256": quarantine_stats["compressed_sha256"],
            },
            "assets": {
                "features": features_stats,
                "relations": relations_stats,
                "quarantine": quarantine_stats,
            },
            "limitations": [
                "OSM tags are community-contributed; height and floor values are not surveyed truth by default.",
                "Raw address, contact, phone, email, username, user ID, and changeset tags are excluded; building areas and address points may carry deterministic SHA-256 address join keys in this short-lived research source package.",
                "Road and railway ways retain their full source geometry and node IDs for graph construction; they are not clipped at the context boundary.",
                "Non-network line and non-building polygon features are clipped to the 1,500 m context polygon.",
                "The OSM smart extract is reference-complete for ways and multipolygon relations; route and turn-restriction relation member completeness is measured separately.",
                "Invalid geometries omitted by osmium export are reported through its warning count and stderr hash; parser-level failures are retained in quarantine.",
                "The output is a research semantic source snapshot, not yet the canonical EPSG:6344 world dataset or production tile package.",
            ],
        }
        manifest_path.write_bytes(_canonical_json(manifest) + b"\n")
        print(json.dumps({
            "selected_features": feature_counts["selected"],
            "layer_counts": manifest["osmium_export"]["layer_counts"],
            "relations": relation_quality,
            "quarantine": manifest["quarantine"],
            "assets": manifest["assets"],
        }, indent=2, sort_keys=True))
        return manifest


def shutil_which(executable: str) -> str | None:
    import shutil
    return shutil.which(executable)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pbf-url", default="https://download.geofabrik.de/north-america/us/missouri-latest.osm.pbf")
    parser.add_argument("--boundary-year", type=int, default=2026)
    parser.add_argument("--context-margin-m", type=float, default=1500.0)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--osmium-executable", default="osmium")
    args = parser.parse_args()
    export_citywide_osm(
        args.output_dir,
        args.pbf_url,
        boundary_year=args.boundary_year,
        context_margin_m=args.context_margin_m,
        osmium_executable=args.osmium_executable,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
