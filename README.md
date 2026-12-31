# STL — Saint Louis 3D Explorer

A browser-based, accurately scaled 3D exploration of Saint Louis, Missouri.

## Project status

**Stage 0 — Engineering Foundation: complete.**  
**Stage 1 — Downtown Feasibility Laboratory: in progress.**

The research/framework layer includes an engine-neutral world schema and coordinate-transform contract, deterministic fragment-based tile baking, a spatial index, independently addressable LOD resources, byte-budgeted cache planning, bounded request scheduling, screen-space LOD selection, and reproducible package-size comparisons.

**The browser runtime now includes a pinned downtown terrain, building, and street preview:** a Vite + TypeScript + Three.js WebGL scene with a metre-scale parametric Gateway Arch design reference, keyboard flight movement, drag-to-look camera controls, time-of-day lighting, and a live FPS/position readout. Its strict TypeScript build and unit tests pass in GitHub Actions. It is deployed as a prototype at [https://aigamedev1984.github.io/STL/](https://aigamedev1984.github.io/STL/); controls, buildings, and streets are browser-verified. The 2017 USGS 1 m bare-earth DEM is sampled to a 512×544 preview grid, vertically normalized to a provisional site locator, and used to drape road ribbons and building bases. Its temporary display frame uses a Library of Congress HAER site locator, not a surveyed Arch origin; it is not the canonical production world dataset. The current Python baker and policies are research/framework tooling, not yet the production streaming pipeline. The preview contains 437 Overture parent-building footprints: 138 plausible explicit height tags extruded as unvalidated display values, 297 unknown-height footprints, and 2 quarantined height outliers. Roads are Overture transportation segment centerlines, not surveyed pavement edges; cartographic widths are illustrative and do not establish actual road widths. Connector references are retained but no routable graph is yet built. The exact Gateway Arch ground-level midpoint origin, citywide building-height recovery, independent horizontal/geometric validation, terrain integration, real-source format/layout benchmarks, and real-device runtime measurements remain open Stage 1 gates.

See [STATUS.md](STATUS.md), [ARCHITECTURE.md](ARCHITECTURE.md), [DECISIONS.md](DECISIONS.md), [ROADMAP.md](ROADMAP.md), [PERFORMANCE.md](PERFORMANCE.md), [RESEARCH_AUDIT.md](RESEARCH_AUDIT.md), and the [Static World Release Programme](research/STATIC_WORLD_RELEASE_PROGRAM.md) for the current project baseline and evidence.

## Governance

All implementation work is proposed through stage-specific pull requests. The assistant performs technical review, corrections, merging, and deployment. The promoter is not expected to operate GitHub or write code; their role is browser/real-world verification that cannot be performed reliably by the assistant. See [AGENTS.md](AGENTS.md) for mandatory engineering rules.
