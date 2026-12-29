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

## Tile fragment payload contract v1.1 (validator baseline)

The next payload contract separates canonical feature metadata from per-tile geometry:
- `features` contains the complete non-geometric feature record only in its canonical owner tile. The original geometry is not duplicated in metadata.
- `fragments` contains geometry fragments for every tile intersected by the feature. Each record has deterministic `fragment_id = feature_id + "@" + tile_id`, `feature_id`, `owner_tile_id`, and 3D `geometry`.
- A fragment-only tile may have an empty `owned_feature_ids`; it still has a non-empty fragment list.
- Point and multipoint features remain only in their half-open canonical owner tile. Polygon and line fragments may share seam boundary points/edges, but may not overlap in positive area/length.
- The validator requires exactly one owner metadata record, exactly one owner-tile fragment, valid 3D fragment geometries, exact source feature ID agreement, and a complete non-overlapping 2D coverage partition reconstructed against the original source dataset.

The validator is a contract gate, not yet integrated into `bake_world_tiles.py`. Existing production bake output remains schema 1.0 and complete-geometry owner-only until the next integration change. This staged separation prevents a partially implemented fragment scheme from silently changing current tile output.

## Integrated fragment payload v1.1

The owner-tile baker now emits payload schema 1.1.0. Semantic feature metadata appears exactly once in the canonical owner tile without the source geometry. Each intersected tile stores one deterministic geometry fragment record, `feature_id@tile_id`, with a reference to the canonical owner. Fragment-only tiles are valid. The baker validates every output package against the original source dataset before writing the final bake manifest/report.

Candidate tile coverage uses half-open ranges to avoid creating zero-measure neighbors at maximum boundaries. Point components in MultiPoint features are grouped by their own deterministic half-open tile, avoiding duplicate seam points. Line/polygon fragments may share zero-measure seam contacts; the partition validator rejects gaps and positive-dimensional overlap. Features spanning more than 10,000 candidate tiles are rejected for review rather than causing unbounded bake work.

## Deterministic geometry LOD preparation

A new whole-feature LOD preparation primitive applies topology-preserving simplification to the complete source geometry before any tile clipping. The current conservative levels use horizontal Hausdorff tolerances of 0 m, 0.1 m, 0.25 m, and 0.5 m for all feature kinds, including roads and building footprints. Each candidate retains 3D coordinates, must remain valid and the same geometry type, and must stay within its declared 2D Hausdorff error budget.

LOD is not yet integrated into tile payload generation. The sequence is intentionally whole-feature first, then clip each LOD to tile boundaries; independently simplifying neighboring tile fragments is prohibited because it can move seam vertices and create cracks. The tolerances are research defaults, not approved final visual/performance settings.

## LOD-integrated fragment payloads

Tile payload v1.1 fragments now carry a geometry map for the declared whole-feature LOD set (lod0–lod3). The baker simplifies each complete source feature, then clips each LOD to the same tile boundaries. The fragment validator independently regenerates the source LODs and verifies complete partition coverage/no positive-dimensional overlap for each level. The conservative tolerances prioritize preserving Saint Louis street geometry and building footprints over maximum vertex reduction. They remain subject to measured package-size/performance benchmarking; no runtime distance selection or automatic geometry budget is claimed.

## Deterministic tile spatial index

A runtime-neutral spatial-index primitive now derives a deterministic tile coordinate lookup and eight-way neighbor graph from the baked manifest. It also provides half-open point ownership and AABB intersection queries. It is not yet emitted as a separate bake artifact or connected to a browser streaming manager; it establishes and tests the lookup contract independently.

## Bake-emitted spatial index and payload measurements

The bake now emits `tile-spatial-index.json` alongside tile payloads and the canonical tile manifest. Its SHA-256 and byte count are included in the reproducibility bake manifest. The bake report records per-tile raw bytes and deterministic gzip level-9 bytes, aggregate totals, and uncompressed canonical JSON geometry byte sums by LOD. LOD sums are diagnostic measurements, not separate downloadable resource sizes; all LODs remain embedded in each tile payload.

## Tile residency planning contract

A pure, deterministic planning primitive now selects a bounded desired tile set from the spatial index using point-to-tile-AABB distance, optional non-negative importance weights, stable ID tie-breaking, and mandatory pinned tiles. It returns explicit load and eviction candidates but performs no I/O. It is not a streaming manager: it does not model frustum visibility, asynchronous requests, cancellation, memory-byte budgets, decode/GPU costs, cache recency, or failure recovery.


## Independent LOD resource package contract (2026-12-28)

Tile payload schema 1.2.0 keeps canonical owner metadata and base geometry fragments, but no longer embeds all simplified geometries. Each tile payload references one separately addressable resource for each declared LOD. Resource paths, byte counts, and SHA-256 digests are recorded in the payload and included in the reproducible bake output inventory.

Each LOD resource uses schema 1.0.0 and identifies its tile, LOD, source snapshot, and sorted fragment geometries. The validator verifies resource paths stay inside the bake root, checks byte counts and hashes, matches each resource fragment to a base fragment, and reconstructs every whole-feature LOD partition across all tiles. Whole-feature simplification still occurs before clipping; per-fragment simplification remains prohibited.

The bake report records raw and deterministic gzip byte counts separately for tile payloads and LOD resources, including combined totals. These gzip values are local estimates, not measured HTTP transfer sizes. Independent resources enable selective LOD downloads, but a browser runtime and camera-distance LOD selector are not yet implemented.


## Apples-to-apples LOD packaging comparison

Each bake now reconstructs the former monolithic v1.1 tile payload from the same in-memory source features, base fragments, and whole-feature LOD fragments. It compares that baseline with the v1.2 split package for the same tile IDs and source snapshot.

The report includes:
- Legacy one-file tile package sizes containing all LODs.
- Split-package sizes containing the base tile plus exactly one selected LOD resource per tile.
- Split-package sizes when all LOD resources are downloaded.
- Raw and deterministic gzip byte deltas for each selected LOD against the legacy all-LOD download.

This is a deterministic packaging comparison, not a browser benchmark. Gzip streams are measured per file and summed; HTTP headers, CDN caching, request latency, decode cost, GPU memory, and frame time are not represented. A smaller selected-LOD byte total demonstrates potential transfer reduction only; it does not prove better end-to-end performance.
