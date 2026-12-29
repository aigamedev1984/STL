#!/usr/bin/env python3
"""Discover and temporarily download nearby KartaView imagery for QA.

Coordinates are read from the existing private/temporary address-audit artifact.
The retained summary is sanitized; exact photo coordinates and images exist only
inside the short-lived workflow artifact and are never committed to the repo.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

API_URL = "https://api.kartaview.org/2.0/photo/"
USER_AGENT = "STL-3D-Explorer-Research/1.0"
MAX_RESPONSE_BYTES = 12_000_000
MAX_IMAGE_BYTES = 8_000_000


def load_audit_point(path: Path) -> tuple[float, float]:
    audit = json.loads(path.read_text(encoding="utf-8"))
    for key in ("query", "geocode", "address"):
        value = audit.get(key)
        if isinstance(value, dict):
            lon = value.get("longitude", value.get("lng", value.get("lon")))
            lat = value.get("latitude", value.get("lat"))
            if lon is not None and lat is not None:
                lon, lat = float(lon), float(lat)
                if -180 <= lon <= 180 and -90 <= lat <= 90:
                    return lon, lat
    raise ValueError("Address audit does not contain a valid WGS84 query point.")


def extract_photo_records(payload: dict) -> list[dict]:
    status = payload.get("status") or {}
    api_code = status.get("apiCode")
    if api_code not in (None, 200, 600):
        raise RuntimeError("KartaView API returned status {}: {}".format(api_code, status.get("apiMessage")))
    result = payload.get("result") or {}
    data = result.get("data") if isinstance(result, dict) else result
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def select_spaced_photos(records: list[dict], maximum: int = 12, minimum_spacing_m: float = 8.0) -> list[dict]:
    def distance(item):
        try:
            return float(item.get("distance", 1e12))
        except (TypeError, ValueError):
            return 1e12

    ordered = sorted(records, key=lambda item: (distance(item), str(item.get("id", ""))))
    selected = []
    for item in ordered:
        try:
            lon = float(item.get("lng"))
            lat = float(item.get("lat"))
        except (TypeError, ValueError):
            continue
        # Equirectangular distance is sufficient for de-duplicating nearby camera frames.
        keep = True
        for previous in selected:
            plon, plat = float(previous["lng"]), float(previous["lat"])
            dx = (lon - plon) * 111_320.0 * __import__("math").cos(__import__("math").radians(lat))
            dy = (lat - plat) * 111_320.0
            if (dx * dx + dy * dy) ** 0.5 < minimum_spacing_m:
                keep = False
                break
        if keep:
            selected.append(item)
        if len(selected) >= maximum:
            break
    return selected


def request_json(url: str) -> dict:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    with urlopen(request, timeout=45) as response:
        payload = response.read(MAX_RESPONSE_BYTES + 1)
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("KartaView metadata response exceeded the configured size limit.")
    return json.loads(payload)


def image_urls(record: dict) -> list[str]:
    urls = []
    for key in ("fileurlLTh", "fileurlTh", "fileurlProc", "fileurl"):
        value = record.get(key)
        if isinstance(value, str) and value.startswith("https://") and value not in urls:
            urls.append(value)
    filepath = record.get("filepathLTh") or record.get("filepathTh") or record.get("filepath")
    if isinstance(filepath, str) and filepath:
        for base in ("https://api.kartaview.org/", "https://api.openstreetcam.org/"):
            candidate = urljoin(base, filepath.lstrip("/"))
            if candidate not in urls:
                urls.append(candidate)
    return urls


def download_photo(record: dict, destination: Path) -> dict:
    errors = []
    for url in image_urls(record):
        try:
            request = Request(url, headers={"Accept": "image/*", "User-Agent": USER_AGENT})
            with urlopen(request, timeout=45) as response:
                content_type = response.headers.get("Content-Type", "").lower()
                data = response.read(MAX_IMAGE_BYTES + 1)
            if len(data) > MAX_IMAGE_BYTES:
                raise ValueError("image exceeded size limit")
            if not (content_type.startswith("image/") or data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"):
                raise ValueError("response was not an image")
            destination.write_bytes(data)
            return {"downloaded": True, "bytes": len(data), "url": url}
        except (HTTPError, URLError, TimeoutError, ValueError) as error:
            errors.append("{}: {}".format(url, error))
    return {"downloaded": False, "errors": errors[:3]}


def run(audit_path: Path, output_dir: Path, radius_m: int = 250, maximum: int = 12) -> dict:
    if not 25 <= radius_m <= 1000:
        raise ValueError("radius must be between 25 and 1000 metres")
    longitude, latitude = load_audit_point(audit_path)
    params = urlencode({"lat": latitude, "lng": longitude, "radius": radius_m, "zoomLevel": 18, "itemsPerPage": 100})
    api_error = None
    try:
        payload = request_json(API_URL + "?" + params)
        records = extract_photo_records(payload)
    except Exception as error:
        api_error = "{}: {}".format(type(error).__name__, error)
        records = []
    selected = select_spaced_photos(records, maximum=maximum)

    images_dir = output_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    photo_metadata = []
    dates = []
    downloads = 0
    for index, record in enumerate(selected):
        photo_id = str(record.get("id") or record.get("photoId") or index)
        destination = images_dir / ("kartaview-" + photo_id + ".jpg")
        download = download_photo(record, destination)
        downloads += int(download["downloaded"])
        shot_date = record.get("shotDate") or record.get("shot_date")
        if shot_date:
            dates.append(str(shot_date))
        photo_metadata.append({
            "photo_id": photo_id,
            "sequence_id": record.get("sequenceId") or record.get("sequence_id"),
            "sequence_index": record.get("sequenceIndex"),
            "shot_date": shot_date,
            "distance_m": record.get("distance"),
            "heading_degrees": record.get("heading"),
            "projection": record.get("projection"),
            "field_of_view_degrees": record.get("fieldOfView"),
            "latitude": record.get("lat"),
            "longitude": record.get("lng"),
            "image_file": destination.name if download["downloaded"] else None,
            "download": download,
        })

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "photo-metadata-temporary.json").write_text(
        json.dumps(photo_metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    summary = {
        "provider": "KartaView",
        "license": "CC BY-SA 4.0",
        "required_attribution": "© Grab and KartaView Contributors",
        "search_radius_m": radius_m,
        "api_records_returned": len(records),
        "api_error": api_error,
        "photos_selected": len(selected),
        "images_downloaded": downloads,
        "capture_date_min": min(dates) if dates else None,
        "capture_date_max": max(dates) if dates else None,
        "image_files": [item["image_file"] for item in photo_metadata if item["image_file"]],
        "exact_query_coordinates_retained": False,
        "raw_coordinates_and_photo_metadata_are_temporary_only": True,
        "generated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-json", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--radius-m", type=int, default=250)
    parser.add_argument("--maximum", type=int, default=12)
    args = parser.parse_args()
    print(json.dumps(run(args.audit_json, args.output_dir, args.radius_m, args.maximum), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
