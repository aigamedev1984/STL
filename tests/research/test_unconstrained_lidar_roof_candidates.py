import unittest
import numpy as np

from scripts.research.derive_unconstrained_lidar_roof_candidates import (
    extract_candidates,
    fit_plane_ransac,
)


def synthetic_roof_tile(rough=False):
    width, height, resolution = 10, 8, 1.0
    xs, ys, zs, cells = [], [], [], []
    for row in range(2, 7):
        for col in range(1, 9):
            for dx, dy in ((0.2, 0.2), (0.8, 0.8)):
                x = col + dx
                y = height - (row + dy)
                z = 4.0 + 0.08 * x + 0.03 * y
                if rough:
                    z += 1.5 if len(zs) % 2 else -1.5
                xs.append(x)
                ys.append(y)
                zs.append(z)
                cells.append(row * width + col)
    return {
        "width": width,
        "height": height,
        "resolution_m": resolution,
        "bounds": (0.0, 0.0, float(width), float(height)),
        "ground_count": np.ones(width * height, dtype=np.uint32),
        "ground_sum": np.zeros(width * height, dtype=np.float64),
        "x": np.asarray(xs, dtype=np.float32),
        "y": np.asarray(ys, dtype=np.float32),
        "z": np.asarray(zs, dtype=np.float32),
        "cells": np.asarray(cells, dtype=np.int64),
    }


class UnconstrainedLidarRoofCandidateTests(unittest.TestCase):
    def test_plane_fit_recovers_flat_roof_patch(self):
        points = np.asarray([
            [0, 0, 4], [1, 0, 4.1], [0, 1, 4.05], [1, 1, 4.15],
            [2, 1, 4.25], [2, 2, 4.3], [3, 2, 4.4], [3, 3, 4.5],
        ], dtype=float)
        ratio, rmse = fit_plane_ransac(points)
        self.assertGreaterEqual(ratio, 0.9)
        self.assertLess(rmse, 0.05)

    def test_extracts_planar_elevated_surface_as_unapproved_candidate(self):
        features = extract_candidates(synthetic_roof_tile(), "synthetic")
        self.assertEqual(len(features), 1)
        props = features[0]["properties"]
        self.assertEqual(props["status"], "research-candidate-not-approved-building-footprint")
        self.assertEqual(props["candidate_type"], "elevated_planar_roof_surface_cluster")
        self.assertAlmostEqual(props["area_m2"], 40.0)
        self.assertGreater(props["heuristic_score"], 0.75)
        self.assertEqual(props["crs"], "EPSG:6344")

    def test_rough_elevated_canopy_like_surface_is_rejected(self):
        self.assertEqual(extract_candidates(synthetic_roof_tile(rough=True), "synthetic"), [])

    def test_empty_unclassified_surface_returns_no_candidates(self):
        tile = synthetic_roof_tile()
        tile["x"] = np.asarray([], dtype=np.float32)
        tile["y"] = np.asarray([], dtype=np.float32)
        tile["z"] = np.asarray([], dtype=np.float32)
        tile["cells"] = np.asarray([], dtype=np.int64)
        self.assertEqual(extract_candidates(tile, "empty"), [])


if __name__ == "__main__":
    unittest.main()
