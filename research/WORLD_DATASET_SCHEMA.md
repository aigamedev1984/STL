# Engine-neutral world dataset contract

The STL world dataset is the geographic source of truth consumed by future runtime and renderer adapters. It is intentionally independent of Three.js, browser APIs, and any tile-format decision.

## Coordinate contract

- Source/project horizontal CRS: EPSG:6344 (NAD83(2011) / UTM zone 15N).
- Internal baked geometry coordinates: local metres in **[east, north, up]** order.
- Source geographic coordinates and vertical references must be retained in provenance; source heights/elevations are not silently mixed.
- The approved local anchor is the ground-level midpoint between the Gateway Arch legs. Its exact projected coordinates and elevation are not yet independently established. Therefore the initial contract permits an explicit `unresolved` origin but forbids placeholder/guessed coordinates. A resolved origin requires evidence references.
- The renderer adapter alone maps [east, north, up] into the eventual Three.js axes after handedness and precision tests.

## Dataset envelope

A dataset uses `type: "STLWorldDataset"`, `schema_version: "1.0.0"`, `coordinate_reference`, `local_origin`, and `features`. Every feature has a stable string ID, a domain kind, geometry, and at least one provenance record. Building features additionally carry a height state. Missing heights are explicit: `metres: null`, `method: "unknown"`, and `confidence: "unknown"`.

Imagery-derived machine-learning heights use `method: "imagery_ml_estimate"` with a versioned model/dataset identifier. They must remain `review_state: "unreviewed"` and use only `confidence: "low"` or `"unknown"` until independently validated. The model's footprint-detection confidence must not be copied into height confidence: it is not a calibrated estimate of vertical accuracy. Microsoft ML heights may be used for provisional visual massing, but they are never labelled measured or accepted by this schema rule.

Supported initial feature kinds are building, road, terrain, water, vegetation, and landmark. Geometry is GeoJSON-shaped, but positions are local 3D [east,north,up] metre tuples; the dataset is not advertised as RFC 7946 longitude/latitude GeoJSON.

## Validation

The standard-library validator enforces the envelope, CRS/axis contract, origin gate, stable unique IDs, finite 3D positions, supported geometry types, closed polygon rings, provenance completeness, and building-height confidence rules.

```sh
python3 -m unittest tests.world.test_world_dataset -v
python3 scripts/world/validate_world_dataset.py path/to/world-dataset.json
```

This first schema contract is deliberately narrow. It does not yet define topology reconciliation, roads/network connectivity, terrain raster/mesh encoding, tile ownership, or runtime streaming state. Those are separate contracts and must be versioned without making the geographic schema renderer-specific. The source-to-project horizontal transformation and evidence-gated local-origin conversion are defined separately in `research/COORDINATE_TRANSFORMS.md` and implemented by `scripts/world/coordinate_transform.py`.
