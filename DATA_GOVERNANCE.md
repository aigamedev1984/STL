# Data Governance and Release Provenance

## Purpose
Geographic datasets are part of the product's source material and must be treated as versioned, auditable inputs—not anonymous files copied into a public repository.

## Required dataset manifest fields
Each acquired dataset must have a manifest entry containing:
- Stable dataset key and human-readable title.
- Provider/maintainer and canonical source URL.
- Release/version or source publication date.
- Retrieval timestamp and checksum (SHA-256 or stronger).
- License/terms URL and required attribution.
- Horizontal CRS, vertical CRS/datum if applicable, units, and axis order.
- Geographic bounds and coverage notes.
- Processing pipeline version and parameters.
- Output products derived from the source.
- Known accuracy, completeness, and quality limitations.

## Processing rules
- Preserve an immutable reference to original source archives where licensing and storage permit.
- Never overwrite source data with cleaned or transformed output.
- Make each transformation explicit, repeatable, and versioned.
- Record data joins, conflict resolution, deduplication, and derived estimates.
- Validate geometry, coordinate ranges, topology where relevant, and expected coverage.
- Reject or quarantine malformed data rather than silently dropping it.
- Maintain a clear separation between observed/source-derived features and procedural/estimated content.

## Publishing rules
- Check license obligations before any source or derived output is published.
- Publish only the minimum derived data needed by the browser runtime.
- Keep large raw/intermediate files out of the application repository's normal Git history.
- Use immutable, versioned output identifiers and checksums so a release can be reproduced.
- Provide public credits and a list of known data limitations.

## Release record
Every public release should record source dataset versions, pipeline version, application commit, dependency lockfile, generated artifact checksums, automated test results, and known limitations.
