#!/usr/bin/env python3
"""Inspect a few raw Overture geometry values without exporting the dataset."""
from __future__ import annotations

import argparse
import json
import warnings

from pyproj import Transformer
from shapely import __version__ as shapely_version
from shapely import transform as shapely_transform
from shapely import wkb
from shapely.validation import explain_validity

from overturemaps import record_batch_reader
from overturemaps.core import StacIndexWarning


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default="2026-12-16.0")
    parser.add_argument("--feature-type", choices=("building", "building_part"), default="building")
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    bbox = (-90.33776157473699, 38.518468256863926, -90.14942165717385, 38.78782896384241)
    with warnings.catch_warnings():
        warnings.simplefilter("error", StacIndexWarning)
        reader = record_batch_reader(
            args.feature_type, bbox=bbox, release=args.release, stac=True,
            connect_timeout=30, request_timeout=180,
        )

    if reader is None:
        raise RuntimeError("Overture returned no reader for the diagnostic bbox")
    batch = next(iter(reader), None)
    if batch is None:
        raise RuntimeError("Overture returned no record batches")

    source_transformer = Transformer.from_crs(
        "OGC:CRS84", "EPSG:26915", always_xy=True,
        allow_ballpark=True, only_best=False,
    )
    print(json.dumps({
        "release": args.release,
        "source_transformer_description": source_transformer.description,
        "source_transformer_accuracy_m": source_transformer.accuracy,
        "sample_coordinate_transform": source_transformer.transform(-90.3377938, 38.5251284, errcheck=True),
        "feature_type": args.feature_type,
        "shapely_version": shapely_version,
        "batch_rows": batch.num_rows,
        "schema": str(batch.schema),
    }, indent=2))

    for index, record in enumerate(batch.to_pylist()[:args.limit]):
        value = record.get("geometry")
        details = {
            "index": index,
            "id": record.get("id"),
            "bbox": record.get("bbox"),
            "geometry_python_type": type(value).__name__,
        }
        if isinstance(value, memoryview):
            value = value.tobytes()
        if isinstance(value, bytearray):
            value = bytes(value)
        if isinstance(value, bytes):
            details["geometry_byte_length"] = len(value)
            details["wkb_prefix_hex"] = value[:64].hex()
            try:
                geometry = wkb.loads(value)
                details.update({
                    "decoded_type": geometry.geom_type,
                    "decoded_bounds": geometry.bounds,
                    "decoded_valid": geometry.is_valid,
                    "decoded_validity_reason": explain_validity(geometry),
                    "decoded_wkt_prefix": geometry.wkt[:240],
                })
                try:
                    projected = shapely_transform(
                        geometry,
                        lambda x, y: source_transformer.transform(x, y, errcheck=True),
                        interleaved=False,
                    )
                    details.update({
                        "projected_bounds": projected.bounds,
                        "projected_valid": projected.is_valid,
                        "projected_validity_reason": explain_validity(projected),
                    })
                except Exception as error:
                    details["projected_transform_error"] = f"{type(error).__name__}: {error}"
            except Exception as error:
                details["decode_error"] = f"{type(error).__name__}: {error}"
        elif isinstance(value, dict):
            details["geometry_dict_keys"] = list(value)
            details["geometry_preview"] = str(value)[:400]
        elif hasattr(value, "__geo_interface__"):
            details["geometry_interface"] = str(value.__geo_interface__)[:400]
        else:
            details["geometry_repr"] = repr(value)[:400]
        print(json.dumps(details, ensure_ascii=False, default=str))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
