# Engineering Rules for STL

These rules apply to every contributor, automated agent, pull request, and future implementation stage. The promoter is not expected to write code or operate GitHub; the assistant is the sole technical operator and must perform repository, coding, review, merge, and deployment work whenever permissions allow. The promoter's role is limited to real-world/browser verification and testing that cannot be performed reliably by the assistant.

## Product and scope
- Build a browser-based, real-scale 3D explorer of Saint Louis, Missouri.
- Version 1 scope is walking, flying, orbiting landmarks, time-of-day control, and a guided cinematic tour.
- Do not add health, survival, vehicles, missions, combat, or unrelated game systems without explicit approval.
- Design extension points for future features, but do not build speculative systems prematurely.

## Architecture
- Preserve the approved direction: TypeScript, Vite, Three.js, WebGL 2, glTF/GLB assets, and a separate Python geospatial baking toolchain.
- Geographic truth and source data must remain independent of rendering. Rendering is a replaceable presentation layer.
- Game/domain logic must not depend on Three.js or browser rendering objects.
- Use fixed-timestep simulation for time-dependent domain behavior; rendering may interpolate.
- Use deterministic, named seeded random streams. Never use unseeded randomness for reproducible world generation.
- Use stable IDs for geographic features, assets, tiles, and tour stops.
- Keep source acquisition, data processing, validation, baking, and browser runtime separate.
- Keep tile-format and tile-size decisions open until comparative experiments are complete.
- Use metres for world units. The approved origin is the ground-level midpoint between the Gateway Arch legs. The 2017 USGS lidar horizontal CRS is verified as EPSG:6344 (NAD83(2011)/UTM 15N) and vertical CRS EPSG:5703 with GEOID12B from the original LAS headers, VPC snapshot, checkpoint PRJ, and returned ImageServer sample WKID 102384. The ImageServer REST metadata's WKID 26915 discrepancy remains documented; do not use that metadata field to relabel source coordinates. Preserve vertical datum and geoid transformations per source.

## Quality and change control
- No dependency without checking maintenance activity, license, security posture, browser support, performance, and credible alternatives.
- Do not accept an architecture merely because it compiles. Require evidence appropriate to the stage.
- Every stage must have explicit acceptance criteria, automated checks where practical, and a promoter-facing test procedure.
- No merge with known critical regressions. Do not claim a visual result is verified unless it has actually been inspected.
- Do not silently change approved scope, stack, coordinate conventions, or quality targets.
- Keep configuration adjustable and document extension points for likely future systems.
- Maintain a technical-debt and known-limitations register. Prefer solving root causes over layering patches.
- Keep pull requests focused on one stage. The assistant owns pull request review, correction, merging, and deployment. The promoter is not assigned GitHub operations.

## Geographic data and provenance
- Never replace missing authoritative geographic data with invented geometry while presenting it as accurate.
- Label inferred or estimated values, record confidence, and retain source attribution.
- Preserve source name, version/date, retrieval date, processing steps, coordinate reference systems, checksums, and applicable license terms.
- Keep large generated datasets out of ordinary source history. Publish them as versioned data artifacts or an independently hosted dataset when justified.
- Review ODbL and other source-license obligations before combining or redistributing datasets. Maintain public credits and an asset/data register.
- Distinguish observed, source-tagged, derived, and estimated building heights.

## Performance and reliability
- Design for streaming, bounded memory, explicit GPU-resource disposal, level of detail, frustum/distance culling, and shared/instanced geometry where measurements support them.
- Test long sessions, repeated travel, rapid movement, quality changes, missing/corrupt tiles, slow networks, and browser refresh/recovery.
- Do not treat virtualized CI graphics performance as representative of a user's physical GPU.
- Do not claim a performance target is met without recording hardware, browser, resolution, quality preset, scene, and measurement method.

## Security and automation
- Use least-privilege GitHub Actions permissions, pinned third-party actions, locked dependencies, and safe handling of untrusted pull-request code.
- Never expose secrets to untrusted PR workflows.
- Separate data acquisition/baking from ordinary app build and deployment jobs.
- Keep build/test reports and provenance artifacts for release auditing.

## Documentation discipline
- Update STATUS.md at the end of every stage.
- Update ARCHITECTURE.md and DECISIONS.md when architecture or decisions change.
- Update ROADMAP.md, PERFORMANCE.md, ASSETS.md, and CHANGELOG.md when relevant.
- Mark claims as automated-verified, promoter-verified, or unverified. Never blur these states.


## Public-source refresh discipline
- Keep routine CI lightweight: run deterministic unit tests and the small WESM coverage query on normal PRs/pushes.
- Do not repeatedly download large or rate-limited public-source metadata when the exact source snapshot and inspection report are already versioned.
- The expensive LAS-header and accuracy-report inspections are opt-in main-branch checks. Use merge commit title token `[refresh-lidar-headers]` for original LAZ header byte-range validation and `[refresh-lidar-accuracy]` for the accuracy/checkpoint report inspection. Include both tokens when both need refreshing.
- Refresh only when the source release/snapshot changes, parser logic changes in a way that needs live validation, or a documented research question requires it. Preserve resulting reports with provenance.
- Inspect the MSDIS 2023/2024 county-level imagery metadata archive only on explicit main-branch commits titled with `[refresh-msdis-imagery]`. The metadata archive is temporary; retain only a compact source report with checksum, exact St. Louis City acquisition/accuracy metadata, and license/provenance findings. Never download the multi-gigabyte county imagery ZIP. After the metadata gates pass, use NOAA NGS NCAT (NADCON 5.0) to transform the four corners of two 512 m samples from EPSG:6344 to EPSG:26915: one centered on JC0188 at the Gateway Arch headwall and one centered on JC1598 at the Old Courthouse dome (locator only, not a local accuracy control). Query the ImageServer identify endpoint at each sample center and four corners to verify 15 cm primary source-tile coverage, then export RGB JPEGs plus .jgw world files and EPSG:26915 .prj sidecars from the MSDIS dynamic ImageServer as temporary CI artifacts. Do not treat the fourth RGBN source band as alpha or commit any imagery; neither sample center is the approved world origin.


Run a qualitative overlay of current OSM and pinned Overture building outlines on both samples. Reuse the per-feature geometry serialized in the pinned Overture AOI artifact generated during the same workflow; do not perform a redundant second Overture query. Validate artifact release/schema/AOI, and retain the coordinate-operation accuracy and explicit limitations. Use overlays only to identify omissions and gross mismatches; do not claim local positional accuracy from them.

## Overture data access discipline
- Pin the exact Overture data release and schema version for every bake or research query; never let a production bake silently follow `latest`.
- Use the official Overture Python client with its STAC spatial index for AOI extraction. Convert `StacIndexWarning` to an error so an index failure cannot trigger a scan of the global dataset.
- Refresh the pinned Arch/downtown Overture AOI artifact only on explicit main-branch commits titled with `[refresh-overture]`, or as a dependency of `[refresh-msdis-imagery]` when running the approved orthophoto overlay. The artifact includes per-feature geometry serialized as GeoJSON or WKB hex for temporary visual QA; keep it in CI artifacts only, never source history. Preserve ODbL attribution and assess share-alike obligations before redistributing any geometry-derived database or overlay.
- Query only the approved AOI, record the collection license/schema/source provenance, and preserve the release identifier with every derived output.
- Read GeoParquet bbox members by name (`xmin`, `ymin`, `xmax`, `ymax`); do not rely on positional struct order across releases.


## LiDAR processing
- Use the official source LAZ files only from the pinned 2017 VPC inventory; verify byte counts and SHA-256 on download.
- Stream source point clouds in bounded chunks. Do not load all point records into memory or commit/upload the raw LAZ files.
- Verify LAS version, point format, point count, parsed CRS, and decoded bounds against the independently inspected VPC/header snapshot before analyzing points.
- Keep all LiDAR dependencies in research-only requirements files; never add them to the browser runtime.
- Retain vertical datum (NAVD88/GEOID12B) on every point-derived elevation. Do not compare absolute Z values with another dataset until vertical transformations are documented.
