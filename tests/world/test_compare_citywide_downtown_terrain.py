from __future__ import annotations

import unittest

import numpy as np

from scripts.world.compare_citywide_downtown_terrain import TerrainOverlapError, compare_grids


def header(origin_east=0.0, origin_north=2.0, spacing_east=1.0, spacing_north=1.0, anchor=100.0):
    return {
        "origin_east": origin_east,
        "origin_north": origin_north,
        "spacing_east": spacing_east,
        "spacing_north": spacing_north,
        "anchor_elevation_metres": anchor,
        "coordinate_reference": {"horizontal": "EPSG:6344", "vertical": "EPSG:5703"},
        "source": {"vertical_datums": ["NAVD88"]},
    }


class TerrainOverlapComparisonTests(unittest.TestCase):
    def test_compares_absolute_elevations_using_each_grid_anchor(self):
        citywide = np.full((3, 3), 10.0, dtype=np.float32)
        downtown = np.full((3, 3), 9.0, dtype=np.float32)
        report = compare_grids(
            header(anchor=100.0), citywide,
            header(anchor=101.0), downtown,
        )
        self.assertEqual(report["sample_count"], 9)
        self.assertAlmostEqual(report["bias_mean_metres"], 0.0)
        self.assertAlmostEqual(report["rmse_metres"], 0.0)
        self.assertEqual(report["anchor_elevation_difference_metres"], -1.0)

    def test_excludes_downtown_nodata_samples(self):
        citywide = np.full((3, 3), 10.0, dtype=np.float32)
        downtown = np.full((3, 3), 10.0, dtype=np.float32)
        downtown[1, 1] = np.nan
        report = compare_grids(header(), citywide, header(), downtown)
        self.assertEqual(report["sample_count"], 8)
        self.assertEqual(report["downtown_valid_sample_count"], 8)

    def test_rejects_non_overlapping_grids(self):
        citywide = np.full((3, 3), 10.0, dtype=np.float32)
        downtown = np.full((3, 3), 10.0, dtype=np.float32)
        with self.assertRaises(TerrainOverlapError):
            compare_grids(
                header(origin_east=10000), citywide,
                header(), downtown,
            )


if __name__ == "__main__":
    unittest.main()
