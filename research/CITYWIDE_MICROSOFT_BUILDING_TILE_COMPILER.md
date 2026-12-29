# Citywide Microsoft building tile compiler

## Purpose

Compile the pinned Microsoft Global ML Building Footprints St. Louis snapshot into deterministic, spatially addressable building tiles for the city simulation. This is a provisional preview package, not the canonical production world bake.

## Source separation and licensing

The compiler emits two independent assets per occupied tile:

- **Microsoft geometry tile:** footprints, source provenance, boundary relation, and model-derived height values. License: CDLA-Permissive-2.0.
- **OSM semantic tile:** Microsoft feature references, explicitly matched OSM building classifications, and residential-landuse neighborhood context. It contains no geometry. License: ODbL-1.0.

The two files are separate so OSM-derived semantic relationships are not silently relicensed as Microsoft geometry. The semantic sidecar never infers individual occupancy from residential landuse.

## Coordinates and tile ownership

- Input: Microsoft GeoJSON geometry in EPSG:4326 / longitude-latitude order.
- Projected frame: EPSG:6344, metres, east/north.
- Temporary anchor: Library of Congress HAER site-level locator near the Gateway Arch.
- The anchor is a simulation convenience, not the approved surveyed midpoint between the Arch legs. A later origin correction is a translation-only rebuild.
- Tile size: 1,000 m by default.
- Each footprint is assigned exactly once using its polygon representative point and half-open integer tile coordinates. Complete source geometry is retained in its owner tile; polygons are not clipped at tile boundaries.

## Height policy

Microsoft height values are imagery-derived model estimates. Valid 1–150 m values are marked `imagery_ml_estimate`, low confidence, and unreviewed. Missing values remain unknown. Invalid or out-of-range values are quarantined and never extruded as accepted heights. Microsoft's footprint-detection confidence is not treated as a calibrated height-confidence value.

## Validation

The package validator checks:

- standalone tile-index SHA-256 and manifest/index agreement;
- compressed and uncompressed SHA-256, byte counts, and gzip decoding for every asset;
- unique tile and building IDs;
- exact owner-tile placement using representative points;
- valid Polygon/MultiPolygon geometry;
- strict height-method/confidence/review-state rules;
- one-to-one semantic-sidecar coverage without geometry;
- separate Microsoft CDLA and OSM ODbL asset declarations; and
- aggregate feature, semantic, height, and byte totals.

## Reproduction

Run the **Microsoft residential semantic context (research)** GitHub Actions workflow. It exports the pinned Microsoft and OSM snapshots, builds the OSM-derived geometry-free semantic sidecar, compiles the citywide tile package, validates all assets, and retains the outputs as a time-limited CI artifact.

```sh
python -m scripts.world.compile_citywide_microsoft_building_tiles \
  --microsoft-dir artifacts/source/microsoft \
  --semantic-dir artifacts/residential-context \
  --output-dir artifacts/citywide-building-tiles \
  --tile-size-m 1000

python -m scripts.world.validate_citywide_microsoft_building_tiles artifacts/citywide-building-tiles
```

## Current limits

- This step creates deterministic offline tiles; it does not yet stream them in the browser.
- The preview uses a provisional anchor, not the production Gateway Arch origin.
- Geometry is owner-tiled but not clipped into seam fragments.
- The citywide 2017 terrain surface is not yet generated; existing high-resolution terrain only covers the downtown preview AOI.
- Microsoft heights are visual estimates, not surveyed or independently validated measurements.
- Building identity migration, OSM building-part overlays, citywide roads, and camera-driven tile residency remain separate follow-on work.
