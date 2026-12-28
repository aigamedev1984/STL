# Gateway Arch world-origin research

**Status:** unresolved; this note records evidence and the next acquisition path, not approved coordinates.

## Required anchor

The project origin is the ground-level midpoint between the north and south Gateway Arch legs. The world dataset contract requires an evidence-backed local origin in EPSG:6344, with a documented vertical reference. No coordinate or elevation is assigned here.

## What public references establish

- The National Park Service fact sheet documents a 630 ft outer width measured from the outside of the north leg to the outside of the south leg, a 630 ft maximum height, and 54 ft / 17 ft triangular section dimensions at the base/apex. These are design dimensions, not a surveyed coordinate for the midpoint. Source: https://home.nps.gov/jeff/planyourvisit/gateway-arch-fact-sheet.htm
- The NPS architecture page states that the Arch foundations extend 60 ft and that the legs are aligned on a north-south axis. This establishes structural context, not georeferencing. Source: https://home.nps.gov/jeff/planyourvisit/architecture.htm
- The NPS Gateway Arch Drawings finding aid says its archive includes construction drawings, as-built records, master plans, general surveys, grading, and topography. The complete finding aid is available by contacting the park archives. The page says unpublished materials require written NPS permission before publication or exhibition. Source: https://home.nps.gov/jeff/learn/historyculture/arch-drawings.htm
- The Library of Congress HAER MO-40 item gives a site-level latitude/longitude locator (38.624523, -90.184914), but this is not identified as the midpoint between the leg bases and must not be adopted as the origin. Source: https://www.loc.gov/item/mo1124/

## Nearby NGS control is not the origin

The current NGS research summaries identify JC0188 (A 311) on the east end of the concrete headwall of the pedestrian subway between the Arch legs. It has a first-order Class I NAVD 88 height of 136.310 m, but its horizontal position is estimated at ±3 m, its monument stability is class C, and the disk is approximately 0.5 m above ground. The nearby LiDAR returns do not unambiguously identify the disk itself. It may support a vertical consistency check after the monument and ground offset are resolved; it cannot provide the project's horizontal origin.

JC1598 is the ball atop the Old Courthouse dome, not a ground control point. Its third-order adjusted horizontal position has no numeric local/network accuracy or published orthometric height in the inspected datasheet. It is not a substitute for the Arch midpoint.

Internal evidence: research/results/ngs-control-datasheet-summary.json, ngs-control-ncat-summary.json, and ngs-control-lidar-inspection-summary.json.

## Acquisition and derivation plan

1. Ask NPS Archives to identify the relevant as-built Arch foundation/site survey, construction survey-control traverse, monument/benchmark schedule, and ground/topographic survey records. Request records that locate both leg bases in a common survey frame, not only the Arch's design dimensions.
2. Obtain any required written permission before publishing or redistributing unpublished archival drawings. Preserve record identifiers, box/folder/drawing numbers, dates, scale, units, datum, and rights.
3. Identify the physical ground reference point for each leg consistently (for example, surveyed centerline or explicitly defined base reference), and document how the chosen point relates to the outside-face 630 ft dimension and 54 ft triangular section.
4. Transform both points into EPSG:6344 with a documented authoritative operation. Do not use a ballpark transformation or silently relabel NAD83 realizations.
5. Compute the midpoint from the two projected ground reference points. Derive the local ground elevation at that horizontal coordinate using a suitable bare-earth source in EPSG:5703/GEOID12B, with support radius, interpolation method, and uncertainty recorded.
6. Cross-check the result against the 2017 LAZ and licensed 2024 imagery. Use JC0188 only as a vertical consistency candidate after accounting for its 0.5 m disk-above-ground offset and ±3 m horizontal uncertainty.
7. Record the selected coordinates, vertical reference, transformation operation, source versions, evidence references, uncertainty, and review status in the world dataset origin record. Keep the origin unresolved until these conditions are met.

## Explicit non-solutions

- Do not use a public map pin or generic Gateway Arch latitude/longitude as the project origin.
- Do not use the Overture geometry bounding-box midpoint; it was a search center only.
- Do not infer the origin from the 630 ft design width alone.
- Do not treat NCAT transformation error as the source monument's position accuracy.
- Do not assign the benchmark elevation directly to the ground surface without accounting for the disk's height above ground.
