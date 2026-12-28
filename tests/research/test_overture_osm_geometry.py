import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.research.compare_overture_osm_geometry import (
    compare_polygon_geometries,
    osm_element_geometry,
    overture_record_geometry,
)

SPATIAL_DEPENDENCIES_AVAILABLE = (
    importlib.util.find_spec("shapely") is not None
    and importlib.util.find_spec("pyproj") is not None
)


@unittest.skipUnless(SPATIAL_DEPENDENCIES_AVAILABLE, "Install pinned Overture spatial research dependencies")
class OvertureOSMGeometryTests(unittest.TestCase):
    def test_direct_script_help_resolves_local_research_modules(self):
        script = Path(__file__).resolve().parents[2] / "scripts" / "research" / "compare_overture_osm_geometry.py"
        result = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--release", result.stdout)

    def test_osm_building_way_becomes_a_closed_polygon(self):
        element = {
            "type": "way",
            "id": 1,
            "geometry": [
                {"lon": -90.185, "lat": 38.624},
                {"lon": -90.184, "lat": 38.624},
                {"lon": -90.184, "lat": 38.625},
                {"lon": -90.185, "lat": 38.625},
                {"lon": -90.185, "lat": 38.624},
            ],
        }
        geometry = osm_element_geometry(element)
        self.assertEqual(geometry.geom_type, "Polygon")
        self.assertGreater(geometry.area, 0)

    def test_osm_multipolygon_relation_subtracts_inner_rings(self):
        outer = [
            {"lon": 0, "lat": 0},
            {"lon": 10, "lat": 0},
            {"lon": 10, "lat": 10},
            {"lon": 0, "lat": 10},
            {"lon": 0, "lat": 0},
        ]
        inner = [
            {"lon": 2, "lat": 2},
            {"lon": 8, "lat": 2},
            {"lon": 8, "lat": 8},
            {"lon": 2, "lat": 8},
            {"lon": 2, "lat": 2},
        ]
        relation = {
            "type": "relation",
            "id": 2,
            "members": [
                {"type": "way", "role": "outer", "geometry": outer},
                {"type": "way", "role": "inner", "geometry": inner},
            ],
        }
        geometry = osm_element_geometry(relation)
        self.assertAlmostEqual(geometry.area, 64.0)

    def test_overture_wkb_geometry_is_decoded(self):
        from shapely.geometry import Polygon

        polygon = Polygon([
            (-90.185, 38.624),
            (-90.184, 38.624),
            (-90.184, 38.625),
            (-90.185, 38.625),
        ])
        decoded = overture_record_geometry({"geometry": polygon.wkb})
        self.assertTrue(decoded.equals(polygon))

    def test_identical_source_polygons_have_perfect_iou(self):
        from shapely.geometry import Polygon

        polygon = Polygon([
            (-90.185, 38.624),
            (-90.184, 38.624),
            (-90.184, 38.625),
            (-90.185, 38.625),
        ])
        metrics = compare_polygon_geometries(polygon, polygon)
        self.assertEqual(metrics["intersectionOverUnion"], 1.0)
        self.assertEqual(metrics["centroidOffsetMeters"], 0.0)
        self.assertAlmostEqual(metrics["signedAreaDifferencePercent"], 0.0)


if __name__ == "__main__":
    unittest.main()
