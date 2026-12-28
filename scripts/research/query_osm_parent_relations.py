#!/usr/bin/env python3
"""Run the focused official OSM API parent-relation audit without Overpass geometry."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def ensure_repository_root_on_path() -> Path:
    repository_root = Path(__file__).resolve().parents[2]
    root_text = str(repository_root)
    if root_text not in sys.path:
        sys.path.insert(0, root_text)
    return repository_root


def main(argv: list[str] | None = None, query_fn: Callable[[], dict] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if query_fn is None:
        ensure_repository_root_on_path()
        from scripts.research.inspect_msdis_footprint_alignment import query_osm_api_parent_relations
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
