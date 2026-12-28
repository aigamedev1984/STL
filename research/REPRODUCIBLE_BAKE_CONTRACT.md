# Reproducible world-bake manifest contract

## Production gate

A production bake is not valid until the Gateway Arch ground-level midpoint origin is resolved from independent evidence. The bake manifest validator intentionally rejects unresolved origins. Research-only package experiments may use a separate clearly labelled fixture and must not be promoted as production city data.

## Build identity

The manifest contains a canonical build_inputs object and a build_id equal to SHA-256 of UTF-8 JSON serialized with sorted object keys, compact separators, Unicode preserved, and NaN/infinity prohibited. Inputs include pipeline and world-schema versions, world-dataset checksum, complete source snapshot IDs/releases/licenses/checksums, coordinate operation provenance, resolved origin metadata/evidence, tile-manifest checksum, and explicit bake settings. Any change to an input requires a new build_id.

Source snapshots and coordinate operations are sorted by stable source/CRS keys. The validator rejects duplicates and non-deterministic ordering. Every output is listed in lexicographic path order with byte count and SHA-256. Supplying an output root verifies every file's existence, size, and digest while preventing path traversal.

## Validation

Run tests with: python3 -m unittest tests.world.test_bake_manifest -v
Validate metadata with: python3 scripts/world/validate_bake_manifest.py path/to/bake-manifest.json
Verify output files with: python3 scripts/world/validate_bake_manifest.py path/to/bake-manifest.json --output-root path/to/output

## What this contract does not do

It does not bake geometry, choose a tile format or tile size, validate geometric accuracy, transform vertical datums, or establish browser/GPU performance. It is the reproducibility and provenance gate around a future deterministic baker. A successful manifest validation is not proof of city-data accuracy.
