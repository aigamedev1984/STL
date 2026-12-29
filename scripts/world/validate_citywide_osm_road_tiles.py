#!/usr/bin/env python3
"""Validate a compiled citywide OSM road tile package."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.world.compile_citywide_osm_road_tiles import validate_citywide_road_tile_package


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-dir", type=Path, required=True)
    parser.add_argument("--source-dir", type=Path, help="Optional source OSM export to verify source way identities")
    args = parser.parse_args()
    report = validate_citywide_road_tile_package(args.package_dir, args.source_dir)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
