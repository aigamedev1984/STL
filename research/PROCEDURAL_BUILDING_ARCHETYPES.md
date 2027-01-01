# Gameplay-scale procedural building archetypes

**Status:** Initial citywide browser-reference implementation merged and production-verified; this remains a massing prototype, not the final Unity building-appearance system.
**Scope:** Recognizable game-map massing, not architectural survey reconstruction.

## Design

The citywide building streamer passes its existing building-use semantics into the browser-reference massing builder. Unknown-height footprints receive deterministic gameplay-scale heights based on footprint area and broad use archetype. Buildings with accepted imagery-derived height estimates continue to use those estimates. Quarantined outliers remain excluded.

Initial visual archetypes:
- Residential: low-rise massing, area-scaled within a conservative 4.5–12 m range.
- Commercial: street-scale massing, area-scaled within 5.5–18 m.
- Industrial/logistics: broad low-rise massing, area-scaled within 5–14 m.
- Civic/institutional: taller public-building massing, area-scaled within 7–24 m.
- Generic: conservative fallback for footprints without defensible use classification.

These ranges are game-design defaults, not claims about surveyed building heights. Existing footprints and terrain anchoring remain authoritative. Mixed-use is rolled into commercial for display, matching the marker legend. Zoning-only evidence does not establish building occupancy and is not used to invent a specific use archetype.

Geometry is merged into one mesh per archetype per resident 500m tile to retain draw-call efficiency. The current phase changes massing and material distinction only; detailed roof forms, façade modules, entrances, and landmark-specific models are separate later layers.

## Validation

Regression tests verify that unknown-height residential, retail, and education buildings receive distinct massing groups, while existing source-height, terrain-drape, invalid-height quarantine, and footprint tests remain in place.

## Next progression

The next production-facing step is to define a renderer-independent building appearance profile that separates (1) footprint and height evidence, (2) semantic/use classification and confidence, (3) visual archetype selection, and (4) Unity mesh/material/LOD presentation. Add simple roof silhouettes and footprint-aware façade rhythm only after that contract is established, then add a small manually curated landmark set. Keep category-to-archetype mapping data-driven so new categories do not modify source geometry or semantic records. Preserve all measured/estimated/inferred/unknown distinctions; game-scale fallback heights are for visual massing only and must not become collision-clearance or navigation truth.
