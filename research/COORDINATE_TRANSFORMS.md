# Coordinate transformation contract

## Scope and invariants

This is a preprocessing-only contract. The browser runtime and Three.js renderer must never perform source-CRS conversion or define geographic truth.

- Project horizontal CRS: **EPSG:6344** (NAD83(2011) / UTM zone 15N), metres.
- Local geometry tuple: **[east, north, up] metres**.
- Geographic source input order is explicitly **longitude, latitude**. Projected source input order follows the source CRS axes; the converter uses an explicit XY policy and records it.
- Horizontal coordinates are transformed to EPSG:6344 before subtracting the evidence-backed Gateway Arch ground-level midpoint.
- The origin must be marked resolved, declare horizontal_crs EPSG:6344 and an explicit vertical_crs identifier, include finite easting/northing/elevation, and cite non-empty evidence. The standard-library world validator enforces these fields. An unresolved origin is a hard stop.
- The converter performs **no vertical datum conversion**. Source and origin vertical CRS identifiers must match exactly. GEOID03, GEOID09, GEOID12B, ellipsoidal height, and NAVD88 labels must not be treated as interchangeable.
- Ballpark-only operations, absent CRS metadata, non-finite values, failed transforms, and missing origin evidence are rejected.

## Source-specific operation audit

Do not assign one transformation accuracy to the entire city dataset. Source CRS and datum realization must be identified per source before the transformation is selected.

The current source inventory includes materially different cases:

| Source | Published/input CRS evidence | Handling |
|---|---|---|
| Overture and OpenStreetMap GeoJSON | Geographic longitude/latitude; expected WGS 84 / EPSG:4326 | Audit the selected WGS 84-to-EPSG:6344 operation; do not relabel as NAD83(2011). |
| Census TIGER/Line boundary | NAD83 geographic / EPSG:4269 metadata | Confirm source vintage and realization, then use the matching operation. |
| Missouri GRS control service | EPSG:26915 layer metadata | Realization is not identified by the layer CRS label alone; cross-check each station against its current NGS record. |
| CityWorks building layer | Web Mercator / EPSG:3857 | Inverse-project and transform with a documented operation; source geometry remains research-only. |
| USGS 2017 LiDAR | EPSG:6344 horizontal, EPSG:5703 vertical, GEOID12B | Already in the project horizontal CRS; preserve the compound horizontal/vertical metadata and do not reproject unnecessarily. |
| NGS survey controls | Varies by PID and epoch | Use the actual datasheet/API datum realization and authoritative NGS NCAT/NADCON operation; preserve source position uncertainty separately. |

The 4.0 m value in `research/results/citywide-data-inventory-2026-12-28.json` describes the temporary AOI bounding-box inverse-projection/acquisition calculation in EPSG:26915. It is not a measured error for Overture/OSM building geometry and is not an allowed production geometry transformation. The inventory explicitly limits that operation to buffered acquisition.

An earlier interim note suggesting a 0.2 m transformation for the project must not be treated as established. The repository's existing NCAT research reports local transformation-error estimates for specific NGS marks (for example, roughly 0.02 m for the JC0188 NAD83(1986)-to-NAD83(2011) operation), but those values are datum- and station-specific and do not establish a general 0.2 m operation for WGS 84, NAD83, OSM, or Overture.

The source-specific audit script `scripts/world/audit_coordinate_operations.py` uses pyproj's `TransformerGroup` over the St. Louis AOI, rejects ballpark-only candidates, and reports:
- all available operation candidates and their stated accuracies;
- unavailable candidates and the grid files they require;
- each required grid's availability, URL, and download/license metadata where supplied;
- the pyproj/PROJ versions and PROJ data directory;
- whether PROJ network access was enabled.

The audit is metadata-only. It does not download missing grids, transform source data, choose a source datum by guess, or change production assets. Its CI report is retained as a workflow artifact. A grid may be pinned only after the correct operation is matched to a verified source realization and its official provenance/license/checksum are recorded.

## Operation provenance

Every conversion report records source and target CRS, axis policy, selected PROJ operation description, reported operation accuracy (when supplied by PROJ), pyproj version, PROJ version, and the explicit absence of vertical conversion. Reported operation accuracy describes the coordinate operation, not the source survey's positional accuracy.

## Usage

Install the isolated research dependency and run:

```sh
python3 -m venv .venv-projection
.venv-projection/bin/pip install -r requirements-research-projection.txt
.venv-projection/bin/python scripts/world/coordinate_transform.py \
  --dataset resolved-world-dataset.json \
  --source-crs EPSG:4326 \
  --source-vertical-crs EPSG:5703 \
  --coordinate -90.1848 38.6247 132.5
.venv-projection/bin/python -m unittest tests.world.test_coordinate_transform -v
```

The example coordinate is illustrative input only, not an accepted surveyed origin or production feature. The repository's Gateway Arch origin remains unresolved; therefore no production local-coordinate dataset can yet be emitted.

## Explicit non-goals

This version transforms supported GeoJSON-shaped 3D Point, MultiPoint, LineString, MultiLineString, Polygon, and MultiPolygon coordinate arrays in vectorized horizontal batches. It does not resolve source vertical datums, infer missing source CRS, apply geoid grids, select a production origin, assert source accuracy, reconcile topology, or bake tiles. Those require separate source-specific validation and versioned contracts.


## Geometry transformation API

The transform module exposes transform_geometry for supported 3D geometry types. It preserves geometry nesting and additional metadata, transforms all horizontal positions in a vectorized pyproj operation, and subtracts the local origin from the vertical coordinate only after exact vertical CRS matching. This is a geometry-coordinate operation, not a topology repair or validity check; run the independent world-dataset validator and geometry QA after transformation.
