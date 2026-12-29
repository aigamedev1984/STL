from __future__ import annotations

import os
import unittest
from pathlib import Path

try:
    import pyproj
except ModuleNotFoundError:
    raise unittest.SkipTest("pyproj tests run in the isolated projection dependency job")

from scripts.world.coordinate_transform import (
    CoordinateTransformError,
    LocalOrigin,
    build_transform,
    configure_grid_directory,
    transform_to_local,
)


GRID_DIR = os.environ.get("STL_NADCON5_GRID_DIR")
if not GRID_DIR:
    raise unittest.SkipTest("set STL_NADCON5_GRID_DIR to run NADCON5 integration controls")


class CoordinateTransformNADCON5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.grid_dir = str(Path(GRID_DIR).resolve())
        configure_grid_directory(cls.grid_dir)

    def test_grid_directory_is_pinned_and_network_is_disabled(self):
        self.assertEqual(configure_grid_directory(self.grid_dir), self.grid_dir)
        self.assertFalse(pyproj.network.is_network_enabled())

    def test_nad83_1986_matches_ngs_ncat(self):
        transformer, _ = build_transform("EPSG:4269", grid_dir=self.grid_dir)
        east, north = transformer.transform(
            -90.18511111111111, 38.62415, errcheck=True
        )
        self.assertAlmostEqual(transformer.accuracy, 0.2, places=9)
        self.assertLess(((east - 745052.345) ** 2 + (north - 4278828.094) ** 2) ** 0.5, 0.05)

    def test_missouri_harn_controls_match_ngs_ncat(self):
        transformer, _ = build_transform("EPSG:4152", grid_dir=self.grid_dir)
        controls = (
            (-90.18930172777779, 38.6256908, 744682.340, 4278988.444),
            (-90.20532486111111, 38.612415472222224, 743332.107, 4277472.340),
        )
        for longitude, latitude, expected_east, expected_north in controls:
            with self.subTest(longitude=longitude, latitude=latitude):
                east, north = transformer.transform(longitude, latitude, errcheck=True)
                self.assertAlmostEqual(transformer.accuracy, 0.15, places=9)
                residual = ((east - expected_east) ** 2 + (north - expected_north) ** 2) ** 0.5
                self.assertLess(residual, 0.05)

    def test_missing_grid_directory_fails_closed(self):
        with self.assertRaisesRegex(CoordinateTransformError, "does not exist"):
            configure_grid_directory(str(Path(self.grid_dir) / "missing"))

    def test_transform_report_records_verified_grid_manifest(self):
        origin = LocalOrigin(
            easting_m=0.0,
            northing_m=0.0,
            elevation_m=0.0,
            horizontal_crs="EPSG:6344",
            vertical_crs="EPSG:5703",
            evidence=("test:origin-not-used-for-datum-check",),
        )
        _, report = transform_to_local(
            -90.18511111111111,
            38.62415,
            0.0,
            source_crs="EPSG:4269",
            source_vertical_crs="EPSG:5703",
            origin=origin,
            grid_dir=self.grid_dir,
        )
        self.assertEqual(report.grid_directory, self.grid_dir)
        self.assertRegex(report.grid_manifest_sha256 or "", r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
