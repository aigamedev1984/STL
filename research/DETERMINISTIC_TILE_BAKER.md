# Deterministic owner-tile geometry baker

## Scope

The first baker is a research/build-tool prototype, not a production city asset pipeline. It consumes an already transformed, schema-valid STL world dataset in local [east,north,up] metres and requires an evidence-backed resolved Gateway Arch origin. It uses Shapely/GEOS to compute deterministic ownership anchors: polygon point-on-surface, line length midpoint, and representative points for point geometries. Local horizontal anchors are translated back into EPSG:6344 project coordinates using the dataset origin before global tile indexing.

## Output

The baker writes canonical JSON tile payloads, an STLTileManifest, and a content-addressed STLBakeManifest. Complete source snapshot/license/checksum and coordinate-operation/version records are mandatory explicit inputs. The bake manifest is verified against the actual tile payload and tile-manifest bytes before a build ID is reported. Feature IDs and tile records are sorted. Each feature is stored in exactly one canonical owner tile, with source geometry and provenance retained. Payloads are content-hashed and immediately checked by the existing tile manifest validator. A bake report records the source dataset digest, manifest digest, pipeline version, anchor method version, output digests, and geometry policy.

## Boundary policy and current limitation

This baseline deliberately stores the complete feature geometry in its owner tile. It does not clip geometry to tile bounds, create non-owning seam fragments, simplify geometry, build LODs, quantize positions, or generate 3D Tiles. Long roads and large polygons may therefore extend beyond their owner's tile bounds. This is a correctness-first ownership baseline for deterministic package experiments, not yet suitable for production streaming. A later clipping stage must preserve one canonical owner ID and prove seam continuity and no gaps/overlaps before replacing this policy.

## Reproduction

Install the isolated research dependencies from `requirements-research-overture.txt` (includes pinned Shapely and pyproj), then run:

`python3 scripts/world/bake_world_tiles.py dataset.json --snapshot-id SNAPSHOT --release RELEASE --tile-size-m 256 --source-snapshots-json source-snapshots.json --coordinate-operations-json coordinate-operations.json --output-dir build/world`

The dataset must pass `validate_world_dataset.py` and have a resolved evidence-backed origin. Outputs can be checked with `validate_tile_manifest.py build/world/tile-manifest.json --payload-root build/world`.

## Non-goals

No renderer/runtime integration, tile streaming, 3D Tiles serialization, geometry clipping, LOD generation, height recovery, vertical datum conversion, or positional accuracy claim is included.

The output `bake-manifest.json` binds the dataset digest, resolved origin evidence, source snapshots, coordinate operations, tile manifest, settings, and output checksums to one deterministic build ID. `bake-report.json` records that build ID and the bake-manifest digest. The bake manifest is excluded from its own output list to avoid a recursive checksum; the report records its digest separately.

## Geometry clipping primitive (research stage)

A separate Shapely/GEOS primitive clips valid 3D GeoJSON geometry to tile rectangles and retains interpolated Z values at cut edges. It discards lower-dimensional boundary-only contacts and provides a partition QA function that checks both coverage gaps and positive-area/positive-length overlaps. Tests cover polygon and line seams, interpolated Z, boundary-only contacts, invalid inputs, gaps, and overlaps.

This primitive is not yet integrated into the tile baker. It does not yet define the final fragment-reference payload schema, tile-neighbor discovery, or full production seam policy. Feature ownership remains exactly once in the existing baker until the fragment contract and integration tests are complete.
