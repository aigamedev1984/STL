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
