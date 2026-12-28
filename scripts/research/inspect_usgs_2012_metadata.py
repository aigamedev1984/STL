#!/usr/bin/env python3
"""Fetch original per-tile USGS metadata XML for selected 2012 St. Louis tiles."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = (
    "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/LPC/"
    "Projects/legacy/MO_STLOUIS_2012/metadata"
)
USER_AGENT = "STL-3D-Explorer-Research/1.0"
MAX_METADATA_BYTES = 2 * 1024 * 1024
KEYWORDS = (
    "vertical", "vert", "datum", "coordinate", "reference", "classification",
    "point", "horizontal", "horiz", "constraint", "const", "description",
    "abstract", "purpose", "citation", "title", "extent", "unit", "projection",
    "grid", "utm", "fee", "proc", "lineage", "transize", "complete",
)


def tile_metadata_url(tile_number: int) -> str:
    if isinstance(tile_number, bool) or not isinstance(tile_number, int) or not 1 <= tile_number <= 99:
        raise ValueError("2012 tile number must be an integer between 1 and 99")
    return f"{BASE_URL}/USGS_LPC_MO_STLOUIS_2012_{tile_number:06d}.xml"


def summarize_metadata(xml_bytes: bytes) -> dict:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as error:
        raise ValueError(f"USGS metadata XML is not well-formed: {error}") from error
    records = []
    seen = set()
    for element in root.iter():
        local_name = element.tag.rsplit("}", 1)[-1]
        if not any(word in local_name.lower() for word in KEYWORDS):
            continue
        value = " ".join(part.strip() for part in element.itertext() if part.strip())
        if not value:
            continue
        record = (local_name, value[:1200])
        if record not in seen:
            seen.add(record)
            records.append({"element": local_name, "text": value[:1200]})
    return {
        "rootElement": root.tag.rsplit("}", 1)[-1],
        "matchingMetadataElements": records,
    }


def inventory_status(successes: list, failures: list) -> str:
    if successes and not failures:
        return "complete"
    if successes:
        return "partial"
    if failures and all(item.get("error", "").startswith("HTTP Error 429:") for item in failures):
        return "rate_limited"
    return "failed"


def fetch_metadata(tile_number: int, timeout_seconds: int = 30) -> dict:
    url = tile_metadata_url(tile_number)
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
    with urlopen(request, timeout=timeout_seconds) as response:
        content = response.read(MAX_METADATA_BYTES + 1)
        status = response.status
    if len(content) > MAX_METADATA_BYTES:
        raise ValueError("metadata XML exceeds the 2 MiB safety limit")
    summary = summarize_metadata(content)
    return {
        "tileNumber": tile_number,
        "url": url,
        "httpStatus": status,
        "byteCount": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "metadata": summary,
        "xmlBytes": content,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tile-numbers", type=int, nargs="+", default=[54, 55])
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/usgs-2012-metadata"))
    args = parser.parse_args()
    if not args.tile_numbers or len(set(args.tile_numbers)) != len(args.tile_numbers):
        parser.error("--tile-numbers must be a non-empty list without duplicates")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    successes, failures = [], []
    for number in args.tile_numbers:
        try:
            result = fetch_metadata(number)
            xml_path = args.output_dir / f"USGS_LPC_MO_STLOUIS_2012_{number:06d}.xml"
            xml_path.write_bytes(result.pop("xmlBytes"))
            result["artifactPath"] = str(xml_path)
            successes.append(result)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            failures.append({"tileNumber": number, "error": str(error)})
    report = {
        "schemaVersion": "1.0.0",
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
        "source": "USGS MO_STLOUIS_2012 per-tile metadata XML",
        "requestedTileNumbers": args.tile_numbers,
        "successfulTileCount": len(successes),
        "failedTileCount": len(failures),
        "inventoryStatus": inventory_status(successes, failures),
        "tiles": successes,
        "failures": failures,
        "interpretation": {
            "pointRecordsDownloaded": False,
            "buildingHeightsDerived": False,
            "verticalDatumAccepted": False,
            "note": "Original source metadata is preserved for review. Text extraction is keyword-based and does not itself establish CRS or licensing conclusions."
        },
    }
    (args.output_dir / "metadata-summary.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "successfulTileCount": report["successfulTileCount"],
        "failedTileCount": report["failedTileCount"],
        "failures": failures,
    }, sort_keys=True))
    return 0 if report["inventoryStatus"] in {"complete", "partial", "rate_limited"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
