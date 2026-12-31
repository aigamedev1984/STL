import unittest

from shapely.geometry import LineString, Point, Polygon

from scripts.research.export_citywide_osm import (
    _member_type_code,
    _normalize_components,
    build_osm_feature,
    address_match_keys_from_osm_tags,
    classify_osm_layers,
    classify_projected_geometry,
    sanitize_tags,
)


class CitywideOSMExportTests(unittest.TestCase):
    def test_tag_allowlist_keeps_gameplay_tags_and_excludes_addresses_and_contacts(self):
        tags = sanitize_tags({
            "highway": "residential",
            "name": "Example Street",
            "surface": "asphalt",
            "addr:housenumber": "123",
            "addr:street": "Example Street",
            "office": "company",
            "craft": "electrician",
            "phone": "555-0100",
            "email": "test@example.com",
            "contact:website": "https://example.test",
            "user": "contributor",
            "uid": "123",
        })
        self.assertEqual(tags, {
            "highway": "residential",
            "name": "Example Street",
            "surface": "asphalt",
            "office": "company",
            "craft": "electrician",
        })

    def test_classifies_common_city_layers(self):
        self.assertEqual(
            classify_osm_layers("LineString", {"highway": "residential", "surface": "asphalt"}),
            ["transportation"],
        )
        self.assertEqual(
            classify_osm_layers("Polygon", {"building": "yes", "building:part": "yes"}),
            ["building_parts", "buildings"],
        )
        self.assertEqual(
            classify_osm_layers("Polygon", {"natural": "water", "leisure": "park"}),
            ["leisure", "natural", "water_areas"],
        )
        self.assertEqual(
            classify_osm_layers("Point", {"natural": "tree"}),
            ["vegetation"],
        )
        self.assertEqual(
            classify_osm_layers("Point", {"highway": "bus_stop"}),
            ["transit"],
        )
        self.assertEqual(
            classify_osm_layers("Polygon", {"building": "commercial", "office": "company", "craft": "electrician"}),
            ["buildings", "crafts", "offices"],
        )

    def test_classifies_inside_crossing_context_and_outside_geometries(self):
        city = Polygon([(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)])
        context = city.buffer(25)
        inside = LineString([(10, 10), (20, 20)])
        crossing = LineString([(95, 10), (105, 10)])
        outside_city = Point(110, 20)
        outside_context = Point(130, 20)
        self.assertEqual(classify_projected_geometry(inside, city, context), "inside")
        self.assertEqual(classify_projected_geometry(crossing, city, context), "crosses")
        self.assertEqual(classify_projected_geometry(outside_city, city, context), "context")
        self.assertIsNone(classify_projected_geometry(outside_context, city, context))

    def test_build_osm_feature_preserves_stable_identity_and_network_node_ids(self):
        geometry = LineString([(-90.2, 38.6), (-90.19, 38.61), (-90.18, 38.62)])
        source = {
            "id": "w123",
            "properties": {
                "@type": "way",
                "@id": 123,
                "@version": 4,
                "@timestamp": "2026-12-28T00:00:00Z",
                "@way_nodes": [11, 12, 13],
            },
        }
        feature = build_osm_feature(
            source, geometry, "way", "123",
            {"highway": "residential", "name": "Example Street"},
            ["transportation"], "inside", 4.0, False,
        )
        self.assertEqual(feature["id"], "osm:way:123:line")
        self.assertEqual(feature["properties"]["source_feature_id"], "osm:way:123")
        self.assertEqual(feature["properties"]["way_node_ids"], [11, 12, 13])
        self.assertTrue(feature["properties"]["way_node_alignment"])
        self.assertEqual(feature["properties"]["boundary_relation_uncertainty_m"], 4.0)

    def test_building_area_keeps_only_hashed_address_join_keys(self):
        geometry = Polygon([(-90.2, 38.6), (-90.19, 38.6), (-90.19, 38.61), (-90.2, 38.61), (-90.2, 38.6)])
        source = {"id": "w321", "properties": {"@way_nodes": []}}
        feature = build_osm_feature(
            source, geometry, "way", "321",
            {"building": "commercial", "name": "Example", "office": "company"},
            ["buildings", "offices"], "inside", 1.0, False,
            {"base": "a" * 64, "unit": "b" * 64},
        )
        props = feature["properties"]
        self.assertEqual(props["address_base_key_sha256"], "a" * 64)
        self.assertEqual(props["address_unit_key_sha256"], "b" * 64)
        self.assertNotIn("addr:housenumber", props["tags"])
        self.assertNotIn("addr:street", props["tags"])

    def test_address_point_feature_exports_hashes_without_raw_address_tags(self):
        keys = address_match_keys_from_osm_tags({
            "addr:housenumber": "1234",
            "addr:street": "South Grand Boulevard",
        })
        feature = build_osm_feature(
            {"id": "n123", "properties": {}},
            Point(-90.2, 38.6), "node", "123",
            {}, ["address_points"], "inside", 1.0, False, keys,
        )
        props = feature["properties"]
        self.assertEqual(props["geometry_role"], "point")
        self.assertEqual(props["address_base_key_sha256"], keys["base"])
        self.assertNotIn("addr:housenumber", props["tags"])
        self.assertNotIn("addr:street", props["tags"])

    def test_component_normalization_keeps_only_requested_geometry_family(self):
        from shapely.geometry import GeometryCollection, MultiLineString
        collection = GeometryCollection([
            LineString([(0, 0), (1, 1)]),
            Point(2, 2),
        ])
        result = _normalize_components(collection, "line")
        self.assertIsInstance(result, LineString)
        self.assertEqual(len(result.coords), 2)

    def test_member_type_codes_are_stable(self):
        self.assertEqual(_member_type_code("n"), "n")
        self.assertEqual(_member_type_code("way"), "w")
        self.assertEqual(_member_type_code("ItemType.RELATION"), "r")


if __name__ == "__main__":
    unittest.main()
