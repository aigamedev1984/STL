#!/usr/bin/env python3
"""Inspect the St. Louis City 2024 UTM imagery ZIP by HTTP byte ranges.

Reads only the ZIP central directory and small metadata sidecars. It never
downloads or extracts the 2.65 GB imagery archive or its raster pixels.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ARCHIVE_URL = (
    "https://msdis-archive.missouri.edu/archive/Missouri_Imagery/"
    "Statewide2024/StLouisCity_UTM.zip"
)
IMAGE_SERVICE_URL = (
    "https://stateimagery.msdis.missouri.edu/arcgis/rest/services/"
    "Missouri_6inch_Statewide_2023_2024_Dynamic/ImageServer"
)
EXPECTED_BYTES = 2_655_092_519
USER_AGENT = "STL-3D-Explorer-Research/1.0 (open geospatial QA)"
MAX_SIDECAR_BYTES = 1_000_000


class RangeNotSupported(RuntimeError):
    pass


class HTTPRangeReader:
    """Minimal seekable reader that requests only the requested byte ranges."""

    def __init__(self, url: str, expected_size: int):
        self.url = url
        self.position = 0
        self.closed = False
        request = urllib.request.Request(
            url,
            method="HEAD",
            headers={"User-Agent": USER_AGENT},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            self.headers = dict(response.headers.items())
        self.size = int(self.headers.get("Content-Length", "0"))
        if self.size != expected_size:
            raise RuntimeError(
                f"archive size mismatch: expected {expected_size}, got {self.size}"
            )
        self.etag = self.headers.get("ETag")
        self.last_modified = self.headers.get("Last-Modified")
        probe = self._fetch(0, 0)
        if len(probe) != 1:
            raise RuntimeError("HTTP range probe returned an unexpected byte count")
        self.position = 0

    def _fetch(self, start: int, end: int) -> bytes:
        headers = {
            "User-Agent": USER_AGENT,
            "Range": f"bytes={start}-{end}",
        }
        if self.etag:
            headers["If-Range"] = self.etag
        request = urllib.request.Request(self.url, headers=headers)
        try:
            response = urllib.request.urlopen(request, timeout=90)
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 405, 416):
                raise RangeNotSupported(f"server rejected byte range: HTTP {exc.code}") from exc
            raise
        with response:
            if response.status != 206:
                raise RangeNotSupported(
                    f"server did not honor byte range; returned HTTP {response.status}"
                )
            content_range = response.headers.get("Content-Range", "")
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range.strip())
            if not match:
                raise RuntimeError(f"invalid Content-Range header: {content_range!r}")
            actual_start, actual_end, actual_total = map(int, match.groups())
            if (actual_start, actual_end, actual_total) != (start, end, self.size):
                raise RuntimeError(
                    f"unexpected Content-Range {content_range!r} for {start}-{end}"
                )
            data = response.read(end - start + 1)
        if len(data) != end - start + 1:
            raise RuntimeError("truncated HTTP range response")
        return data

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            position = offset
        elif whence == io.SEEK_CUR:
            position = self.position + offset
        elif whence == io.SEEK_END:
            position = self.size + offset
        else:
            raise ValueError("invalid seek mode")
        if position < 0:
            raise ValueError("negative seek position")
        self.position = min(position, self.size)
        return self.position

    def tell(self) -> int:
        return self.position

    def read(self, size: int = -1) -> bytes:
        if self.closed:
            raise ValueError("read from closed range reader")
        if self.position >= self.size:
            return b""
        if size is None or size < 0:
            size = self.size - self.position
        size = min(size, self.size - self.position)
        if size == 0:
            return b""
        data = self._fetch(self.position, self.position + size - 1)
        self.position += len(data)
        return data

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def close(self) -> None:
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


def inspect_archive(url: str = ARCHIVE_URL) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "archiveUrl": url,
        "expectedArchiveBytes": EXPECTED_BYTES,
        "downloadPolicy": "HTTP Range only; do not download raster members or the complete ZIP",
    }
    with HTTPRangeReader(url, EXPECTED_BYTES) as remote:
        report["http"] = {
            "contentLength": remote.size,
            "acceptRanges": remote.headers.get("Accept-Ranges"),
            "etag": remote.etag,
            "lastModified": remote.last_modified,
        }
        with zipfile.ZipFile(remote, "r") as archive:
            infos = archive.infolist()
            report["zip"] = {
                "memberCount": len(infos),
                "comment": archive.comment.decode("utf-8", errors="replace"),
                "members": [
                    {
                        "name": item.filename,
                        "uncompressedBytes": item.file_size,
                        "compressedBytes": item.compress_size,
                        "compression": item.compress_type,
                        "crc32": f"{item.CRC:08x}",
                    }
                    for item in infos
                ],
            }
            sidecars = []
            raster_headers = []
            for item in infos:
                suffix = Path(item.filename).suffix.lower()
                if suffix in {".prj", ".xml", ".tfw", ".jgw", ".wld", ".aux.xml"}:
                    if item.file_size > MAX_SIDECAR_BYTES:
                        sidecars.append({
                            "name": item.filename,
                            "bytes": item.file_size,
                            "skipped": "sidecar exceeds 1 MB inspection limit",
                        })
                        continue
                    with archive.open(item, "r") as handle:
                        data = handle.read(MAX_SIDECAR_BYTES + 1)
                    sidecars.append({
                        "name": item.filename,
                        "bytes": len(data),
                        "text": data.decode("utf-8", errors="replace"),
                    })
                elif suffix in {".tif", ".tiff", ".jp2", ".img", ".sid"}:
                    with archive.open(item, "r") as handle:
                        probe = handle.read(min(4 * 1024 * 1024, item.file_size))
                    decoded = probe.decode("latin-1", errors="replace")
                    normalized = decoded.replace("\x00", " ")
                    matches = sorted({
                        match.group(0).strip()
                        for match in re.finditer(
                            r"(?i)(?:EPSG|NAD83|WGS.?84|UTM.?15|Projection|Coordinate.?System|Horizontal.?Datum|SRS|CRS)[^\x00]{0,240}",
                            decoded,
                        )
                    })
                    epsg_codes = sorted({
                        int(code)
                        for code in re.findall(r'EPSG","(\d+)"', normalized)
                    })
                    datum_names = sorted({
                        match.group(0)
                        for match in re.finditer(r"(?i)NAD83[^\s\x00,\]]{0,100}", normalized)
                    })
                    wkt_start = normalized.find("PROJCS[")
                    wkt_end = normalized.find("IMAGE::", wkt_start) if wkt_start >= 0 else -1
                    wkt_snippet = (
                        normalized[wkt_start:wkt_end if wkt_end >= 0 else wkt_start + 4096].strip()
                        if wkt_start >= 0 else None
                    )
                    raster_headers.append({
                        "name": item.filename,
                        "uncompressedBytes": item.file_size,
                        "compressedBytes": item.compress_size,
                        "compression": item.compress_type,
                        "probeBytes": len(probe),
                        "headerHex": probe[:32].hex(),
                        "headerAscii": probe[:16].decode("ascii", errors="replace"),
                        "epsgCodesFoundInHeader": epsg_codes,
                        "datumNameMatches": datum_names[:30],
                        "projectionWktSnippet": wkt_snippet,
                        "metadataTextMatches": matches[:100],
                        "note": "Only the first 4 MiB were range-read; no full raster was downloaded.",
                    })
            report["sidecars"] = sidecars
            report["rasterHeaders"] = raster_headers
            sid = next((item for item in raster_headers if item["name"].lower().endswith(".sid")), None)
            if sid is None:
                raise RuntimeError("expected one MrSID source raster in StLouisCity_UTM.zip")
            epsg_codes = sid.get("epsgCodesFoundInHeader", [])
            datum_names = sid.get("datumNameMatches", [])
            source_crs_verified = (
                6344 in epsg_codes
                and 6318 in epsg_codes
                and any("NAD83_National_Spatial_Reference_System_2011" in name for name in datum_names)
            )
            if not source_crs_verified:
                raise RuntimeError("MrSID header did not confirm NAD83(2011) / UTM zone 15N (EPSG:6344)")
            service_request = urllib.request.Request(
                IMAGE_SERVICE_URL + "?f=pjson",
                headers={"User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(service_request, timeout=60) as response:
                service_metadata = json.loads(response.read().decode("utf-8"))
            service_spatial_reference = service_metadata.get("spatialReference", {})
            service_wkid = service_spatial_reference.get("latestWkid", service_spatial_reference.get("wkid"))
            report["crsComparison"] = {
                "sourceRaster": {
                    "projectedEpsg": 6344,
                    "geographicEpsg": 6318,
                    "datum": "NAD83(2011)",
                    "unit": "metre",
                    "verifiedFrom": "MrSID internal GeoTIFF WKT in the first 4 MiB of the native source raster",
                    "wkt": sid.get("projectionWktSnippet"),
                    "epsgCodesFoundInHeader": epsg_codes,
                },
                "imageService": {
                    "url": IMAGE_SERVICE_URL,
                    "advertisedWkid": service_wkid,
                    "advertisedSpatialReference": service_spatial_reference,
                    "pixelSizeX": service_metadata.get("pixelSizeX"),
                    "pixelSizeY": service_metadata.get("pixelSizeY"),
                },
                "advertisedCrsMismatch": service_wkid != 6344,
                "interpretation": (
                    "The native source MrSID identifies EPSG:6344 (NAD83(2011) / UTM zone 15N), "
                    "while the ImageServer advertises EPSG:26915 (generic NAD83 / UTM zone 15N). "
                    "Do not treat the service WKID as the native source CRS. Existing EPSG:26915 "
                    "service exports remain qualitative until the service reprojection behavior is "
                    "independently reconciled against the native source raster."
                ),
            }
            report["rangeRequestsOnly"] = True
            report["rasterPixelsDownloaded"] = False
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="artifacts/msdis-city-archive-range-inspection.json")
    args = parser.parse_args()
    try:
        report = inspect_archive()
    except RangeNotSupported as exc:
        report = {
            "schemaVersion": 1,
            "archiveUrl": ARCHIVE_URL,
            "expectedArchiveBytes": EXPECTED_BYTES,
            "rangeRequestsOnly": True,
            "inspectionStatus": "not_supported",
            "reason": str(exc),
            "rasterPixelsDownloaded": False,
        }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
