#!/usr/bin/env python3
"""Validate checksums, ownership, semantics, and height provenance in citywide building tiles."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.world.compile_citywide_microsoft_building_tiles import validate_tile_package


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    report = validate_tile_package(args.package)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
