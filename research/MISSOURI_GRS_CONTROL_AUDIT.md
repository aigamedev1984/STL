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

## Acceptance criteria before any point is used

1. Verify the individual station detail record/PDF, station identity, monument description, recovery status, condition, survey date, and published coordinate reference frame/epoch.
2. Compare the Missouri GRS order labels with NGS `posOrder`, `posDatum`, `epoch`, `posSource`, `netAccHz`, and the full NGS datasheet. NGS documents that its PID API returns limited attributes; the text datasheet remains the comprehensive record.
3. Cross-check candidate stations against NGS datasheets and confirm that both sources refer to the same physical monument.
4. Confirm the relevant datum realization, coordinate epoch, units, and transformation into the project baseline (EPSG:6344) using an authoritative transformation.
5. Require independent evidence of monument recovery/stability and a defensible uncertainty statement before using a station as a horizontal accuracy checkpoint.
6. Obtain explicit reuse terms from the Missouri Land Survey Program before incorporating station data into committed or distributed project assets.

## Gateway Arch origin research fallback

The National Park Service's [Gateway Arch Drawings, 1938–1987 finding aid](https://home.nps.gov/jeff/learn/historyculture/arch-drawings.htm) describes construction drawings and some as-built, master-plan, general-survey, grading, and topographic records. The [Gateway Arch National Park Archives](https://home.nps.gov/jeff/learn/historyculture/archives.htm) accepts inquiries through its online contact form and makes processed collections available to researchers by appointment. NPS states that unpublished archival material requires written permission before publication or exhibition; copying permission alone does not grant publication permission.

If the GRS/NGS network does not provide an adequately documented local control solution, request the relevant Arch as-built/site survey drawings, primary control schedule, survey datum and epoch, and monument descriptions from the Archives. Do not use a provisional HAER site locator as a surveyed origin.

## Automated audit

The workflow `.github/workflows/missouri-grs-control-audit.yml` runs the pure-Python query/normalization tests, performs the live service query, and retains the JSON/CSV output as a 14-day artifact. No production world files are modified.
