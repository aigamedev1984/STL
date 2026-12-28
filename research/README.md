# Stage 1 research tools

## USGS lidar work-unit preflight

The script at scripts/research/query_usgs_lidar.py queries the official USGS 3DEP Lidar Point Cloud index (MapServer layer 8) for the provisional Gateway Arch/downtown AOI.

It returns the intersecting work-unit footprints and available metadata fields, including:
- project and work-unit identifiers,
- collection dates and quality level,
- horizontal CRS,
- vertical CRS and geoid,
- point-cloud, source DEM, and metadata links.

The script uses only the Python standard library. Run it from the repository root:

    python3 -m unittest discover -s tests -p "test_*.py" -v
    python3 scripts/research/query_usgs_lidar.py

The machine-readable report is written to artifacts/usgs-lidar-preflight.json. The query has been run successfully: the 2017 St. Louis work unit intersecting the provisional AOI reports EPSG:6344 horizontal, EPSG:5703 vertical, GEOID12B, QL2, and 1 m DEM GSD. The live report is retained as a 30-day GitHub Actions artifact.

## Linked resource inventory

The script at scripts/research/inspect_usgs_lidar_resources.py reads the preflight report, lists objects in the USGS metadata prefix, inspects XML geographic bounding boxes, and checks the linked point-cloud directory listing. Run it after the preflight query:

    python3 scripts/research/inspect_usgs_lidar_resources.py

It writes artifacts/usgs-lidar-resource-inventory.json. Both JSON reports are uploaded together as a 30-day GitHub Actions artifact.

## Important interpretation limits

- The AOI in research/aois/arch-downtown-preflight.geojson is provisional and exists only to query source coverage. It is not the final bake boundary.
- An index-footprint intersection proves only that a catalog work unit intersects the AOI. It does not prove complete coverage, valid point returns, vertical accuracy, or that the tile is suitable for building-height extraction.
- A metadata XML bbox is not automatically a LAZ tile footprint; match it to a listed file and inspect the original LAS/LAZ header.
- Before baking, inspect the linked XML metadata and original LAS/DEM headers, verify CRS/geoid, and inspect the project's checkpoint/accuracy report.
- The script does not download raw point clouds, transform coordinates, or generate game assets.
