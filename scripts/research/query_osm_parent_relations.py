#!/usr/bin/env python3
"""Run the focused official OSM API parent-relation audit without Overpass geometry."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable


def main(argv: list[str] | None = None, query_fn: Callable[[], dict] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if query_fn is None:
        try:
            from scripts.research.inspect_msdis_footprint_alignment import query_osm_api_parent_relations
        except ModuleNotFoundError as exc:
            # Direct script execution sets sys.path[0] to scripts/research,
            # not the repository root; the sibling import is the CLI-safe path.
            if exc.name != "scripts":
                raise
            from inspect_msdis_footprint_alignment import query_osm_api_parent_relations
        query_fn = query_osm_api_parent_relations
    report = query_fn()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "querySucceeded": report.get("querySucceeded"),
        "queryMethod": report.get("queryMethod"),
        "relationCount": report.get("relationCount"),
        "apiErrors": report.get("apiErrors", []),
    }, indent=2))
    return 0 if report.get("querySucceeded") else 1


if __name__ == "__main__":
    raise SystemExit(main())
