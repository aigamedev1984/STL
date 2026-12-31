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
- For conflated sources, feature-level source records and confidence where provided.

## Processing rules
- Preserve an immutable reference to original source archives where licensing and storage permit.
- Never overwrite source data with cleaned or transformed output.
- Make each transformation explicit, repeatable, and versioned.
- Record data joins, conflict resolution, deduplication, and derived estimates.
- Validate geometry, coordinate ranges, topology where relevant, and expected coverage.
- Reject or quarantine malformed data rather than silently dropping it.
- Maintain a clear separation between observed/source-derived features and procedural/estimated content.
- Never infer coordinate systems, units, height datums, or accuracy from numeric values alone; verify source metadata and headers.

## Source-specific licensing gates
- USGS 3DEP products are available free of charge and without use restrictions under the USGS program policy; the USGS Science Data Catalog also identifies the 3DEP point-cloud collection as public domain. Still inspect the actual project's FGDC access/use constraints, distribution-liability text, and companion metadata. The 2017 St. Louis project XML records access/use as “Unknown”; retain that fact alongside the program-level policy rather than silently replacing it. Exclude auxiliary non-3DEP files carrying separate restrictions (for example, the St. Louis County grid with an explicit no-sharing condition). Retain source citation, project identifiers, checksums, and provenance.
- MSDIS Missouri Statewide Aerial Imagery is listed as CC BY 4.0 by the AWS Registry of Open Data. Attribute Missouri Spatial Data Information Service (MSDIS) when imagery or imagery-derived QA outputs are redistributed. The 2024 orthophoto is approved here only as an independent visual QA reference; it is not a source of 3D heights or a local survey control. Keep downloaded imagery and world/projection sidecars in temporary CI artifacts unless a separately reviewed runtime-asset decision is made.
- OpenStreetMap and the Overture Buildings theme are ODbL. Preserve attribution and review share-alike obligations for redistributed source-derived databases and derivatives.
- City Assessor Mapping Division terms state that information may not be sold or redistributed without written permission. Do not publish its source data or derived geometry/attributes unless written permission or a clearly applicable redistribution license is obtained.
- The City's general public-dataset terms disclaim completeness and accuracy. Do not interpret portal availability as a blanket license for every linked service or dataset.
- If a source's license, terms, or permitted use are unclear, quarantine it from public build outputs until resolved. Internal QA use also requires checking the applicable terms.

## Publishing rules
- Check license obligations before any source or derived output is published.
- Publish only the minimum derived data needed by the browser runtime.
- Keep large raw/intermediate files out of the application repository's normal Git history.
- Use immutable, versioned output identifiers and checksums so a release can be reproduced.
- Provide public credits and a list of known data limitations.

## Release record
Every public release should record source dataset versions, pipeline version, application commit, dependency lockfile, generated artifact checksums, automated test results, and known limitations.


### Overture Buildings
The AOI inventory uses Overture release `2026-12-16.0` / schema `v2.1.0`; its Buildings and BuildingPart collections declare `ODbL-1.0`. Preserve every feature's `sources` array and release identifier. Overture's conflated Buildings layer contains mixed OpenStreetMap and Microsoft ML Buildings provenance; do not describe all features as OSM observations or assume a uniform accuracy level. The current AOI query found only 32.0% explicit height coverage for parent buildings; height gaps must be filled from separately validated lidar derivation or labeled estimates. Do not treat absent or anomalous values as authoritative.


## Current browser preview publication
The GitHub Pages build acquires only the pinned Overture Buildings AOI (release 2026-12-16.0), exports source-preserving GeoJSON, and derives a compact EPSG:6344 local-metre preview layer. It is published with Overture Maps Foundation and OpenStreetMap contributor attribution under ODbL 1.0. The temporary display frame is anchored to the Library of Congress HAER MO-40 site-level locator, explicitly not the surveyed Gateway Arch leg-midpoint origin. The output contains 437 parent-building footprints; 138 plausible explicit 1–150 m source tags are extruded as unvalidated display values, 297 missing heights remain footprint-only, and 2 anomalous tags are quarantined. This is a preview product, not the canonical world dataset or an accuracy-validated city model. Raw downloads and intermediate files remain temporary CI data; the Pages output publishes only the compact derived preview layer.


## Current downtown road preview publication
The GitHub Pages build queries the pinned Overture Maps Foundation Transportation segment collection for the downtown bounding box and retains only subtype=road. The build checks collection license metadata for ODbL 1.0, exports source-preserving GeoJSON, transforms centerline geometry into EPSG:6344 local metres, and publishes a compact preview with Overture/OpenStreetMap attribution. Segment IDs, names, classes, subclasses, width rules, road flags, source records, and connector references are retained. The browser uses class-based ribbon widths for cartographic readability; these widths are not measurements of actual pavement. Geometry remains source centerlines, not curb edges. The preview does not claim a routable graph; connector references are only preserved. The temporary frame is the HAER site-level locator and is not the surveyed Gateway Arch origin.


## Current downtown terrain preview publication
The browser preview derives a small raster grid from the USGS 3DEP 2017 MO_Saint_Louis_Lidar_2017_B17 bare-earth DEM ImageServer hosted by MSDIS. The source specification identifies a 1 m, 32-bit bare-earth DEM in NAD83(2011)/UTM15N (EPSG:6344) and NAVD88 GEOID12B metres (EPSG:5703). The preview requests a bounded 512×544 Float32 TIFF in EPSG:6344, bilinearly resamples the source service, subtracts a bilinear elevation sample at the provisional HAER site locator, and publishes the relative grid as deterministic gzip-compressed little-endian Float32 values with SHA-256 checksums. The browser verifies the checksum before constructing terrain geometry. This is a visual terrain preview from the 2017 epoch, not a production terrain tile or a resolved geodetic/vertical origin. Project-wide DEM accuracy statistics are recorded as context only and are not local per-pixel guarantees. Attribution: U.S. Geological Survey 3D Elevation Program; hosted by Missouri Spatial Data Information Service (MSDIS).


## Privacy-preserving static address search (2026-12-31)

The game may ship a local address-search index derived from the existing OpenStreetMap export, subject to the following strict limits:

- The source export's existing SHA-256 `address_base_key_sha256` and `address_unit_key_sha256` values are the only address matching keys retained.
- The static index may contain those hashes, the OSM source feature ID, geometry role, boundary relation, and WGS84 coordinates.
- Raw `addr:*` values, house numbers, street names, names, phone numbers, email addresses, owner fields, usernames, user IDs, and changeset IDs must not be added to the index.
- The browser normalizes and hashes the submitted address locally with Web Crypto. The query text is never sent to a geocoder or other provider; only same-origin static package assets are fetched.
- The source and derived index retain ODbL-1.0 provenance and OpenStreetMap attribution.
- A missing index result means only that the address key was not present in this pinned OSM snapshot. It must not be represented as proof that an address/building does not exist.
- Duplicate base keys must be spatially disambiguated or reported as ambiguous. The resolver must never guess between distant locations.

This policy preserves the existing raw-address exclusion while allowing provider-independent address navigation.
