# Floor-count height calibration audit

## Purpose

The pinned Arch/downtown Overture snapshot has more parent floor-count attributes than explicit height attributes. This research-only audit evaluates whether local OSM-only records with both fields support a cautious floor-to-height fallback for records that have floors but no height.

## Method

- Replace a parent feature with its building parts whenever any part references that parent; never combine parent and part heights.
- Exclude the Gateway Arch and all of its parts from generic calibration.
- Use only records whose source dataset set is exactly OpenStreetMap. Exclude mixed OSM/Microsoft records because Overture's feature-level source list does not identify which dataset supplied each individual field.
- Pair valid height values (2–150 m) with credible floor counts (1–50); filter height/floor ratios outside 2–8 m per floor.
- Fit a robust median metres-per-floor ratio overall and by subtype when the subtype has at least 10 paired samples. Require at least 30 overall pairs before generating any candidates.
- Report p10/p50/p90 ratio ranges and leave-one-out internal consistency metrics.
- For floor-only records, emit candidate heights and empirical ratio ranges, always marked low-confidence, unreviewed, and not production-eligible.

## Interpretation limits

- Overture height semantics may differ by source and may refer to different vertical reference points; this audit does not resolve them.
- OSM/Overture fields share source lineage and are not independent validation.
- Floor counts can omit mezzanines, basements, rooftop plant, podiums, and irregular floor heights.
- The p10–p90 range is an empirical local ratio range, not a statistically complete prediction interval.
- The sample is a small downtown AOI and cannot be generalized to all Saint Louis districts without new calibration.
- No candidate is written into the production world dataset or accepted as geographic truth.

## Run

    python3 scripts/research/analyze_floor_height_calibration.py --input artifacts/overture-buildings-aoi.json --output artifacts/floor-height-calibration.json
    python3 -m unittest tests.research.test_floor_height_calibration -v

The refresh workflow runs this audit only when the pinned Overture snapshot is explicitly refreshed.

## Actual pinned AOI result (2026-12-28)

The first run against Overture release 2026-12-16.0 found 49 valid OSM-only paired height/floor records after parent/part replacement, Arch exclusion, source-lineage filtering, and plausibility filters. The median ratio was 3.942 m/floor (p10 3.344, p90 4.800), but leave-one-out prediction performance was poor:

- Overall MAE: 7.021 m.
- Overall p90 absolute error: 14.615 m.
- Within 5 m: 48.98%.
- Within 3 m: 36.73%.

Subtype leave-one-out results were also poor: commercial (n=12) MAE 8.33 m / p90 16.05 m / 33.33% within 5 m; residential (n=10) MAE 8.61 m / p90 23.20 m / 60.00% within 5 m; unspecified (n=22) MAE 5.96 m / p90 12.00 m / 50.00% within 5 m.

Therefore the floor-count fallback fails the screening gate and must generate zero height candidates for this AOI. The 193 floor-only features with otherwise usable floor counts remain unresolved; do not fill them with a generic 3.94 m/floor estimate. Prioritize LiDAR roof classification/ground validation and independently sourced authoritative heights instead.

The screening gate is deliberately conservative: leave-one-out MAE at most 3 m, p90 absolute error at most 6 m, and at least 80% of predictions within 5 m. Passing this screen would still not make estimates production-eligible; independent evidence and per-feature review remain mandatory.

Provenance for the first run: workflow run 52355147573, artifact 18073478931, input AOI JSON SHA-256 5e21fa60a426cbaf0f44e752ad93c11898bedeea899af4eb46a136c36615fa48. The initial pre-gate report SHA-256 was 5a26de284eb886ce6a00ce7f0308097574e1df3e9fe994b27ec7f0cb5bcbb4d8.


## Quality-gated result and committed summary

The floor-count audit is now quality-gated. A candidate model must meet all three screening limits: leave-one-out MAE ≤3 m, p90 absolute error ≤6 m, and at least 80% of predictions within 5 m. If a subtype model fails, a passing overall model may be used; if neither passes, no candidates are emitted. Passing this screen still would not confer production eligibility.

The actual pinned sample fails every usable model:
- Overall: MAE 7.021 m, p90 14.615 m, 48.98% within 5 m.
- Commercial: MAE 8.333 m, p90 16.045 m, 33.33% within 5 m.
- Residential: MAE 8.611 m, p90 23.200 m, 60.00% within 5 m.
- Unspecified: MAE 5.959 m, p90 12.000 m, 50.00% within 5 m.

Result: 193 floor-only records are rejected by the quality gate and zero candidate heights are emitted. The floor-count fallback is not used for the current downtown AOI. The machine-readable summary and source provenance are committed at research/results/floor-height-calibration-summary.json. The follow-up pinned Overture refresh (workflow run 52357216040) regenerated the report using the hard gate, matched the stable feature-data SHA-256, confirmed all seven subtype groups fail, and emitted zero candidates. Artifact 18076506338 records the verified run.
