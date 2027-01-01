# Phase 1 Architecture and Identity — Second-Pass Audit

**Audit date:** 2026-12-31  
**Scope:** Unity survival architecture, world-package consumption profile, persistent identity contract, identity builder/validators, browser identity index, and the existing geometry benchmark boundary.  
**Disposition:** Architecture is a sound foundation, but Phase 1 remains in progress. Identity hardening was merged in PR #312 and the citywide identity adapter was merged in PR #313. Terrain coordinate and raster-registration hardening was merged in PR #314. The remaining items below are explicit gates, not permission to start the Unity importer.

## 1. Findings corrected in PR #312

### 1.1 Schema migration validation bypass — high severity

The identity builder changed a previous registry's declared schema to 1.3.0 before validating it. The local map-package validator did the same for schema 1.1.0/1.2.0. That could allow a schema 1.2.0 registry containing a 1.3.0-only `place` entity to pass validation.

**Correction:** validate against the schema the document declares, then migrate valid 1.1.0/1.2.0 registries forward. The package validator no longer rewrites the schema before validation. Regression coverage rejects an invalid 1.2.0 registry during migration.

### 1.2 Feature-binding type consistency — high severity

Python and TypeScript did not enforce the same feature-binding type rule. A typed binding such as `place:...` could point at a building identity in Python. Legacy provider-prefixed normalized IDs such as `osm:way/123` must remain valid, so validation only interprets a prefix as an entity type when it is one of the known entity types.

**Correction:** both runtimes validate recognized typed prefixes against the target identity type while preserving legacy IDs.

### 1.3 Runtime identity registry integrity — medium severity

The TypeScript index previously accepted entity types that were not legal for the registry's declared schema, did not check cross-entry source-alias ownership or canonical-source inclusion, and retained mutable nested entry data.

**Correction:** schema-specific entity-type validation, source alias and canonical-source checks, required source-license metadata, and immutable copied identity records were added to the runtime index.

## 2. Architecture review

The architecture's major decisions are appropriate for the intended expandable single-player survival game:

- Domain/application logic is separated from Unity presentation and infrastructure.
- Capability ownership and module boundaries avoid a central gameplay manager.
- World geography, gameplay overlays, and rebuildable presentation are separate.
- Persistent identities do not depend on tile residency, mesh indices, or GameObject instances.
- Streaming and persistent simulation have separate lifecycles and budgets.
- Module-owned save snapshots and explicit migrations provide a scalable persistence seam.
- DOTS/ECS and multiplayer are deferred until justified by measured need or a product decision.

The following refinements were added to the architecture document during this pass:

- A dedicated Interaction capability now owns target acquisition and interaction request orchestration; target modules retain authority over their own state and rules.
- The architecture diagram is explicitly described as a responsibility map, not a dependency arrow.
- Package/content trust boundaries now prohibit executable content and require safe paths, integrity checks, bounded decompression/allocation, and authenticated release provenance for distribution.
- Numerical performance budgets are required before production importer/performance claims, and must be tied to an agreed minimum PC rather than invented in advance.
- Save/world-package compatibility now requires explicit declarations and tested identity/content migrations.
- URP is marked provisional until the Phase 0 render-pipeline decision is recorded.

## 3. Runtime/package boundary that must remain explicit

The standalone TypeScript identity index understands registry schema 1.3.0 and the `place` entity type. The current browser `loadLocalMapAssets()` preview loader still validates its existing preview package shape and schema 1.1.0/1.2.0; it does not load a citywide place sidecar or a full citywide registry. These are different responsibilities. Do not claim that the current preview package loader consumes the future citywide 1.3.0 release until its manifest, place payload, binding coverage, and tests are deliberately extended.

The geometry benchmark remains a packaging experiment, not a production importer or proof of runtime performance. Its own report correctly disclaims GPU, memory, frame-time, and production geometry measurements.

## 4. Phase 1 exit gates still open

1. **Citywide persistent identity registry:** the reproducible adapter is implemented and merged in PR #313, and PR #315 now integrates it into the canonical release envelope. It verifies the source release assets, deduplicates tile fragments, preserves all 8,605 downtown feature bindings, and emits the citywide registry and reconciliation report. Do not automatically merge the 13,818 OSM-linked Microsoft building semantic records until match method, confidence, and uniqueness evidence are available.
2. **Identity reconciliation evidence:** verified: 3,695 of 3,930 previous OSM road aliases match and preserve 2,637 existing road identities. The remaining 235 aliases and 349 previous road identities are retained and reported, not silently retired. Green-space/water fragments are deduplicated separately from physical identity. The previous OSM POI discrepancy was caused by name/category-based suppression of distinct source features. PR #317 now deduplicates only exact source identities and rejects a source identity assigned to multiple buildings. This is a semantic source-data refinement and is not a survival architecture blocker.
3. **Coordinate proof:** source semantics are now established and tested: pixel-centre registration at sample [row 0, column 0], row 0 northmost with rows progressing south, columns west-to-east, C-order row-major little-endian Float32, and signed sample steps. The HAER Gateway Arch site-level locator is adopted as the stable game datum, not survey control. The implementation was merged in [PR #314](https://github.com/aigamedev1984/STL/pull/314). The existing candidate artifact predates the explicit header metadata and must be regenerated as preview schema 0.2.0 / citywide schema 1.1.0 and validated before Unity import.
4. **Release envelope:** implemented and merged in [PR #315](https://github.com/aigamedev1984/STL/pull/315) as `STLWorldPackageManifest` schema 1.0.0, with component dependencies, checksums, RFC 8785 content identity, strict parsing, terrain payload validation, ZIP integrity checks, compatibility, provenance, identity registry, downtown detail override, and address-search exclusion. The 17-test package/security suite and 311-test world-pipeline suite passed. Production candidate finalization still requires the fresh main-branch source snapshot now triggered by the package workflow changes and independent artifact inspection.
5. **Gameplay overlay contract:** define the independent, versioned overlay boundary for entrances, enterability, interiors, resource nodes, NPC homes, construction, ownership, and save-state references. Keep addresses out of the game runtime.
6. **Fixtures and independent validation:** validate dense downtown, residential blocks, parks, riverfront, tile boundaries, negative local coordinates, missing elevation, unusual geometry, and unsupported cases. Reconcile source/import counts and fail on unexplained loss.
7. **Security/resource validation:** executable limits now cover the citywide identity adapter (compressed/decompressed asset sizes, aggregate decompression, tile feature count, JSONL record size, manifest count, total feature count, safe paths and symlinks), citywide terrain (bounded reads and decompression, dimensions, payload integrity), browser preview assets, and the unified package (10,000 runtime assets, 512 MiB per asset, 2 GiB runtime total, 16 MiB package manifest, 512 MiB identity registry, 2 GiB archive size, 3 GiB archive expansion, 10,064 archive entries, 1,000:1 compression-ratio ceiling, safe canonical Windows paths, case-collision rejection, symlink/executable-content rejection, duplicate-key/depth-bounded strict JSON, checksum and component-reference reconciliation). Geometry vertex/face complexity and Unity mesh allocation ceilings remain importer/runtime gates.
8. **Performance baseline:** select minimum hardware and render pipeline in Phase 0, then define measurable CPU/GPU/memory/streaming/simulation budgets before Phase 2/4 acceptance.
9. **Visual appearance contract:** the renderer-independent policy is now documented in [UNITY_BUILDING_APPEARANCE_CONTRACT.md](UNITY_BUILDING_APPEARANCE_CONTRACT.md). It separates footprint/height evidence, semantic context, authored appearance profiles, and Unity presentation; preserves measured/estimated/inferred/unknown distinctions; and defines archetype, roof/facade, deterministic variation, landmark, LOD/collision, and no-cost asset rules. The engine-neutral `STLBuildingAppearanceCatalog` schema 1.0.0 builder/validator and regression fixtures are now implemented; Unity asset resolution/import, LOD/collision implementation, and visual fixture review remain future work. The gameplay overlay's `building_gameplay_profile` is restricted to enterability and does not own visual appearance.
10. **CI evidence:** PR #312 and PR #313 passed their required world-pipeline and browser/build checks. PR #314 passed the world-pipeline suite (294 tests), static-world package regressions, and browser explorer build/runtime checks. PR #315 passed 311 world-pipeline tests, 17 package/security tests, 6 static-world tests, and browser explorer build/runtime tests before merge. PR #317's exact-source POI identity and reconciliation tests passed; PR #318's candidate package/security regression suite passed. PR #319's gameplay overlay contract and PR #320's building appearance/gameplay separation passed the world-pipeline and browser build checks. PR #321 adds the verified source run-ID provenance fix and regression test. Its source workflow PR build exposed that external Microsoft/Geofabrik acquisition is not reliable in PR runners (`Network is unreachable`); the full source build is now limited to main pushes/manual dispatch, while offline contract tests continue in the world-pipeline PR check. A successful post-merge candidate package and independent archive audit remain mandatory.

## 5. Additional second-pass findings and corrections

The deeper code review found several implementation defects and hardening opportunities in PR #315. All were corrected, tested, and merged in commit `d8d1e2231b45981cc4bdeb2a7d137342d58668da`:

1. **Stale source artifact default:** the candidate workflow defaulted to historical source run `52967941266`. That artifact still emitted terrain schema 1.0.0 without the explicit vertical-normalization declaration required by the new terrain contract. The package validator correctly failed closed. The workflow no longer falls back to hard-coded historical run IDs; candidate packaging is now driven by a successful main-branch source workflow completion and resolves a successful main-branch business snapshot, or requires explicit IDs for manual dispatch. The source workflow's push and PR path filters now include the package contract and candidate pipeline, ensuring a merge of this work actually triggers the fresh source rebuild.
2. **Content identity:** the original `build_id` was derived only from source run lineage and pipeline metadata. That could leave the same build ID on different package content. It is now SHA-256 over RFC 8785 JCS serialization of the complete package manifest (excluding only the build_id field), after all component, asset, coordinate, provenance, and audit bindings are final. The pinned `rfc8785==0.1.4` implementation is pure Python, dependency-free and Apache-2.0; the Unity/C# importer can reproduce the same digest using the published JCS standard. Tests cover number normalization and UTF-16 property ordering.
3. **Archive verification:** the original finalizer wrote a ZIP but did not reopen and validate it. It now verifies the exact package file inventory before decompressing members, then streams every member and checks byte counts and SHA-256. It rejects duplicate/case-colliding paths, symlinks, encrypted members, unsupported compression, unsafe compression ratios, excessive member/aggregate sizes, excessive entry counts, and overlong paths. Archive destination symlinks are rejected before any package mutation.
4. **Path and parser safety:** Windows-invalid names (reserved devices, trailing dots/spaces, alternate-stream syntax), non-canonical Unicode paths, and case collisions are rejected. JSON parsing now rejects duplicate keys, non-finite values including exponent overflow, and nesting deeper than 64 levels. Validation rejects symlinks anywhere in the package tree, including directory symlinks.
5. **Regression tests:** added tests for content-addressed build IDs, RFC 8785 number/key canonicalization, valid terrain binary payloads, terrain registration, deterministic archive output, archive tampering/inventory mismatch, ZIP traversal/symlink/duplicate rejection, symlink destinations/directories, Windows path rules, and strict JSON parsing. A previous CI run exposed test/fixture defects (the optional-extension fixture did not recompute its content hash, the archive verifier read an unexpected entry before checking inventory, and the adopted terrain fixture omitted required local/absolute sample origins); all were corrected. Final pre-merge validation passed the 17-test package/security suite, the 311-test world-pipeline suite, the 6-test static-world suite, and the browser explorer build/runtime tests.

These changes align with Unity's modular assembly/dependency guidance and content-lifecycle guidance, while following OWASP archive/path-traversal controls. They do not add Addressables hosting, external runtime services, or paid dependencies.

## 6. Decision

**Do not start the Unity importer or gameplay runtime yet.** The architecture does not need a wholesale redesign. The correct next step is to finish the remaining Phase 1 data, coordinate, package, fixture, and validation gates above. This preserves the modular architecture while avoiding a Unity implementation built on provisional coordinates or incomplete identity/package contracts.


## 7. CI warning and dependency compatibility audit (2026-12-31)

A review of the latest world-pipeline logs separated actual failures from upstream deprecation noise:

1. **RFC 8785 integer domain — project defect, corrected in PR #322.** Appearance variant seeds were 63-bit integers, but the canonical JSON implementation correctly rejects integers outside the interoperable IEEE-754 safe integer domain. Seeds are now constrained to 53 bits and remain deterministic from persistent building identity. The corrected 348-test world suite passed.
2. **Shapely 2.2 transform deprecation — project defect, corrected in this change.** Three citywide geometry compilers used deprecated `shapely.ops.transform`. Shapely 2.2 recommends vectorized `shapely.transform(geometry, function, interleaved=False)` for functions such as `pyproj.Transformer.transform`. All three call sites now use the supported API. This preserves array-wise coordinate transformation and avoids a deprecated compatibility path. Reference: https://shapely.readthedocs.io/en/latest/manual.html#shapely.ops.transform
3. **NumPy 2.5 array-shape deprecation — third-party dependency defect, corrected by dependency update.** The warning originated inside Rasterio's dataset-read implementation, not in the project's terrain code. Rasterio 1.5.1 explicitly fixes issue #3592 by reshaping views rather than mutating array shape attributes; 1.5.2 is now pinned because it also addresses the affine 3.0.1 matrix-multiplication PendingDeprecationWarning seen in the same tests. References: https://github.com/rasterio/rasterio/issues/3592 and https://github.com/rasterio/rasterio/releases
4. **Node DEP0040 from setup-python — upstream dependency defect, updated.** The warning appears during setup-python's own "Installed versions" phase and again during its post-job cleanup, not during the artifact upload itself. The old setup-python pin carried a cache dependency chain that loaded core `punycode`; the workflow now pins setup-python v7.1.0, whose package uses `@actions/cache` 6.3.0 and Node 24. All workflows now pin setup-python v7.1.0, setup-node v7.1.0, and checkout v7.0.1, which run on supported Node 24 runtimes and use current cache dependencies. Artifact uploads are pinned to upload-artifact v7.0.2 and upload-pages-artifact v5. References: https://github.com/actions/setup-python/releases and https://github.com/actions/setup-node/releases
5. **Node DEP0040 from deploy-pages — known upstream defect, deliberately not masked.** The upgraded deploy-pages v5.0.1 bundle still pins the older artifact library and has an open upstream issue. We are not suppressing the warning or pretending it is fixed; the project will adopt a patched official release when one exists. Reference: https://github.com/actions/deploy-pages/issues/413
6. **USGS preflight's repository-wide test imports — project CI configuration defect, corrected.** Its "install dependencies" step installed the LiDAR/imagery stack but then discovered every test in the repository. Newly added tests also import `pyshp`, `pytest`, and the pinned `rfc8785` world-package dependency, so eight modules failed at import time before executing. The workflow now aligns to NumPy 2.5.5, SciPy 1.17.0, and Rasterio 1.5.2, and installs `pyshp==2.3.1`, `pytest==9.2.0`, and the hash-verified `requirements-world-package.txt` before discovery. This is a dependency-coverage defect in the test job, not a LiDAR or data-source failure.
7. **Workflow cancellations — expected concurrency behavior, not test failures.** The world-pipeline workflow intentionally cancels superseded runs on the same branch/PR. Rapid successive commits therefore produce cancelled runs; only the latest run's conclusion is authoritative. This matches GitHub's documented concurrency semantics: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency

A dedicated CI step now runs the affected geometry and terrain test modules with both Python `DeprecationWarning` and `PendingDeprecationWarning` promoted to errors. This guards the specific APIs and dependency paths that emitted the reviewed warnings. The standard full test suite remains in place.

The Rasterio upgrade changes its bundled GDAL/PROJ runtime libraries; CI must therefore pass the existing terrain, CRS, coordinate-operation, and package tests before merge. No map coordinates, source data, or runtime gameplay behavior are changed by these compatibility fixes.
