#!/usr/bin/env python3
"""Extract a bounded FEMA/ORNL USA Structures research subset for STL QA.

This is a source-completeness audit, not a production compiler. The geographic
window intentionally matches the existing citywide Microsoft source context
window so the two inventories can be compared in a common area.
"""
from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from typing import Any

PARQUET_URL = "https://parquetry.geomermaids.com/structures/latest/state=MO/structures.parquet"
# Existing citywide Microsoft source AOI, including its 1.5 km context margin.
STL_AOI_BBOX = (-90.33776157473699, 38.518468256863926, -90.14942165717385, 38.78782896384241)
FIELDS = [
    "UUID", "OCC_CLS", "PRIM_OCC", "SEC_OCC", "OUTBLDG", "HEIGHT",
    "SQMETERS", "SQFEET", "H_ADJ_ELEV", "L_ADJ_ELEV", "PROD_DATE",
    "SOURCE", "LONGITUDE", "LATITUDE", "IMAGE_NAME", "IMAGE_DATE",
    "VAL_METHOD", "REMARKS", "POP_MEDIAN", "POP_CI95_LOWER",
    "POP_CI95_UPPER", "CENSUSCODE", "STATE_FIPS",
]


def extract_aoi(output: Path, summary_path: Path) -> dict[str, Any]:
    try:
        import duckdb
    except ImportError as error:
        raise RuntimeError("Install pinned DuckDB before running this research extraction.") from error

    connection = duckdb.connect(":memory:")
    try:
        connection.execute("INSTALL httpfs")
        connection.execute("LOAD httpfs")
        connection.execute("INSTALL spatial")
        connection.execute("LOAD spatial")
        columns = [row[0] for row in connection.execute(
            "DESCRIBE SELECT * FROM read_parquet(?)", [PARQUET_URL]
        ).fetchall()]
        geometry_column = next((name for name in columns if name.lower() in {"geometry", "geom", "wkb_geometry"}), None)
        if geometry_column is None:
            raise RuntimeError("USA Structures GeoParquet has no recognized geometry column.")
        fields = [name for name in FIELDS if name in columns]
        projection = ", ".join('"' + name.replace('"', '""') + '"' for name in fields)
        geom = '"' + geometry_column.replace('"', '""') + '"'
        minx, miny, maxx, maxy = STL_AOI_BBOX
        sql = f"""
          SELECT {projection}, ST_AsGeoJSON({geom}) AS geometry_geojson
          FROM read_parquet(?)
          WHERE ST_Intersects({geom}, ST_MakeEnvelope(?, ?, ?, ?))
        """
        rows = connection.execute(sql, [PARQUET_URL, minx, miny, maxx, maxy]).fetchall()
        output.parent.mkdir(parents=True, exist_ok=True)
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        occupancy = Counter()
        source = Counter()
        validation = Counter()
        image_dates = Counter()
        residential = 0
        with gzip.open(output, "wt", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                values = dict(zip(fields + ["geometry_geojson"], row))
                geometry = json.loads(values.pop("geometry_geojson"))
                occupancy[str(values.get("OCC_CLS") or "Unknown")] += 1
                source[str(values.get("SOURCE") or "Unknown")] += 1
                validation[str(values.get("VAL_METHOD") or "Unknown")] += 1
                image_dates[str(values.get("IMAGE_DATE") or "Unknown")] += 1
                if values.get("OCC_CLS") == "Residential":
                    residential += 1
                feature = {
                    "type": "Feature",
                    "id": values.get("UUID"),
                    "geometry": geometry,
                    "properties": values,
                }
                stream.write(json.dumps(feature, default=str, separators=(",", ":")) + "\n")

        report = {
            "schemaVersion": "1.0.0",
            "source": {
                "name": "FEMA / ORNL USA Structures",
                "url": PARQUET_URL,
                "license": "U.S. Government Works (Data.gov catalog)",
                "attribution": "Oak Ridge National Laboratory; FEMA Geospatial Response Office",
                "missouriDeliveryVintage": "2025-09-13",
                "mirrorLastUpdated": "2026-12-12",
                "minimumStructureAreaSquareFeet": 450,
            },
            "aoi": {
                "bboxWgs84": list(STL_AOI_BBOX),
                "matchesExistingMicrosoftSourceContextAoi": True,
            },
            "summary": {
                "featureCount": len(rows),
                "residentialCount": residential,
                "occupancyCounts": dict(sorted(occupancy.items())),
                "sourceCounts": dict(sorted(source.items())),
                "validationMethodCounts": dict(sorted(validation.items())),
                "imageryDateCounts": dict(sorted(image_dates.items())),
                "geometryAsset": output.name,
            },
            "limitations": [
                "This AOI includes the 1.5 km context margin and is not clipped to the municipal boundary.",
                "The source documentation describes an approximate 450 sq ft inclusion threshold; some returned polygons have smaller recorded areas, and small structures may be underrepresented.",
                "Some features have older imagery dates or unverified validation methods.",
                "This extraction is a research comparison layer, not approved production geometry.",
            ],
        }
        summary_path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
        return report
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()
    report = extract_aoi(args.output, args.summary)
    print(json.dumps(report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
