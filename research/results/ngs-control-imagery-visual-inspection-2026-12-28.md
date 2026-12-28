# NGS control imagery visual inspection — 2026-12-28

## Scope and provenance

The successful main-branch GitHub Actions run **#236** (run ID `52329951227`, commit `1ba594bd9c1c97a03235e7b578dd1cba24cf778a`) exported three 256 m × 256 m samples from the MSDIS Missouri 2023/2024 statewide six-inch imagery service. The run completed successfully and uploaded artifact `stl-stage1-research-artifacts-1ba594bd9c1c97a03235e7b578dd1cba24cf778a` (artifact ID `18064611657`; SHA-256 `19c4d019abcc22967f4dfb00acaf688438fb34e95cf6118f9111f9f0e44d8fa2`).

Each sample is 1,707 × 1,707 pixels at approximately 0.15 m/pixel, with JPEG, world-file, projection, and JSON report. All three are centered on their respective NGS published coordinates. The image collection's Arch/downtown acquisition date is 2024-02-23; the sample JSON records the source service and transformation details.

| NGS PID | Mark label | Sample | Visual inspection |
|---|---|---|---|
| AA8572 | CSL 12 | `ngs-control-5km-qa/aa8572/` | Aerial view of a developed street/intersection and adjacent commercial/industrial parcels. No unambiguous monument disk or recovery tie can be positively identified at overview scale. |
| AA8573 | CSL 13 | `ngs-control-5km-qa/aa8573/` | Aerial view dominated by a freeway/road corridor, overpass, and adjacent paved/grass areas. No unambiguous monument disk or recovery tie can be positively identified at overview scale. |
| AA8574 | CSL 14 | `ngs-control-5km-qa/aa8574/` | Aerial view of a multi-lane road, parking areas, and landscaped/open ground. No unambiguous monument disk or recovery tie can be positively identified at overview scale. |

## Decision

**None of the three marks is accepted as an independent horizontal imagery checkpoint.** The images demonstrate successful source coverage and georeferenced export, but the inspection does not positively identify a monument or uniquely identifiable recovery tie. A 0.15 m pixel size is ground sampling distance, not positional accuracy, and the NGS network-accuracy estimates describe the published mark coordinates—not the ability to identify those marks in the orthophoto.

Do not calculate image residuals against these three marks, claim downtown-local imagery accuracy, or promote the samples to checkpoint status. Better independent evidence is required, such as a surveyed feature that is clearly identifiable in the imagery or authoritative local checkpoints with suitable recovery descriptions.

## OSM parent-relation result from the same run

The same successful workflow executed the official OSM API parent-relation audit for six focus ways. The request completed with zero API errors and returned no parent relations for any queried way:

- `1349287640`
- `313319770`
- `481119267`
- `108704211`
- `307094662`
- `481119266`

This is a successful negative result for explicit parent-relation membership at query time. It does not disprove geometric containment or other spatial association. The machine-readable report is `osm-parent-relations.json` in artifact #236.

## Workflow reliability note

Workflow #236 completed with conclusion **success**. Its NGS imagery export, official OSM relation query, and artifact upload all succeeded. The earlier failed runs were troubleshooting attempts and should not be mistaken for the final state of this refresh. The successful run produced a retrievable artifact; no additional rerun is needed for these same tasks.
