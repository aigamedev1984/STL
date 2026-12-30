from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.inspect_usgs_opr_terrain_tiles import (
    _source_bounds_for_projected_region,
    load_pinned_opr_manifest,
    select_opr_tiles,
)


class _IdentityTransformer:
    def transform(self, x, y, *, direction):
        return x, y


class USGSOPRTerrainTileTests(unittest.TestCase):
    def test_selects_only_small_st_clair_opr_tiles(self):
        report = {
            "usgs_tnm_access": {
                "queries": [
                    {
                        "dataset": "Original Product Resolution (OPR) Digital Elevation Model (DEM)",
                        "items": [
                            {
                                "title": "USGS Original Project Resolution IL_HicksDome_FluorsparDistrict_2019_D19 2293_7090",
                                "downloadURL": "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/OPR/Projects/IL_HicksDome_FluorsparDistrict_2019_D19/tile.tif",
                                "sizeInBytes": 1000,
                                "format": "GeoTIFF",
                            },
                            {
                                "title": "USGS Original Project Resolution IL_5_County_2014_15 2148",
                                "downloadURL": "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/OPR/Projects/IL_5_County_2014_15/large.tif",
                                "sizeInBytes": 12_000_000_000,
                                "format": "GeoTIFF",
                            },
                        ],
                    }
                ]
            }
        }

        selected = select_opr_tiles(report)

        self.assertEqual(len(selected), 1)
        self.assertIn("2293_7090", selected[0]["title"])

    def test_rejects_oversized_or_untrusted_matching_products(self):
        report = {
            "usgs_tnm_access": {
                "queries": [
                    {
                        "dataset": "Original Product Resolution (OPR) Digital Elevation Model (DEM)",
                        "items": [
                            {
                                "title": "USGS Original Project Resolution IL_HicksDome_FluorsparDistrict_2019_D19 2293_7090",
                                "downloadURL": "https://example.test/IL_HicksDome_FluorsparDistrict_2019_D19/tile.tif",
                                "sizeInBytes": 1000,
                                "format": "GeoTIFF",
                            }
                        ],
                    }
                ]
            }
        }

        with self.assertRaisesRegex(ValueError, "unexpected USGS OPR"):
            select_opr_tiles(report)

    def test_pinned_manifest_requires_project_allowlist_and_sha256(self):
        manifest = {
            "schema_version": "1.0.0",
            "project": "IL_HicksDome_FluorsparDistrict_2019_D19",
            "license": "USGS 3DEP public domain",
            "tiles": [{
                "title": "USGS Original Project Resolution IL_HicksDome_FluorsparDistrict_2019_D19 2293_7090",
                "downloadURL": "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/OPR/Projects/IL_HicksDome_FluorsparDistrict_2019_D19/tile.tif",
                "sizeInBytes": 1000,
                "sha256": "a" * 64,
                "filename": "tile.tif",
                "format": "GeoTIFF",
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            loaded, items = load_pinned_opr_manifest(path)

        self.assertEqual(loaded["project"], manifest["project"])
        self.assertEqual(len(items), 1)

    def test_projected_region_bounds_are_inverted_to_source_bounds(self):
        bounds = _source_bounds_for_projected_region(
            {"east_min": 10.0, "east_max": 20.0, "north_min": 30.0, "north_max": 40.0},
            _IdentityTransformer(),
            edge_spacing_m=5.0,
        )

        self.assertEqual(bounds, [10.0, 30.0, 20.0, 40.0])


if __name__ == "__main__":
    unittest.main()
