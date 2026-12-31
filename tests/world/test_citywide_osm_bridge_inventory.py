import unittest

from shapely.geometry import LineString, Polygon, shape

from scripts.world.compile_citywide_osm_bridge_inventory import apply_bridge_renderability_policy, identify_bridge_records


class CitywideBridgeInventoryTests(unittest.TestCase):
    def setUp(self):
        self.water = [("osm:way:900", "river", Polygon([(-2, -5), (2, -5), (2, 5), (-2, 5)]))]

    def road(self, way_id="osm:way:100", tags=None, geometry=None):
        return {
            "way_id": way_id,
            "source_object_id": way_id.rsplit(":", 1)[-1],
            "tags": {"highway": "primary", **(tags or {})},
            "geometry": geometry or LineString([(-10, 0), (10, 0)]),
        }

    def test_explicit_osm_bridge_is_source_tagged_and_preserves_full_way(self):
        road = self.road(tags={"bridge": "yes"})
        records = identify_bridge_records([road], self.water)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["classification"], "explicit_osm_bridge")
        self.assertEqual(records[0]["confidence"], "source_tagged")
        self.assertAlmostEqual(records[0]["length_m"], 20.0)
        self.assertEqual(records[0]["water_source_ids"], [])

    def test_untagged_road_is_clipped_to_exact_water_crossing_span(self):
        records = identify_bridge_records([self.road()], self.water)
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["classification"], "inferred_water_crossing")
        self.assertEqual(record["water_source_ids"], ["osm:way:900"])
        self.assertAlmostEqual(record["length_m"], 4.0)
        self.assertAlmostEqual(record["geometry"]["coordinates"][0][0], -2.0)
        self.assertAlmostEqual(record["geometry"]["coordinates"][-1][0], 2.0)

    def test_non_crossing_and_tunnel_are_not_inferred_as_bridges(self):
        away = self.road(geometry=LineString([(-10, 20), (10, 20)]))
        tunnel = self.road(tags={"tunnel": "yes"})
        self.assertEqual(identify_bridge_records([away, tunnel], self.water), [])

    def test_explicit_no_tag_is_retained_as_conflicting_candidate_evidence(self):
        records = identify_bridge_records([self.road(tags={"bridge": "no"})], self.water)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["classification"], "inferred_water_crossing")
        self.assertEqual(records[0]["bridge_tag"], "no")


    def test_parallel_footway_is_suppressed_when_a_road_bridge_represents_the_same_corridor(self):
        road = self.road("osm:way:100", {"bridge": "yes", "highway": "primary"})
        path = self.road("osm:way:101", {"bridge": "yes", "highway": "footway"},
                         LineString([(-10, 3), (10, 3)]))
        records = identify_bridge_records([road, path], self.water)
        apply_bridge_renderability_policy(records)
        by_way = {record["source_way_id"]: record for record in records}
        self.assertTrue(by_way["osm:way:100"]["renderable"])
        self.assertFalse(by_way["osm:way:101"]["renderable"])




    def test_gravois_avenue_contiguous_road_segments_and_flanking_footways_render_as_one_bridge(self):
        road_a = self.road(
            "osm:way:1389714270",
            {"bridge": "yes", "highway": "primary", "name": "Gravois Avenue", "layer": "1"},
            LineString([(-9389.746420041192, -7036.5696729160845),
                        (-9411.518480207305, -7057.517553406768)]),
        )
        road_b = self.road(
            "osm:way:43827609",
            {"bridge": "yes", "highway": "primary", "name": "Gravois Avenue", "layer": "1"},
            LineString([(-9411.518480207305, -7057.517553406768),
                        (-9439.499595920439, -7084.424711160362)]),
        )
        north_footway = self.road(
            "osm:way:1442493808",
            {"bridge": "yes", "highway": "footway", "layer": "1"},
            LineString([(-9431.297634494142, -7092.536922014318),
                        (-9382.469807006186, -7043.764849934727)]),
        )
        south_footway = self.road(
            "osm:way:1442493812",
            {"bridge": "yes", "highway": "footway", "layer": "1"},
            LineString([(-9447.594027839717, -7076.4093049885705),
                        (-9398.748135044589, -7027.659015996382)]),
        )
        records = identify_bridge_records([road_a, road_b, north_footway, south_footway], self.water)
        apply_bridge_renderability_policy(records)
        visible = [record for record in records if record["renderable"]]
        self.assertEqual(len(visible), 1)
        bridge = visible[0]
        self.assertEqual(bridge["source_way_id"], "osm:way:1389714270")
        self.assertEqual(
            bridge["render_component_way_ids"],
            ["osm:way:1389714270", "osm:way:43827609"],
        )
        self.assertAlmostEqual(shape(bridge["render_geometry"]).length, 69.0324799, places=4)
        self.assertAlmostEqual(shape(bridge["geometry"]).length, 30.2131809, places=4)
        suppressed = {record["source_way_id"]: record["render_reason"]
                      for record in records if not record["renderable"]}
        self.assertEqual(suppressed["osm:way:43827609"], "contiguous_segment_of_same_road_bridge")
        self.assertEqual(suppressed["osm:way:1442493808"], "parallel_path_component_of_nearby_road_bridge")
        self.assertEqual(suppressed["osm:way:1442493812"], "parallel_path_component_of_nearby_road_bridge")

    def test_near_identical_same_named_vehicle_ways_share_one_bridge_deck(self):
        first = self.road("osm:way:301", {"bridge": "yes", "highway": "primary", "name": "Main Street"},
                          LineString([(-10, 0), (10, 0)]))
        second = self.road("osm:way:302", {"bridge": "yes", "highway": "primary", "name": "Main Street"},
                           LineString([(-10, 1.5), (10, 1.5)]))
        records = identify_bridge_records([first, second], self.water)
        apply_bridge_renderability_policy(records)
        visible = [record for record in records if record["renderable"]]
        self.assertEqual(len(visible), 1)
        self.assertGreaterEqual(visible[0]["render_width_m"], 12.0)
        self.assertEqual(
            next(record for record in records if not record["renderable"])["render_reason"],
            "duplicate_parallel_vehicle_way_same_bridge_structure",
        )

    def test_parallel_named_greenway_ways_become_one_wider_pedestrian_bridge(self):
        first = self.road("osm:way:201", {"bridge": "yes", "highway": "cycleway", "name": "Greenway"},
                          LineString([(-10, 0), (10, 0)]))
        second = self.road("osm:way:202", {"bridge": "yes", "highway": "footway", "name": "Greenway"},
                           LineString([(-10, 2.5), (10, 2.5)]))
        records = identify_bridge_records([first, second], self.water)
        apply_bridge_renderability_policy(records)
        visible = [record for record in records if record["renderable"]]
        self.assertEqual(len(visible), 1)
        self.assertGreaterEqual(visible[0]["render_width_m"], 7.5)
        self.assertEqual(
            next(record for record in records if not record["renderable"])["render_reason"],
            "parallel_component_of_same_named_pedestrian_bridge",
        )

    def test_stairs_are_not_rendered_as_full_bridge_decks(self):
        stairs = self.road(tags={"bridge": "yes", "highway": "steps"})
        records = identify_bridge_records([stairs], self.water)
        apply_bridge_renderability_policy(records)
        self.assertFalse(records[0]["renderable"])

    def test_standalone_footbridge_remains_renderable(self):
        footway = self.road(tags={"bridge": "yes", "highway": "footway"})
        records = identify_bridge_records([footway], self.water)
        apply_bridge_renderability_policy(records)
        self.assertTrue(records[0]["renderable"])

    def test_output_order_is_deterministic(self):
        roads = [
            self.road("osm:way:200"),
            self.road("osm:way:100"),
        ]
        first = identify_bridge_records(roads, self.water)
        second = identify_bridge_records(list(reversed(roads)), self.water)
        self.assertEqual([item["id"] for item in first], [item["id"] for item in second])


if __name__ == "__main__":
    unittest.main()
