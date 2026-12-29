# Missouri Geographic Reference System Control-Point Audit

**Status:** research-only source acquisition; no control station has been accepted as an accuracy checkpoint.

## Purpose

Investigate whether Missouri's Geographic Reference System (GRS) provides nearby, independently established survey monuments that can strengthen horizontal validation of the downtown Saint Louis map and help resolve the Gateway Arch local origin.

## Authoritative source

- Service: [Missouri Geographic Reference System Control Points](https://gis.mo.gov/arcgis/rest/services/MDA/controlPts/MapServer)
- Layer: [Control Points (ID 0)](https://gis.mo.gov/arcgis/rest/services/MDA/controlPts/MapServer/0)
- Item metadata: [Layer item information](https://gis.mo.gov/arcgis/rest/services/MDA/controlPts/MapServer/0/iteminfo)
- Program: [Missouri Department of Agriculture — Geographic Reference System](https://agriculture.mo.gov/weights/landsurvey/GrsMap.php)
- Independent cross-reference: [NOAA National Geodetic Survey Data Explorer PID API](https://www.ngs.noaa.gov/web_services/data-explorer.shtml) and its [field metadata](https://geodesy.noaa.gov/api/nde/meta).
- Program contact: Land Survey Program, `landsurv@mda.mo.gov`, (573) 368-2300.

The service describes the GRS as a network of accurately positioned horizontal and vertical control monuments and attributes the layer to Bruce L. Wilson, Missouri Department of Natural Resources–Missouri Land Survey Program. Its layer spatial reference is EPSG:26915. Published fields include station identifiers and names, horizontal and vertical order labels, GPS visibility, monument condition, monument/report dates, elevation text, establishment agency, and a station-details URL.

The item metadata currently exposes a blank `licenseInfo` field. Until the Land Survey Program confirms reuse terms, this dataset is limited to research and internal QA; do not commit a bulk copy to production assets or redistribute station records.

## Search method

The audit workflow queries a 5,000 m radius around the transformed NGS JC0188 Arch-subway-headwall coordinate:

- Search center: `745052.345, 4278828.094` in EPSG:26915.
- This coordinate is only a search locator. It is not the Gateway Arch midpoint, the game origin, or an accepted independent checkpoint.
- The service query uses an EPSG:26915 envelope, requests the output in EPSG:26915, and then applies an exact radial distance filter locally.
- Results are paginated, deduplicated by source object ID, sorted by distance, and exported to JSON and CSV as a short-lived CI artifact.
- All six-character station PIDs are cross-referenced against the NOAA NGS Data Explorer PID API. The audit preserves NGS position datum/epoch/source/order, vertical datum/source/order, stability, condition, last-recovered date, and published network-accuracy fields where available.
- The script fails closed if the Missouri GRS service or query response does not declare EPSG:26915. NGS records are not blindly transformed or numerically compared because their published datum realization and epoch must first be evaluated.
- Raw source attributes are retained. The audit does not translate order labels into numeric accuracy or assume that a nearby station is stable, accessible, or suitable for checkpointing.

## Preliminary live-audit findings (2026-12-28)

The Missouri GRS query returned 29 marks within 5 km. Six carry the source label `HZ_ORDER=1` and two carry `HZ_ORDER=NET`. The nearest mark, JC0188, is about 60 m away but is horizontal-order N/A; it must not be treated as a horizontal checkpoint because of proximity alone.

The NOAA PID cross-reference returned 24 records from 26 distinct PIDs. PID 510028 (the state-only CSL-28 record) is not a valid NGS PID, and AA8575 has no published NGS record. For the three Missouri GRS first-order marks that match NGS (AA8572/CSL-12, AA8573/CSL-13, AA8574/CSL-14), the current NGS records are NAD 83(2011), epoch 2010.00, with horizontal network accuracies of 1.44 cm, 1.48 cm, and 1.12 cm respectively at 95% confidence. Their full NGS datasheets label the FGDC accuracy table in centimetres; the NGS API metadata describes `netAccHz` as 2-sigma horizontal accuracy but does not itself state the unit. The matching values in the full datasheets confirm the centimetre unit.

The MDA sheets for CSL-12, CSL-13, and CSL-14 match the NGS superseded NAD 83(1997) coordinates exactly. NGS explicitly marks superseded positions as not recommended for survey control. Comparing the published NAD 83(1997) and NAD 83(2011) positions in UTM zone 15N gives a consistent shift of approximately +0.056 m east and -0.032 m north (about 6.5 cm horizontally) for all three marks. The CSL-14 state-layer geometry is also about 5.7 cm from its current NGS NAD 83(2011) UTM coordinate. This is a comparison of published coordinate sets, not a formal datum transformation; the layer's generic EPSG:26915 label does not identify its realization. Use current NAD 83(2011), epoch-2010 coordinates—not older MDA coordinates—for a control reference, and obtain MDA confirmation of the source realization. Use the project CRS (EPSG:6344) after a documented transformation.

The initial 5 km NGS radial search returned 61 marks, including five with published third-order horizontal position labels and six with a published `netAccHz` value (0.91–1.48 cm at 95% confidence). The expanded 10 km results are summarized separately below. In the 5 km subset, the six network-accuracy marks include the three local CSL marks, plus DE9187, DE9188, and DF7917. DE9187 is reported POOR and should be excluded. DE9188 has stability B and condition GOOD but was last recovered in 2007. DF7917 has stability C and was last recovered in 2002. The nearest third-order mark is JC1598 (ST LOUIS COURTHOUSE), about 402 m away, on NAD 83(1997), last recovered in 2016 and reported in good condition; it has no numeric network accuracy in the NGS record.

The three local CSL marks have centimetre-level published network accuracy. NGS stability is an estimate of a mark's long-term positional constancy, not a field measurement of current movement; class C means the mark may hold but is commonly subject to surface movement. See the [NGS mark stability guidance](https://www.ngs.noaa.gov/surveys/mark-recovery/mark-descriptions-help.shtml). The API's `lastRecovered` field says 2011, but the NGS photo index contains 2021-08-06 photographs of AA8574/CSL-14, including a survey tripod set directly over the monument and close-up views of the intact disk in its concrete monument. This is later occupation evidence than the API recovery field and materially strengthens CSL-14 as a candidate. AA8572/CSL-12 has 2011 photos; AA8573/CSL-13 has monument and location photos without an explicit date in the file name. CSL-14 is the strongest nearby horizontal checkpoint candidate; CSL-12/13 remain secondary candidates pending current recovery confirmation.

JC0188 is a separate vertical-control candidate: its NGS datasheet gives an orthometric height of 136.310 m on NAVD 88, vertical order 1/class I, condition GOOD, and last recovery 2026-07-29. Its horizontal coordinates are explicitly estimated at +/- 3 m from handheld GPS, so it is not a horizontal checkpoint. Treat it as a possible vertical checkpoint only, subject to reviewing its datasheet and exact monument location.

CSL-28 is a state-only first-order horizontal mark: GPS observations and a Missouri DNR adjustment in 2003, NAD 1983, with a described monument in a concrete drop inlet at Carr Street and First Street. Its sheet does not publish a numeric accuracy estimate and it has no NGS PID record. It remains a candidate pending current recovery and a more complete survey report. CSL-15 is explicitly marked destroyed and is excluded.

The automated audit downloads the relevant Missouri GRS sheets, NGS datasheets, NGS local-accuracy reports, station-photo indexes, and available station photographs to a short-lived artifact. No PDF, photograph, or station dataset is committed to production.

### Expanded regional control network

The 10 km NGS radial query returned 157 marks (61 within 5 km), including 22 with published horizontal network accuracy and 13 with a published horizontal position-order code (2 first-order, 2 second-order, 9 third-order). The API records provide NAD 83(2011), epoch 2010.00 coordinates in UTM zone 15N; these map to the project's EPSG:6344 coordinate reference system. All accuracy figures below are at 95% confidence in centimetres, verified against the full NGS local-accuracy reports.

| PID / designation | Distance from JC0188 locator | EPSG:6344 E / N (m) | Network accuracy | Local median | Stability / condition | Recovery and photo evidence |
|---|---:|---:|---:|---:|---|---|
| AJ8307 / CPS A | 7.16 km | 748579.510 / 4272596.031 | 0.74 cm | 0.68 cm | B / GOOD | Recovered 2019-10-08; 2019 photo. Primary Airport Control Station. |
| AC8843 / CPS CONT PT C | 5.56 km | 747238.551 / 4273723.071 | 0.95 cm | 0.61 cm | B / GOOD | Recovered 2019-10-07; 2019 photos show survey occupation. Secondary Airport Control Station. |
| JC1140 / D 284 | 8.45 km | 744588.142 / 4270405.129 | 1.11 cm | 0.98 cm | B / GOOD | Recovered 2019-04-17; 2019 photos show survey occupation. Position source is marked "NO CHECK", so treat as secondary pending confirmation. |
| AA8574 / CSL-14 | 3.71 km | 743475.428 / 4282185.916 | 1.12 cm | 1.15 cm | C / GOOD | NGS photo dated 2021-08-06 shows a survey tripod over the monument; later occupation evidence than the API's 2011 recovery field. |
| AA8577 / CSL-17 | 6.57 km | 742494.167 / 4284875.824 | 1.07 cm | 0.85 cm | C / GOOD | NGS photos dated 2020-09-27 show the monument and its location. |
| AA8568 / CSL-08 | 6.10 km | 741440.565 / 4273913.100 | 1.93 cm | 1.77 cm | C / GOOD | NGS photos dated 2021-10-29 include a survey tripod over the mark. |

The AJ8307/AC8843 airport-control pair has 0.61 cm local relative accuracy; AJ8307 to JC1140 is 0.97 cm. The AA8574/AA8577 pair has 0.70 cm local relative accuracy. These local accuracy figures describe relative coordinate differences between marks observed in common sessions; they do not prove that a monument has not moved since its last field recovery.

AJ8307 and AC8843 are at St. Louis Downtown-Parks Airport in St. Clair County, Illinois. Their PACS/SACS status, stability B, good condition, 2019 recovery, sub-centimetre network accuracy, and local ties make them the strongest regional horizontal-control pair; physical access may require airport permission. Their GPS-derived NAVD 88 heights are published to preserve centimetre relative accuracy between the airport PACS/SACS marks, not centimetre absolute accuracy relative to the regional vertical-control network, so do not treat those heights as absolute vertical checkpoints.

JC1140 is also in St. Clair County, Illinois. Its horizontal coordinate source is explicitly "NO CHECK", so it is secondary for horizontal control. However, its NGS datasheet reports a NAVD 88 orthometric height of 131.172 m, vertical order first class II, determined by differential leveling and adjusted by NGS in June 1991; it was recovered in 2019 and is reported GOOD with stability B. It is therefore a useful regional vertical-check candidate, subject to confirming the exact monument and height datum. JC0188 remains the closest vertical mark, with first-order class I NAVD 88 height 136.310 m and a 2026 recovery, but its horizontal coordinates are only ±3 m.

AA8574 is the strongest nearby downtown horizontal candidate because it combines 1.12 cm network accuracy with a 2021 occupation photograph. The older recovery fields and stability C classifications remain caveats, not reasons to discard the points automatically.

Other network-accuracy marks with good but older recovery include DE9188 (1.48 cm, stability B, 2007), DF7916 (0.96 cm, stability C, 2012), and several CSL marks last recovered in 2010–2011. Exclude marks explicitly reported MARK NOT FOUND or POOR (including AA8562, AA8569, AA8571, AA8576, AA8578, DE9187, and JC0163). JC0160 is second-order but last recovered in 1968; the first-order JC1594/JC1600 records also have older recoveries and no comparable numeric network accuracy.

### Downtown NAVD 88 vertical-control network

The 10 km NGS search also returned 87 first-order, 37 second-order, and 1 third-order vertical-control classifications. Several nearby marks have recent recovery histories and are set in substantial structures. These are valuable for terrain and elevation validation, but their horizontal positions often come from handheld GPS and must not be treated as horizontal control.

| PID / designation | Distance from JC0188 locator | NAVD 88 height | Vertical order | Stability / condition | Last recovered | Physical description |
|---|---:|---:|---|---|---|---|
| JC0188 / A 311 | 0 m | 136.310 m | First, class I | C / GOOD | 2026-07-29 | On Gateway Arch grounds, in the east end of the concrete headwall of the pedestrian subway connecting the Arch legs; about 75 ft north of the north corner of the south leg. 2015 NGS location photo shows the Arch leg and mark. |
| JC0044 / A 226 | 590 m | 138.167 m | First, class I | B / GOOD | 2026-05-16 | Set vertically in the south face of the west abutment of the Eads Bridge approach over Second Street; set in a massive structure. 2026 NGS recovery photo shows the intact disk. |
| JC0192 / V 205 | 1.11 km | 142.695 m | First, class I | B / GOOD | 2024-09-11 | Set vertically in the north wall of the U.S. Courthouse and Custom House at Market Street and 11th Street; set in a massive structure. 2024 NGS photo confirms the mark. |
| JC0193 / B 311 | 1.32 km | 141.929 m | First, class I | B / GOOD | 2016-07-30 | Copper-clad steel rod without sleeve, at the southwest corner of City Hall. |
| JC0043 / J 3 | 623 m | 125.988 m | First, class II | B / GOOD | 2016-07-29 | Bronze plate in the south face of the first Eads Bridge land pier west of the water's edge. |
| JC1152 / T 283 | 999 m | 129.814 m | First, class II | B / GOOD | 2019-12-17 | Set horizontally in the base of a concrete pier at the east end of the Eads Bridge. |
| JC0110 / T 58 | 1.22 km | 128.537 m | First, class II | B / GOOD | 2016-07-29 | Set in the west face of the east pillar of the north concrete pier of the Municipal Bridge viaduct. |
| JC1140 / D 284 | 8.45 km | 131.172 m | First, class II | B / GOOD | 2019-04-17 | Stainless-steel rod in sleeve; horizontal position source is "NO CHECK", but the vertical height is from differential leveling. |

JC0188 is the most important local vertical reference because its published station description physically ties it to the Gateway Arch pedestrian subway and it was recovered in 2026. JC0044 is an especially strong nearby companion: first-order class I, stability B, set in a massive Eads Bridge structure, and recovered in 2026. JC0192 adds a recent first-order class I mark at the U.S. Courthouse. These three provide a strong local NAVD 88 vertical-check framework.

The vertical benchmark sheets identify the horizontal positions for JC0188, JC0044, JC0192, JC0193, JC0043, JC0110, and JC1152 as handheld-GPS or otherwise approximate positions (for example, JC0188 is explicitly about ±3 m). Use their published NAVD 88 heights and precise physical descriptions for vertical validation only; do not use their approximate horizontal coordinates as horizontal checkpoints. The Arch origin still requires a separate high-accuracy horizontal tie from an authoritative site survey/as-built record.

## Acceptance criteria before any point is used

1. Verify the individual station detail record/PDF, station identity, monument description, recovery status, condition, survey date, and published coordinate reference frame/epoch.
2. Compare the Missouri GRS order labels with NGS `posOrder`, `posDatum`, `epoch`, `posSource`, `netAccHz`, and the full NGS datasheet. NGS documents that its PID API returns limited attributes; the text datasheet remains the comprehensive record.
3. Cross-check candidate stations against NGS datasheets and confirm that both sources refer to the same physical monument.
4. Confirm the relevant datum realization, coordinate epoch, units, and transformation into the project baseline (EPSG:6344) using an authoritative transformation.
5. Require independent evidence of monument recovery/stability and a defensible uncertainty statement before using a station as a horizontal accuracy checkpoint.
6. Obtain explicit reuse terms from the Missouri Land Survey Program before incorporating station data into committed or distributed project assets.

## Gateway Arch origin research fallback

The National Park Service's [Gateway Arch Drawings, 1938–1987 finding aid](https://home.nps.gov/jeff/learn/historyculture/arch-drawings.htm) describes construction drawings and some as-built, master-plan, general-survey, grading, and topographic records. The [Gateway Arch National Park Archives](https://home.nps.gov/jeff/learn/historyculture/archives.htm) accepts inquiries through its online contact form and makes processed collections available to researchers by appointment. NPS states that unpublished archival material requires written permission before publication or exhibition; copying permission alone does not grant publication permission.

The GRS/NGS network provides regional control, but it does not define the Gateway Arch's exact local origin. Request the relevant Arch as-built/site survey drawings, primary control schedule, survey datum and epoch, and monument descriptions from the Archives. Do not use a provisional HAER site locator as a surveyed origin.

## Automated audit

The workflow `.github/workflows/missouri-grs-control-audit.yml` runs the pure-Python query/normalization tests, performs the live service query, downloads candidate Missouri/NGS station sheets, NGS local-accuracy reports, photo indexes, and available station photographs, and retains the complete research artifact for 14 days. No production world files are modified.
