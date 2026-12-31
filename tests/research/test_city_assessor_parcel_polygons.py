import unittest

from shapely.geometry import box

from scripts.research.export_city_assessor_parcel_polygons import (
    DATUM_TRANSFORMATION,
    DATUM_TRANSFORMATION_ACCURACY_M,
    DATUM_TRANSFORMATION_WKID,
    ParcelPolygonExportError,
    _merge_parcel_geometry,
    _parcel_page_query_params,
    _validate_geojson_crs,
)


class CityAssessorParcelPolygonExportTests(unittest.TestCase):
    def test_geojson_requires_project_epsg_6344(self):
        payload = {
            "type": "FeatureCollection",
            "crs": {
                "type": "name",
                "properties": {"name": "EPSG:6344"},
            },
            "features": [],
        }
        self.assertEqual(_validate_geojson_crs(payload), "EPSG:6344")

    def test_geojson_accepts_urn_form_of_project_epsg(self):
        payload = {
            "crs": {
                "type": "name",
                "properties": {"name": "urn:ogc:def:crs:EPSG::6344"},
            },
        }
        self.assertEqual(_validate_geojson_crs(payload), "URN:OGC:DEF:CRS:EPSG::6344")

    def test_geojson_rejects_missing_or_wrong_coordinate_reference(self):
        with self.assertRaises(ParcelPolygonExportError):
            _validate_geojson_crs({"type": "FeatureCollection", "features": []})
        with self.assertRaises(ParcelPolygonExportError):
            _validate_geojson_crs({
                "crs": {"type": "name", "properties": {"name": "EPSG:3857"}},
            })

    def test_parcel_query_requests_only_handle_and_geometry(self):
        params = _parcel_page_query_params(4000)
        self.assertEqual(params["outFields"], "Handle")
        self.assertIs(params["returnGeometry"], True)
        self.assertEqual(params["outSR"], 6344)
        self.assertEqual(params["resultOffset"], 4000)
        self.assertEqual(params["resultRecordCount"], 2000)
        self.assertEqual(params["orderByFields"], "OBJECTID ASC")
        self.assertEqual(params["datumTransformation"], DATUM_TRANSFORMATION)
        with self.assertRaises(ParcelPolygonExportError):
            _parcel_page_query_params(-1)

    def test_duplicate_handle_polygons_are_unioned(self):
        first = box(0, 0, 5, 10)
        merged, duplicate = _merge_parcel_geometry(None, first)
        self.assertFalse(duplicate)
        merged, duplicate = _merge_parcel_geometry(merged, box(5, 0, 10, 10))
        self.assertTrue(duplicate)
        self.assertEqual(merged.geom_type, "Polygon")
        self.assertEqual(merged.area, 100.0)
        self.assertTrue(merged.is_valid)

    def test_duplicate_handle_disjoint_parts_remain_a_multipolygon(self):
        first = box(0, 0, 5, 10)
        merged, _ = _merge_parcel_geometry(None, first)
        merged, duplicate = _merge_parcel_geometry(merged, box(20, 0, 25, 10))
        self.assertTrue(duplicate)
        self.assertEqual(merged.geom_type, "MultiPolygon")
        self.assertEqual(merged.area, 100.0)

    def test_datum_transformation_is_explicit_and_accurate(self):
        self.assertEqual(DATUM_TRANSFORMATION_WKID, 108354)
        self.assertEqual(DATUM_TRANSFORMATION["geoTransforms"][0]["wkid"], 108354)
        self.assertTrue(DATUM_TRANSFORMATION["geoTransforms"][0]["transformForward"])
        self.assertEqual(DATUM_TRANSFORMATION_ACCURACY_M, 0.1)


if __name__ == "__main__":
    unittest.main()
