from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research.audit_terrain_nodata_water_grade import (
    _audit_road_grades,
    is_water_polygon,
)
from shapely.geometry import box


class TerrainNoDataWaterGradeTests(unittest.TestCase):
    def test_water_polygon_tag_detection_is_explicit(self):
        self.assertTrue(is_water_polygon({"natural": "water"}))
        self.assertTrue(is_water_polygon({"waterway": "riverbank"}))
        self.assertTrue(is_water_polygon({"landuse": "reservoir"}))
        self.assertTrue(is_water_polygon({"water": "lake"}))
        self.assertFalse(is_water_polygon({"natural": "wetland"}))
        self.assertFalse(is_water_polygon({"highway": "residential"}))

    def test_road_grade_intersection_counts_bridge_without_draping_it_as_ground(self):
        records = [
            {
                "geometry": {"type": "LineString", "coordinates": [[-5, 0], [5, 0]]},
                "grade": {"classification": "bridge", "signature": {"bridge": "yes", "layer": 2, "tunnel": "no"}},
                "source": {"object_id": "100"},
                "road_class": "primary",
                "semantics": {"name": "Test Bridge"},
            },
            {
                "geometry": {"type": "LineString", "coordinates": [[-5, 5], [5, 5]]},
                "grade": {"classification": "ground", "signature": {"bridge": "no", "layer": 0, "tunnel": "no"}},
                "source": {"object_id": "200"},
                "road_class": "residential",
                "semantics": {"name": "Test Street"},
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "corridors.jsonl.gz"
            with gzip.open(path, "wt", encoding="utf-8") as output:
                for record in records:
                    output.write(json.dumps(record) + "\n")
            result = _audit_road_grades(path, box(-1, -1, 1, 1))

        self.assertEqual(result["corridor_count"], 1)
        self.assertEqual(result["counts_by_grade"], {"bridge": 1})
        self.assertAlmostEqual(result["intersection_length_m_by_grade"]["bridge"], 2.0)
        self.assertEqual(result["corridors"][0]["name"], "Test Bridge")


if __name__ == "__main__":
    unittest.main()
