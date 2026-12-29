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

The initial CI audit confirms that a 0.2 m operation **does exist for the generic NAD83 source CRS (EPSG:4269) and its projected form EPSG:26915** into EPSG:6344. PROJ selects a NADCON5 chain through NAD83(HARN), NAD83(FBN), NAD83(NSRS2007), and NAD83(2011). That chain requires four CONUS grids, all of which were absent from the pinned pyproj/PROJ environment at baseline. The 0.2 m figure is the stated operation accuracy, not a promise about the accuracy of source features.

For comparison, the audit reports:
- EPSG:4326 WGS 84 (Overture/OSM): a no-grid operation with stated accuracy 2.0 m.
- EPSG:3857 Web Mercator (CityWorks): inverse projection plus the same WGS 84-to-NAD83(2011) operation, stated accuracy 2.0 m.
- EPSG:4269 NAD83 and EPSG:26915 NAD83 / UTM 15N: the 0.2 m NADCON5 chain, unavailable until its four grids are installed.
- EPSG:4152 NAD83(HARN): a 0.15 m NADCON5 operation requiring the HARN-to-FBN, FBN-to-NSRS2007, and NSRS2007-to-2011 CONUS grids.
- EPSG:4759 NAD83(NSRS2007): a 0.05 m NADCON5 operation requiring the NAD83(2007)-to-NAD83(2011) CONUS grid.
- EPSG:6318 NAD83(2011): direct projection to EPSG:6344, with no datum-shift grid required.

Therefore the 0.2 m chain is relevant to a source whose **actual datum is NAD83 (1986)**, such as a verified EPSG:4269 Census boundary. It is not the correct transformation for WGS 84 Overture/OSM data. The Missouri GRS service advertises EPSG:26915 but does not identify the datum realization; do not apply the NAD83(1986) chain until MDA/NGS metadata confirms that realization.

The pinned grid bundle is defined in `research/NADCON5_GRID_MANIFEST.json`. It contains four NOAA NGS NADCON5 CONUS grids totalling 95,308,700 bytes. CI downloads them from the PROJ-data CDN and validates the TIFF signature, exact byte size, SHA-256, and NOAA source provenance. The subsequent PROJ audit verifies that the selected operation uses the required grids and that PROJ marks them open-license. The binary grids are not committed to the repository or loaded by the browser; they are retained in a 14-day GitHub Actions artifact.

The grid-enabled audit compares PROJ results from the original source-frame coordinates with published NOAA NGS NCAT target coordinates for three controls:

| PID | Source frame | PROJ-to-NCAT residual | Source-position limitation |
|---|---|---:|---|
| JC0188 | NAD83(1986), EPSG:4269 | 0.000582 m | Datasheet horizontal position estimate +/- 3 m |
| JC1598 | NAD83(HARN), EPSG:4152 | 0.000272 m | Third-order position; no numeric local/network accuracy published |
| JC1590 | NAD83(HARN), EPSG:4152 | 0.000337 m | Third-order position; no numeric local/network accuracy published |

These sub-millimetre residuals validate that the local PROJ transformations reproduce the NGS NCAT transformations for the same input coordinates. They do **not** establish sub-millimetre monument accuracy or source-feature positional accuracy. The JC0188 mark remains approximately +/- 3 m horizontally; the two HARN marks have third-order classifications without numeric local/network accuracy in their datasheets.

The source-specific audit script `scripts/world/audit_coordinate_operations.py` uses pyproj's `TransformerGroup` over the St. Louis AOI, rejects ballpark-only candidates, and reports:
- all available operation candidates and their stated accuracies;
- unavailable candidates and the grid files they require;
- each required grid's availability, URL, and open-license metadata;
- the pyproj/PROJ versions and PROJ data directory;
- whether PROJ network access was enabled;
- the three NGS NCAT comparison residuals.

The world pipeline first records the no-grid baseline, acquires the four pinned grids, then repeats the operation audit with network access disabled and requires every listed source CRS to have a best available non-ballpark operation. It does not transform or rewrite production geometry, choose a source datum by guess, perform vertical conversion, or change browser assets.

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

For a source whose verified datum requires NADCON5 (for example, a confirmed NAD83(1986) EPSG:4269 source), pass the local grid directory explicitly:

```sh
.venv-projection/bin/python scripts/world/coordinate_transform.py \
  --dataset resolved-world-dataset.json \
  --source-crs EPSG:4269 \
  --source-vertical-crs EPSG:5703 \
  --grid-dir artifacts/nadcon5-grids \
  --coordinate -90.1851111111 38.62415 136.310
```

When `--grid-dir` is supplied, the converter verifies all four files against the committed `research/NADCON5_GRID_MANIFEST.json` (exact byte sizes and SHA-256) before registering the directory with PROJ. It disables PROJ network access, fails closed if a file is missing or modified, and records the resolved grid directory and manifest SHA-256 in the transform report. The grid files must first be acquired through `scripts/world/acquire_nadcon5_grids.py`; do not pass an arbitrary or unverified folder.

The example coordinate is illustrative input only, not an accepted surveyed origin or production feature. The repository's Gateway Arch origin remains unresolved; therefore no production local-coordinate dataset can yet be emitted.

## Explicit non-goals

This version transforms supported GeoJSON-shaped 3D Point, MultiPoint, LineString, MultiLineString, Polygon, and MultiPolygon coordinate arrays in vectorized horizontal batches. It does not resolve source vertical datums, infer missing source CRS, apply geoid grids, select a production origin, assert source accuracy, reconcile topology, or bake tiles. Those require separate source-specific validation and versioned contracts.


## Geometry transformation API

The transform module exposes transform_geometry for supported 3D geometry types. It preserves geometry nesting and additional metadata, transforms all horizontal positions in a vectorized pyproj operation, and subtracts the local origin from the vertical coordinate only after exact vertical CRS matching. This is a geometry-coordinate operation, not a topology repair or validity check; run the independent world-dataset validator and geometry QA after transformation.
