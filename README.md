# STL — Saint Louis 3D Explorer

A browser-based, accurately scaled 3D exploration of Saint Louis, Missouri.

## Project status

**Stage 0 — Engineering Foundation: complete.**  
**Stage 1 — Downtown Feasibility Laboratory: in progress.**

The research/framework layer now includes an engine-neutral world schema and coordinate-transform contract, deterministic fragment-based tile baking, a spatial index, independently addressable LOD resources, byte-budgeted cache planning, bounded request scheduling, screen-space LOD selection, and reproducible package-size comparisons.

**No browser game runtime or production Saint Louis geometry has been built yet.** The current Python baker and policies are research/framework tooling, not a deployed explorer. The exact Gateway Arch ground-level midpoint origin, citywide building-height recovery, independent horizontal/geometric validation, real-source format/layout benchmarks, and real-device runtime measurements remain open Stage 1 gates.

See [STATUS.md](STATUS.md), [ARCHITECTURE.md](ARCHITECTURE.md), [DECISIONS.md](DECISIONS.md), [ROADMAP.md](ROADMAP.md), [PERFORMANCE.md](PERFORMANCE.md), and [RESEARCH_AUDIT.md](RESEARCH_AUDIT.md) for the current project baseline and evidence.

## Governance

All implementation work is proposed through stage-specific pull requests. The assistant performs technical review, corrections, merging, and deployment. The promoter is not expected to operate GitHub or write code; their role is browser/real-world verification that cannot be performed reliably by the assistant. See [AGENTS.md](AGENTS.md) for mandatory engineering rules.
