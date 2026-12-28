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
