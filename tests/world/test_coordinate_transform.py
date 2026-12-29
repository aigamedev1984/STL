from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    import pyproj  # noqa: F401
except ModuleNotFoundError:
    raise unittest.SkipTest("pyproj tests run in the isolated projection dependency job")

from scripts.world.coordinate_transform import (
    CoordinateTransformError,
    LocalOrigin,
    configure_proj_data_directory,
    build_transform,
    origin_from_dataset,
    transform_to_local,
    transform_geometry,
)


class CoordinateTransformTests(unittest.TestCase):
    def setUp(self):
        self.origin = LocalOrigin(
            easting_m=743000.0, northing_m=4276000.0, elevation_m=130.0,
            horizontal_crs="EPSG:6344", vertical_crs="EPSG:5703",
            evidence=("survey:verified-origin",),
        )

    def test_configure_proj_data_directory_adds_local_path_and_disables_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            configured = configure_proj_data_directory(temporary)
            self.assertEqual(configured, str(Path(temporary).resolve()))
            self.assertFalse(pyproj.network.is_network_enabled())

    def test_configure_proj_data_directory_rejects_missing_path(self):
        with self.assertRaisesRegex(CoordinateTransformError, "does not exist"):
            configure_proj_data_directory("/path/that/does/not/exist/stl-proj")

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

    def test_programmatic_origin_requires_evidence_and_finite_values(self):
        invalid = LocalOrigin(743000.0, 4276000.0, 130.0, "EPSG:6344", "EPSG:5703", ())
        with self.assertRaisesRegex(CoordinateTransformError, "evidence"):
            transform_to_local(743100, 4276100, 132.5, source_crs="EPSG:6344", source_vertical_crs="EPSG:5703", origin=invalid)
        invalid = LocalOrigin(float("nan"), 4276000.0, 130.0, "EPSG:6344", "EPSG:5703", ("survey:record",))
        with self.assertRaisesRegex(CoordinateTransformError, "finite"):
            transform_to_local(743100, 4276100, 132.5, source_crs="EPSG:6344", source_vertical_crs="EPSG:5703", origin=invalid)

    def test_transforms_nested_polygon_coordinates_and_preserves_shape(self):
        geometry = {"type": "Polygon", "coordinates": [[[743100, 4276100, 132.5], [743110, 4276100, 132.5], [743110, 4276110, 133.0], [743100, 4276100, 132.5]]], "stl:meta": "preserved"}
        result, report = transform_geometry(geometry, source_crs="EPSG:6344", source_vertical_crs="EPSG:5703", origin=self.origin)
        self.assertEqual(result["stl:meta"], "preserved")
        self.assertEqual(result["type"], "Polygon")
        self.assertEqual(result["coordinates"][0][0], [100.0, 100.0, 2.5])
        self.assertEqual(result["coordinates"][0][-1], result["coordinates"][0][0])
        self.assertEqual(report.target_crs, "EPSG:6344")

    def test_transforms_multipolygon_and_line_nesting(self):
        geometry = {"type": "MultiPolygon", "coordinates": [[[[743100, 4276100, 130], [743101, 4276100, 130], [743101, 4276101, 130], [743100, 4276100, 130]]]]}
        result, _ = transform_geometry(geometry, source_crs="EPSG:6344", source_vertical_crs="EPSG:5703", origin=self.origin)
        self.assertEqual(result["coordinates"][0][0][0], [100.0, 100.0, 0.0])
        line = {"type": "MultiLineString", "coordinates": [[[743100, 4276100, 130], [743101, 4276101, 131]]]}
        line_result, _ = transform_geometry(line, source_crs="EPSG:6344", source_vertical_crs="EPSG:5703", origin=self.origin)
        self.assertEqual(line_result["coordinates"][0][1], [101.0, 101.0, 1.0])

    def test_rejects_malformed_geometry_position(self):
        with self.assertRaisesRegex(CoordinateTransformError, "3D"):
            transform_geometry({"type": "Point", "coordinates": [743100, 4276100]}, source_crs="EPSG:6344", source_vertical_crs="EPSG:5703", origin=self.origin)

    def test_non_finite_input_is_rejected(self):
        with self.assertRaisesRegex(CoordinateTransformError, "finite"):
            transform_to_local(float("nan"), 4276100, 132.5, source_crs="EPSG:6344",
                               source_vertical_crs="EPSG:5703", origin=self.origin)


if __name__ == "__main__":
    unittest.main()
