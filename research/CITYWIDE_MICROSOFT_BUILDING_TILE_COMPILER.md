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


## First citywide build results (2026-12-29)

The pinned CI run completed successfully and retained a 78.9 MiB source-and-output artifact. The validated tile package contains:

| Measure | Result |
|---|---:|
| Microsoft building footprints | 152,283 |
| Occupied 1 km tiles | 297 |
| Compressed geometry tiles | 25,431,185 bytes |
| Compressed semantic sidecars | 6,603,214 bytes |
| Combined compressed tile assets | 32,034,399 bytes |
| Uncompressed tile assets | 175,685,080 bytes |
| Buildings with imagery-derived height values | 151,470 (99.47%) |
| Buildings with unknown height | 813 |
| Buildings in residential-landuse context | 133,168 (87.45%) |
| Explicit OSM building semantic matches | 14,712 |

All 152,283 geometry records are Polygon features in this snapshot. The busiest tile contains 2,153 buildings; the median occupied tile contains 430. These figures help size the future streaming/cache design but do not establish a safe GPU draw-call budget.

The semantic sidecar class totals are 2,756 residential, 793 ancillary, 707 non-residential, and 10,456 unclassified among the 14,712 explicit OSM matches. The remaining records have no explicit building-class transfer. Residential landuse context is a separate neighborhood-level signal and must not be interpreted as individual building occupancy.

The successful CI workflow completed the source/semantic contract tests, Microsoft export, OSM export and validation, semantic-sidecar build, deterministic tile compilation, tile-package validation, and source/sidecar checksum checks. The package's two tile layers total about 32.0 MB compressed, excluding the source snapshots and ancillary manifests/index. The retained workflow artifact is 82,713,974 bytes and expires after 14 days.

**Interpretation:** this proves that a repeatable citywide building-tile package can be produced and validated from the selected open datasets. It does not yet prove browser streaming, visual alignment, height accuracy, or production-origin accuracy. The anchor remains provisional; the browser should not load all 297 tiles at once. The next engineering step is a small runtime integration using the existing spatial tile index, bounded request concurrency, camera-visible tile selection, and an LRU byte-budget cache, followed by a browser verification pass.
