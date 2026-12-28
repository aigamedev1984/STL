from __future__ import annotations

import unittest

try:
    import pyproj  # noqa: F401
except ModuleNotFoundError:
    raise unittest.SkipTest("pyproj tests run in the isolated projection dependency job")

from scripts.world.coordinate_transform import (
    CoordinateTransformError,
    LocalOrigin,
    build_transform,
    origin_from_dataset,
    transform_to_local,
)


class CoordinateTransformTests(unittest.TestCase):
    def setUp(self):
        self.origin = LocalOrigin(
            easting_m=743000.0, northing_m=4276000.0, elevation_m=130.0,
            horizontal_crs="EPSG:6344", vertical_crs="EPSG:5703",
            evidence=("survey:verified-origin",),
        )

    def test_geographic_axis_order_is_longitude_latitude(self):
        transformer, _ = build_transform("EPSG:4326")
        east, north = transformer.transform(-90.1848, 38.6247, errcheck=True)
        self.assertGreater(east, 700000)
        self.assertLess(east, 800000)
        self.assertGreater(north, 4200000)
        self.assertLess(north, 4300000)

    def test_projected_source_uses_metre_project_coordinates(self):
        transformer, _ = build_transform("EPSG:6344")
        east, north = transformer.transform(743100.0, 4276100.0, errcheck=True)
        self.assertAlmostEqual(east, 743100.0, places=5)
        self.assertAlmostEqual(north, 4276100.0, places=5)

    def test_local_output_subtracts_origin_in_enu_order(self):
        local, report = transform_to_local(
            743100.0, 4276100.0, 132.5, source_crs="EPSG:6344",
            source_vertical_crs="EPSG:5703", origin=self.origin,
        )
        self.assertAlmostEqual(local[0], 100.0, places=5)
        self.assertAlmostEqual(local[1], 100.0, places=5)
        self.assertAlmostEqual(local[2], 2.5, places=7)
        self.assertEqual(report.target_crs, "EPSG:6344")
        self.assertEqual(report.vertical_operation, "none; exact source/origin vertical CRS match required")

    def test_transform_is_deterministic(self):
        args = dict(source_crs="EPSG:6344", source_vertical_crs="EPSG:5703", origin=self.origin)
        first = transform_to_local(743100, 4276100, 132.5, **args)
        second = transform_to_local(743100, 4276100, 132.5, **args)
        self.assertEqual(first, second)

    def test_missing_source_crs_is_rejected(self):
        with self.assertRaisesRegex(CoordinateTransformError, "source_crs is required"):
            build_transform("")

    def test_invalid_source_crs_is_rejected(self):
        with self.assertRaises(CoordinateTransformError):
            build_transform("NOT_A_REAL_CRS")

    def test_unresolved_origin_is_rejected(self):
        with self.assertRaisesRegex(CoordinateTransformError, "must be resolved"):
            origin_from_dataset({"local_origin": {"status": "unresolved"}})

    def test_origin_requires_evidence_and_vertical_crs(self):
        base = {"local_origin": {
            "status": "resolved", "anchor": "Gateway Arch ground-level midpoint",
            "horizontal_crs": "EPSG:6344", "projected_easting_northing_m": [743000, 4276000],
            "elevation_m": 130, "evidence": [], "vertical_crs": "EPSG:5703",
        }}
        with self.assertRaisesRegex(CoordinateTransformError, "evidence"):
            origin_from_dataset(base)
        base["local_origin"]["evidence"] = ["survey:record"]
        del base["local_origin"]["vertical_crs"]
        with self.assertRaisesRegex(CoordinateTransformError, "vertical_crs"):
            origin_from_dataset(base)

    def test_vertical_datum_mismatch_is_rejected(self):
        with self.assertRaisesRegex(CoordinateTransformError, "must match"):
            transform_to_local(743100, 4276100, 132.5, source_crs="EPSG:6344",
                               source_vertical_crs="EPSG:4979", origin=self.origin)

    def test_non_finite_input_is_rejected(self):
        with self.assertRaisesRegex(CoordinateTransformError, "finite"):
            transform_to_local(float("nan"), 4276100, 132.5, source_crs="EPSG:6344",
                               source_vertical_crs="EPSG:5703", origin=self.origin)


if __name__ == "__main__":
    unittest.main()
