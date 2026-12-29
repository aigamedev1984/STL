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
        "preview_frame": {"anchor_easting": 1000.0, "anchor_northing": 2000.0},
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

    def test_reports_projected_location_and_values_for_worst_residual(self):
        citywide = np.full((3, 3), 10.0, dtype=np.float32)
        downtown = np.full((3, 3), 10.0, dtype=np.float32)
        downtown[2, 1] = 0.0
        report = compare_grids(header(), citywide, header(), downtown)
        worst = report["worst_absolute_difference_sample"]
        self.assertEqual(worst["downtown_row"], 2)
        self.assertEqual(worst["downtown_column"], 1)
        self.assertAlmostEqual(worst["east_local_m"], 1.0)
        self.assertAlmostEqual(worst["east_projected_m"], 1001.0)
        self.assertAlmostEqual(worst["north_local_m"], 0.0)
        self.assertAlmostEqual(worst["north_projected_m"], 2000.0)
        self.assertAlmostEqual(worst["citywide_absolute_elevation_m"], 110.0)
        self.assertAlmostEqual(worst["downtown_absolute_elevation_m"], 100.0)
        self.assertAlmostEqual(worst["signed_difference_m"], 10.0)
        self.assertAlmostEqual(worst["absolute_difference_m"], 10.0)

    def test_samples_using_the_runtime_terrain_triangle_diagonal(self):
        citywide = np.array([[0.0, 0.0], [0.0, 10.0]], dtype=np.float32)
        downtown = np.array([[0.0]], dtype=np.float32)
        report = compare_grids(
            header(origin_east=0.0, origin_north=2.0),
            citywide,
            header(origin_east=0.75, origin_north=1.25),
            downtown,
        )
        # fx=fy=0.75 lies in the lower-right triangle; the runtime mesh
        # interpolates halfway from the diagonal to the 10m bottom-right node.
        self.assertAlmostEqual(
            report["worst_absolute_difference_sample"]["citywide_absolute_elevation_m"],
            105.0,
        )
        self.assertEqual(
            report["citywide_sample_interpolation"],
            "piecewise_linear_on_runtime_top_right_to_bottom_left_triangle_diagonal",
        )

    def test_reports_overlay_boundary_residuals_separately_from_interior(self):
        citywide = np.full((3, 3), 10.0, dtype=np.float32)
        downtown = np.full((3, 3), 10.0, dtype=np.float32)
        downtown[1, 1] = 0.0
        report = compare_grids(header(), citywide, header(), downtown)
        self.assertEqual(report["downtown_overlap_boundary_sample_count"], 8)
        self.assertAlmostEqual(report["boundary_absolute_difference_max_metres"], 0.0)
        self.assertAlmostEqual(report["absolute_difference_max_metres"], 10.0)

    def test_rejects_different_projected_preview_anchors(self):
        citywide = np.full((3, 3), 10.0, dtype=np.float32)
        downtown = np.full((3, 3), 10.0, dtype=np.float32)
        other = header()
        other["preview_frame"]["anchor_easting"] += 1.0
        with self.assertRaisesRegex(TerrainOverlapError, "different projected preview anchors"):
            compare_grids(header(), citywide, other, downtown)

    def test_rejects_different_vertical_coordinate_systems(self):
        citywide = np.full((3, 3), 10.0, dtype=np.float32)
        downtown = np.full((3, 3), 10.0, dtype=np.float32)
        other = header()
        other["coordinate_reference"]["vertical"] = "EPSG:5702"
        with self.assertRaisesRegex(TerrainOverlapError, "different or unspecified vertical"):
            compare_grids(header(), citywide, other, downtown)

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
