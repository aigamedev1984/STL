# Engineering Rules for STL

These rules apply to every contributor, automated agent, pull request, and future implementation stage. The project owner does not need to write or review code; changes must be explained in plain language and supplied as testable pull requests.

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
- Use metres for world units. The approved origin is the ground-level midpoint between the Gateway Arch legs. Proposed horizontal reference is EPSG:26915; vertical datum and transformations must be validated before baking.

## Quality and change control
- No dependency without checking maintenance activity, license, security posture, browser support, performance, and credible alternatives.
- Do not accept an architecture merely because it compiles. Require evidence appropriate to the stage.
- Every stage must have explicit acceptance criteria, automated checks where practical, and a promoter-facing test procedure.
- No merge with known critical regressions. Do not claim a visual result is verified unless it has actually been inspected.
- Do not silently change approved scope, stack, coordinate conventions, or quality targets.
- Keep configuration adjustable and document extension points for likely future systems.
- Maintain a technical-debt and known-limitations register. Prefer solving root causes over layering patches.
- Keep pull requests focused on one stage. The project owner merges each stage after review/testing.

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
