#!/usr/bin/env python3
"""Aggregate-only citywide Overture inventory using a public Census boundary.

The script downloads the 2026 TIGER/Line county-equivalent layer, selects
St. Louis city (FIPS 29510), buffers it in the STL project CRS, and queries
only the intersecting Overture building/building_part partitions. It streams
Arrow batches and writes aggregate QA plus the AOI polygon; it never writes
raw Overture feature records or geometry into the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import statistics
import warnings
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

CENSUS_BOUNDARY_URL = (
    "https://www2.census.gov/geo/tiger/TIGER{year}/COUNTY/"
    "tl_{year}_us_county.zip"
)
CENSUS_GEOID = "29510"
OVERTURE_COLLECTION_URL = (
    "https://stac.overturemaps.org/{release}/buildings/{feature_type}/collection.json"
)
USER_AGENT = "STL-Citywide-Preflight/1.0 (aggregate public-data inventory)"


def fetch_bytes(url: str, timeout: int = 180) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_json(url: str) -> dict:
    return json.loads(fetch_bytes(url, timeout=60).decode("utf-8"))


def census_city_geometry(year: int = 2026):
    """Return the St. Louis city county-equivalent geometry and source CRS."""
    try:
        import shapefile
        from shapely.geometry import shape
        from shapely.ops import unary_union
        from pyproj import CRS
    except ImportError as error:
        raise RuntimeError("Install requirements-research-citywide.txt") from error

    url = CENSUS_BOUNDARY_URL.format(year=year)
    archive = zipfile.ZipFile(io.BytesIO(fetch_bytes(url)))
    stem = f"tl_{year}_us_county"
    required = [f"{stem}.shp", f"{stem}.shx", f"{stem}.dbf", f"{stem}.prj"]
    missing = [name for name in required if name not in archive.namelist()]
    if missing:
        raise ValueError("Census boundary archive is missing: " + ", ".join(missing))

    reader = shapefile.Reader(
        shp=io.BytesIO(archive.read(f"{stem}.shp")),
        shx=io.BytesIO(archive.read(f"{stem}.shx")),
        dbf=io.BytesIO(archive.read(f"{stem}.dbf")),
    )
    fields = [field[0] for field in reader.fields[1:]]
    matches = []
    for item in reader.iterShapeRecords():
        attributes = dict(zip(fields, item.record))
        if str(attributes.get("GEOID")) == CENSUS_GEOID:
            matches.append(shape(item.shape.__geo_interface__))
    if len(matches) != 1:
        raise ValueError(
            f"Expected one Census county-equivalent feature for GEOID {CENSUS_GEOID}; "
            f"found {len(matches)}"
        )
    declared_crs = CRS.from_wkt(archive.read(f"{stem}.prj").decode("utf-8"))
    if not declared_crs.is_geographic or declared_crs.to_epsg() != 4269:
        raise ValueError(
            "Unexpected Census TIGER county source CRS; expected geographic NAD83 / EPSG:4269, "
            f"received {declared_crs.to_string()}"
        )
    source_crs = CRS.from_epsg(4269)
    return unary_union(matches), source_crs, url


def build_city_aoi(
    year: int = 2026,
    margin_m: float = 1500.0,
    proj_data_dir: str | None = None,
) -> dict:
    """Build the Census AOI in EPSG:6344 and return a buffered CRS84 GeoJSON feature."""
    from pyproj import CRS, Transformer
    from shapely import transform as shapely_transform
    from shapely.geometry import mapping
    from scripts.world.coordinate_transform import configure_proj_data_directory

    configure_proj_data_directory(proj_data_dir)
    if not math.isfinite(margin_m) or margin_m < 0 or margin_m > 10000:
        raise ValueError("context margin must be between 0 and 10,000 metres")

    boundary, source_crs, source_url = census_city_geometry(year)
    project_crs = CRS.from_epsg(6344)
    geographic_crs = CRS.from_user_input("OGC:CRS84")
    to_project = Transformer.from_crs(
        source_crs, project_crs, always_xy=True,
        allow_ballpark=False, only_best=True,
    )
    to_geographic = Transformer.from_crs(
        project_crs, geographic_crs, always_xy=True,
        allow_ballpark=False, only_best=True,
    )
    boundary_accuracy = float(to_project.accuracy)
    bbox_accuracy = float(to_geographic.accuracy)
    if not math.isfinite(boundary_accuracy) or not 0 <= boundary_accuracy <= 0.2:
        raise ValueError(f"Census boundary transformation accuracy is not within 0.2 m: {boundary_accuracy}")
    if not math.isfinite(bbox_accuracy) or not 0 <= bbox_accuracy <= 2.0:
        raise ValueError(f"EPSG:6344 inverse query transform accuracy is not within 2.0 m: {bbox_accuracy}")

    projected = shapely_transform(boundary, to_project.transform, interleaved=False)
    if not projected.is_valid or projected.is_empty:
        raise ValueError("Census St. Louis boundary became invalid during EPSG:6344 projection")
    query_buffer_extra_m = max(boundary_accuracy, bbox_accuracy)
    context_projected = projected.buffer(margin_m)
    buffered = context_projected.buffer(query_buffer_extra_m)

    def geographic_transform(x, y):
        return to_geographic.transform(x, y, errcheck=True)

    geographic = shapely_transform(buffered, geographic_transform, interleaved=False)
    west, south, east, north = geographic.bounds
    if not all(math.isfinite(value) for value in (west, south, east, north)):
        raise ValueError(
            "Census AOI transform produced non-finite bounds: "
            f"source={boundary.bounds}, projected={projected.bounds}, geographic={geographic.bounds}"
        )
    canonical_geometry = mapping(geographic)
    canonical = json.dumps(
        canonical_geometry, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    return {
        "type": "Feature",
        "properties": {
            "name": "City of St. Louis plus context margin",
            "census_geoid": CENSUS_GEOID,
            "boundary_year": year,
            "boundary_source": "U.S. Census Bureau TIGER/Line",
            "boundary_source_url": source_url,
            "source_crs_wkt": source_crs.to_wkt(),
            "buffer_crs": "EPSG:6344",
            "production_project_crs": "EPSG:6344",
            "context_margin_m": margin_m,
            "query_buffer_extra_m": query_buffer_extra_m,
            "boundary_transform_operation": to_project.description,
            "boundary_transform_accuracy_m": boundary_accuracy,
            "bbox_transform_operation": to_geographic.description,
            "bbox_transform_accuracy_m": bbox_accuracy,
            "geometry_sha256": hashlib.sha256(canonical).hexdigest(),
        },
        "geometry": canonical_geometry,
        "bbox_wgs84": [west, south, east, north],
    }

class FeatureAccumulator:
    """Small aggregate accumulator; deliberately does not retain feature geometry."""

    def __init__(self, feature_type: str):
        self.feature_type = feature_type
        self.count = 0
        self.geometry_count = 0
        self.bbox_count = 0
        self.height_values = []
        self.floor_values = []
        self.roof_height_count = 0
        self.height_below_one_m = 0
        self.height_above_150_m = 0
        self.floors_above_50 = 0
        self.ids = set()
        self.duplicate_ids = 0
        self.parent_ids = set()
        self.part_parent_ids = set()
        self.source_datasets = Counter()
        self.source_properties = Counter()
        self.height_source_datasets = Counter()
        self.floor_source_datasets = Counter()
        self.geometry_source_datasets = Counter()
        self.height_source_record_confidences = defaultdict(list)
        self.height_source_missing = 0
        self.floor_source_missing = 0
        self.subtypes = Counter()
        self.classes = Counter()
        self.roof_shapes = Counter()
        self.geometry_types = Counter()

    def add(self, record: dict) -> None:
        self.count += 1
        feature_id = record.get("id")
        if feature_id is not None:
            if feature_id in self.ids:
                self.duplicate_ids += 1
            self.ids.add(feature_id)

        geometry = record.get("geometry")
        if geometry is not None:
            self.geometry_count += 1
            geometry_type = getattr(geometry, "geom_type", None)
            if geometry_type is None and isinstance(geometry, dict):
                geometry_type = geometry.get("type")
            if geometry_type:
                self.geometry_types[str(geometry_type)] += 1
        if record.get("bbox") is not None:
            self.bbox_count += 1

        height = record.get("height")
        if isinstance(height, (int, float)) and not isinstance(height, bool) and math.isfinite(float(height)) and height > 0:
            self.height_values.append(float(height))
            if height < 1:
                self.height_below_one_m += 1
            if height > 150:
                self.height_above_150_m += 1

        floors = record.get("num_floors")
        if isinstance(floors, (int, float)) and not isinstance(floors, bool) and math.isfinite(float(floors)) and floors > 0:
            self.floor_values.append(float(floors))
            if floors > 50:
                self.floors_above_50 += 1

        if record.get("roof_height") is not None:
            self.roof_height_count += 1
        if record.get("subtype"):
            self.subtypes[str(record["subtype"])] += 1
        if record.get("class"):
            self.classes[str(record["class"])] += 1
        if record.get("roof_shape"):
            self.roof_shapes[str(record["roof_shape"])] += 1

        sources = [source for source in (record.get("sources") or []) if isinstance(source, dict)]
        for source in sources:
            dataset = str(source.get("dataset") or "unspecified")
            raw_property_path = source.get("property")
            property_path = (
                "<missing>" if raw_property_path is None
                else "<root>" if raw_property_path == ""
                else str(raw_property_path)
            )
            self.source_datasets[dataset] += 1
            self.source_properties[property_path] += 1

        def sources_for_property(property_path: str) -> list[dict]:
            dedicated = [source for source in sources if source.get("property") == property_path]
            if dedicated:
                return dedicated
            # Overture defines an empty JSON Pointer as applying to the whole
            # feature except fields with a dedicated source record.
            return [
                source for source in sources
                if source.get("property") == ""
            ]

        # Attribute provenance is field-specific; a dataset elsewhere in
        # the feature's source list must not be assumed to have supplied height.
        if isinstance(height, (int, float)) and not isinstance(height, bool) and math.isfinite(float(height)) and height > 0:
            height_sources = sources_for_property("/properties/height")
            if height_sources:
                for source in height_sources:
                    dataset = str(source.get("dataset") or "unspecified")
                    self.height_source_datasets[dataset] += 1
                    confidence = source.get("confidence")
                    if isinstance(confidence, (int, float)) and not isinstance(confidence, bool) and math.isfinite(float(confidence)):
                        self.height_source_record_confidences[dataset].append(float(confidence))
            else:
                self.height_source_missing += 1

        if isinstance(floors, (int, float)) and not isinstance(floors, bool) and math.isfinite(float(floors)) and floors > 0:
            floor_sources = sources_for_property("/properties/num_floors")
            if floor_sources:
                for source in floor_sources:
                    self.floor_source_datasets[str(source.get("dataset") or "unspecified")] += 1
            else:
                self.floor_source_missing += 1

        if geometry is not None:
            geometry_sources = sources_for_property("/geometry")
            for source in geometry_sources:
                self.geometry_source_datasets[str(source.get("dataset") or "unspecified")] += 1

        if self.feature_type == "building":
            if feature_id is not None:
                self.parent_ids.add(feature_id)
        elif self.feature_type == "building_part":
            parent_id = record.get("building_id")
            if parent_id:
                self.part_parent_ids.add(parent_id)

    @staticmethod
    def _stats(values: list[float]) -> dict | None:
        if not values:
            return None
        ordered = sorted(values)
        def percentile(p: float) -> float:
            pos = (len(ordered) - 1) * p
            low, high = math.floor(pos), math.ceil(pos)
            if low == high:
                return ordered[low]
            return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)
        return {
            "count": len(ordered),
            "minimum": ordered[0],
            "median": statistics.median(ordered),
            "p90": percentile(0.90),
            "p95": percentile(0.95),
            "maximum": ordered[-1],
        }

    def summary(self) -> dict:
        return {
            "feature_type": self.feature_type,
            "feature_count": self.count,
            "geometry_count": self.geometry_count,
            "bbox_count": self.bbox_count,
            "height_attribute": {
                "count": len(self.height_values),
                "coverage_percent": round(100 * len(self.height_values) / self.count, 3) if self.count else 0,
                "metres": self._stats(self.height_values),
                "below_1m_count": self.height_below_one_m,
                "above_150m_count": self.height_above_150_m,
                "source_dataset_record_counts": dict(self.height_source_datasets.most_common()),
                "source_record_confidence_by_dataset": {
                    dataset: self._stats(values)
                    for dataset, values in sorted(self.height_source_record_confidences.items())
                },
                "unattributed_feature_count": self.height_source_missing,
            },
            "floor_attribute": {
                "count": len(self.floor_values),
                "coverage_percent": round(100 * len(self.floor_values) / self.count, 3) if self.count else 0,
                "floors": self._stats(self.floor_values),
                "above_50_count": self.floors_above_50,
                "source_dataset_record_counts": dict(self.floor_source_datasets.most_common()),
                "unattributed_feature_count": self.floor_source_missing,
            },
            "geometry_source_dataset_record_counts": dict(self.geometry_source_datasets.most_common()),
            "roof_height_count": self.roof_height_count,
            "duplicate_ids": self.duplicate_ids,
            "geometry_types": dict(self.geometry_types.most_common()),
            "source_dataset_record_counts": dict(self.source_datasets.most_common()),
            "source_property_record_counts": dict(self.source_properties.most_common()),
            "subtype_counts": dict(self.subtypes.most_common()),
            "class_counts": dict(self.classes.most_common()),
            "roof_shape_counts": dict(self.roof_shapes.most_common()),
        }


def inspect_overture(release: str, bbox: tuple[float, float, float, float]) -> dict:
    try:
        from overturemaps import record_batch_reader
        from overturemaps.core import StacIndexWarning
    except ImportError as error:
        raise RuntimeError("Install requirements-research-citywide.txt") from error

    collections = {}
    accumulators = {}
    for feature_type in ("building", "building_part"):
        collection_url = OVERTURE_COLLECTION_URL.format(
            release=release, feature_type=feature_type
        )
        collection = fetch_json(collection_url)
        if collection.get("license") != "ODbL-1.0":
            raise ValueError(f"Unexpected Overture license for {feature_type}: {collection.get('license')}")
        collections[feature_type] = {
            "id": collection.get("id"),
            "license": collection.get("license"),
            "feature_count": (collection.get("extra_fields") or {}).get("features"),
            "url": collection_url,
        }

        accumulator = FeatureAccumulator(feature_type)
        with warnings.catch_warnings():
            warnings.simplefilter("error", StacIndexWarning)
            reader = record_batch_reader(
                feature_type, bbox=bbox, release=release, stac=True,
                connect_timeout=30, request_timeout=180,
            )
        if reader is not None:
            for batch in reader:
                for record in batch.to_pylist():
                    accumulator.add(record)
        accumulators[feature_type] = accumulator

    parents = accumulators["building"].parent_ids
    part_parent_ids = accumulators["building_part"].part_parent_ids
    matched = len(parents.intersection(part_parent_ids))
    return {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": "Overture Maps Foundation",
        "release": release,
        "license": "ODbL-1.0",
        "aoi_wgs84_bbox": {
            "west": bbox[0], "south": bbox[1], "east": bbox[2], "north": bbox[3],
        },
        "collections": collections,
        "results": {
            "building": accumulators["building"].summary(),
            "building_part": accumulators["building_part"].summary(),
            "building_part_parent_ids_matched_in_bbox": matched,
            "building_part_parent_ids_not_in_bbox": len(part_parent_ids - parents),
        },
        "limitations": [
            "Selection is a WGS84 bounding-box query; exact city-boundary clipping occurs in a later geometry build.",
            "Overture is mixed-source conflated data; source records are counted but agreement between contributing sources is not independent accuracy validation.",
            "Height and floor coverage counts are attribute presence only; per-property source records and confidence must be used to distinguish community-mapped, LiDAR-derived, and ML-derived values.",
            "Even a community-mapped height is not automatically a surveyed measurement or independently verified.",
            "Source-record confidence is dataset-specific and must not be treated as height accuracy; Microsoft's Global ML Building Footprints documentation defines its confidence as footprint-detection confidence, not height-estimate accuracy.",
            "This report contains aggregate statistics only and no raw feature records, identifiers, addresses, or source geometries.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default="2026-12-16.0")
    parser.add_argument("--boundary-year", type=int, default=2026)
    parser.add_argument("--context-margin-m", type=float, default=1500.0)
    parser.add_argument("--output", default="artifacts/citywide-overture-inventory.json")
    parser.add_argument("--aoi-output", default="artifacts/stl-city-aoi.geojson")
    args = parser.parse_args()

    aoi = build_city_aoi(
        args.boundary_year, args.context_margin_m, proj_data_dir=args.proj_data_dir
    )
    bbox = tuple(aoi["bbox_wgs84"])
    report = inspect_overture(args.release, bbox)
    report["aoi"] = {
        "name": aoi["properties"]["name"],
        "census_geoid": aoi["properties"]["census_geoid"],
        "boundary_year": aoi["properties"]["boundary_year"],
        "context_margin_m": aoi["properties"]["context_margin_m"],
        "geometry_sha256": aoi["properties"]["geometry_sha256"],
        "source_url": aoi["properties"]["boundary_source_url"],
        "buffer_crs": aoi["properties"]["buffer_crs"],
        "production_project_crs": aoi["properties"]["production_project_crs"],
        "bbox_transform_operation": aoi["properties"]["bbox_transform_operation"],
        "bbox_transform_accuracy_m": aoi["properties"]["bbox_transform_accuracy_m"],
    }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    aoi_output = Path(args.aoi_output)
    aoi_output.parent.mkdir(parents=True, exist_ok=True)
    aoi_feature = {key: value for key, value in aoi.items() if key != "bbox_wgs84"}
    aoi_output.write_text(
        json.dumps({"type": "FeatureCollection", "features": [aoi_feature]},
                   indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["results"], indent=2, ensure_ascii=False))
    print(f"Citywide Overture inventory written to {output}")
    print(f"Buffered Census AOI written to {aoi_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
