# Citywide Persistent Identity Reconciliation

**Audit/build date:** 2026-12-31  
**Candidate:** `stl-world-2026-12-31-snapshot-a`  
**Candidate status:** `candidate_incomplete`  
**Deployable:** `false`  
**Implementation:** `scripts/world/build_citywide_identity_registry.py`  
**Review PR:** [#313 — Build citywide persistent world identity registry](https://github.com/aigamedev1984/STL/pull/313)

## Purpose and limits

This adapter creates a reproducible citywide persistent-identity registry from the current candidate packages. It preserves the existing downtown identity history and provides stable identity references independent of tile boundaries, geometry fragments, meshes, or Unity GameObjects.

The output is an identity build product, **not** a deployable world package, a Unity import, or a completed semantic graph. The candidate remains non-deployable. The adapter does not change geometry, infer building-to-building matches, create addresses, or claim that every source feature is a verified physical-world object.

## Candidate reconciliation

The adapter independently verified all **5,557** files declared by `world-release.json` against their byte counts and SHA-256 hashes before consuming the source layers. Gzip parsing is bounded by a 64 MiB per-asset decompression limit and a 1 GiB aggregate decompression budget; individual tiles are capped at 10,000 features and JSONL records at 1 MiB. The release manifest is capped at 10,000 assets, 128 MiB per compressed asset, and 512 MiB total compressed assets; source-feature count is capped at 500,000. The actual run decompressed **287,803,600 bytes**, within those limits.

| Source layer | Source identities | Treatment |
|---|---:|---|
| Microsoft building footprints | 152,283 | One building identity per source footprint, using Microsoft source provenance |
| OSM roads | 69,320 | One source feature per unique OSM way from the road feature catalog |
| OSM green space | 17,722 | Deduplicated from 21,527 clipped tile fragments by `source_feature_id` |
| OSM water | 1,090 | Deduplicated from 1,741 clipped tile fragments by `source_feature_id` |
| Overture Places | 27,405 | Includes assigned, unassigned, and ambiguous place records |
| OSM POIs | 1,127 | Kept as place identities, not building identities |
| Residential estimates | 3,508 | Separate approximate building identities using source-sidecar provenance |
| **Total current source features** | **272,455** | |

The 27,405 Overture Places reconcile as 15,077 assigned to building records, 12,189 unassigned, and 139 ambiguous. Unassigned and ambiguous records retain their own `place` identities but receive no building binding. OSM POIs use their own OSM node/way/relation source IDs.

The 3,508 residential estimate footprints are low-confidence source-derived estimates, not measured building footprints. They are represented as separate building identities, not silently merged with Microsoft footprints. Their estimate confidence, method, storey, roof and other attributes remain in their source semantic sidecar; this identity registry does not turn estimates into verified measurements.

## Resulting registry

| Entity type | Identity entries |
|---|---:|
| Building | 156,228 |
| Road | 68,611 |
| Connector | 5,182 |
| Place | 28,532 |
| Vegetation | 17,722 |
| Water | 1,090 |
| **Total** | **277,365** |

The registry contains **281,060 feature bindings**. All **8,605** existing downtown feature bindings are preserved: 437 building, 2,986 road, and 5,182 connector bindings. Previous identities that are not matched by the current citywide source set are retained; absence from a partial or changed source package is not treated as proof that a physical entity ceased to exist.

## Road identity continuity

The existing downtown registry contains 2,986 road identities and 3,930 unique OpenStreetMap `upstream:road` source aliases.

- **3,695 of 3,930** previous OSM road aliases match the citywide road feature catalog.
- Those source aliases preserve **2,637** existing road identities.
- **235** previous OSM road aliases do not match this candidate.
- **349** previous road identities have no matching current OSM source alias and remain retained, not retired or deleted.
- The candidate contains 69,320 unique road ways. Multiple current OSM ways can legitimately map to one previously established road identity where that identity already carried multiple source aliases. This is why alias-match count and matched-identity count differ.

The road adapter uses `openstreetmap / upstream:road / w<OSM-way-id> / ODbL-1.0`, which matches the existing registry's source-alias convention.

The candidate's business index also contains a one-record summary discrepancy: `osm_poi_categorized_inside_building_count` reports **1,128**, while the materialized OSM place records in business tiles total **1,127**. The adapter uses the actual unique place records (1,127) and reports the mismatch explicitly rather than inventing an identity for a missing record. The upstream summary needs reconciliation before the release envelope is accepted.

## Explicit exclusions and safeguards

1. **No automatic Microsoft-to-OSM building identity merge.** The candidate contains 13,818 Microsoft building semantic records with an `osm_source_feature_id`, but the emitted sidecar does not retain the match method, confidence, and uniqueness evidence needed to safely merge physical building identities. Those links remain semantic evidence only.
2. **No address identity or runtime address index.** Addresses are not required for the game and are excluded from this registry.
3. **No separate bridge identity.** Bridge inventory remains road-linked metadata/candidate rendering evidence. A bridge record does not automatically represent a distinct persistent object.
4. **No geometry-fragment identities.** Green-space and water fragments are deduplicated to their original OSM source feature.
5. **No silent identity reassignment.** Duplicate source IDs, alias conflicts, typed-binding conflicts, incomplete tile/sidecar pairs, unsafe paths, symlinks, checksum failures, or unexplained count differences fail the build.
6. **No silent retirement.** Existing identities and their previous preview bindings remain in the registry until a reviewed lifecycle migration explicitly changes them.

## Reproduction

From the repository root:

```bash
python -m scripts.world.build_citywide_identity_registry \
  /path/to/static-world-release \
  /path/to/citywide-world-identities.json \
  --allow-incomplete-candidate \
  --report /path/to/citywide-identity-report.json
```

The explicit `--allow-incomplete-candidate` flag is required for this current candidate. It permits audit/reconciliation only; it does not change the candidate's deployability status.

## Remaining integration work

- Generate and validate a release-level package manifest that references this registry and all required citywide layer packages.
- Decide which identity and feature bindings are exposed in the production runtime package versus retained as migration/history records.
- Rebuild the semantic graph against the complete citywide registry, with typed edge provenance and no guessed building/place associations.
- Validate cross-layer referential integrity and package size/resource limits.
- Resolve the production coordinate origin and terrain registration before declaring the world package production-ready.
- Add dense-city, residential, riverfront, park, tile-boundary and edge-of-coverage fixtures.

This reconciliation completes the first reproducible citywide identity-generation step. It does **not** close Phase 1 by itself.
