import tempfile
import unittest
from pathlib import Path

from shapely.geometry import Point, box
from shapely.strtree import STRtree

from scripts.world.compile_citywide_business_building_semantics import (
    _associate_point,
    classify_osm_tags,
    game_category_for_place,
    summarize_building,
)


class CitywideBusinessSemanticTests(unittest.TestCase):
    def test_overture_categories_map_to_stable_game_categories(self):
        self.assertEqual(
            game_category_for_place({"basic_category": "restaurant", "taxonomy": {"hierarchy": ["food_and_drink", "restaurant"]}}),
            "food_and_drink",
        )
        self.assertEqual(
            game_category_for_place({"basic_category": "supermarket", "taxonomy": {"hierarchy": ["shopping", "supermarket"]}}),
            "retail",
        )
        self.assertEqual(
            game_category_for_place({"basic_category": "christian_place_of_worship", "taxonomy": {"hierarchy": ["cultural_and_historic"]}}),
            "religious",
        )
        self.assertIsNone(
            game_category_for_place({"basic_category": "park", "taxonomy": {"hierarchy": ["sports_and_recreation", "park"]}})
        )

    def test_osm_tags_map_to_game_categories(self):
        self.assertEqual(classify_osm_tags({"shop": "supermarket"}), "retail")
        self.assertEqual(classify_osm_tags({"amenity": "restaurant"}), "food_and_drink")
        self.assertEqual(classify_osm_tags({"amenity": "place_of_worship"}), "religious")
        self.assertEqual(classify_osm_tags({"building": "industrial"}), "industrial_logistics")
        self.assertIsNone(classify_osm_tags({"building": "yes"}))

    def test_direct_containment_is_automatic_but_nearby_is_review_only(self):
        geometries = [box(0, 0, 10, 10), box(20, 0, 30, 10)]
        tree = STRtree(geometries)
        direct = _associate_point(Point(5, 5), tree, geometries, 15)
        self.assertEqual(direct["method"], "point_inside_footprint")
        self.assertEqual(direct["confidence"], "high")
        near = _associate_point(Point(12, 5), tree, geometries, 15)
        self.assertEqual(near["method"], "nearby_review_only")
        self.assertEqual(near["confidence"], "review")
        self.assertEqual(near["nearest_building_index"], 0)
        self.assertEqual(near["distance_m"], 2.0)

    def test_overlapping_building_footprints_are_quarantined(self):
        geometries = [box(0, 0, 10, 10), box(5, 0, 15, 10)]
        tree = STRtree(geometries)
        result = _associate_point(Point(7, 5), tree, geometries, 15)
        self.assertEqual(result["method"], "ambiguous_multiple_footprints")
        self.assertEqual(result["confidence"], "ambiguous")
        self.assertEqual(len(result["building_indices"]), 2)

    def test_building_summary_supports_multi_tenant_and_mixed_use(self):
        places = [
            {"game_category": "food_and_drink"},
            {"game_category": "retail"},
        ]
        summary = summarize_building("unknown", places, {"building": "commercial"})
        self.assertEqual(summary["primary_game_category"], "mixed_use")
        self.assertEqual(summary["game_categories"], ["food_and_drink", "generic_commercial", "retail"])
        self.assertEqual(summary["occupant_count"], 2)
        self.assertTrue(summary["multi_place"])

    def test_residential_building_with_business_place_becomes_mixed_use(self):
        summary = summarize_building("residential", [{"game_category": "professional_services"}], {"building": "house"})
        self.assertEqual(summary["primary_game_category"], "mixed_use")


if __name__ == "__main__":
    unittest.main()
