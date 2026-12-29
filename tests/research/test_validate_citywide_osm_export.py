import unittest

from shapely.geometry import LineString, Point

from scripts.research.export_citywide_osm import build_osm_feature
from scripts.research.validate_citywide_osm_export import (
    OSMValidationError,
    validate_feature,
    validate_relation,
)


class CitywideOSMSnapshotValidationTests(unittest.TestCase):
    def make_network_feature(self):
        geometry = LineString([(-90.2, 38.6), (-90.19, 38.61), (-90.18, 38.62)])
        source = {
            "id": "w123",
            "properties": {
                "@version": 4,
                "@timestamp": "2026-12-28T00:00:00Z",
                "@way_nodes": [11, 12, 13],
            },
        }
        return build_osm_feature(
            source, geometry, "way", "123",
            {"highway": "residential", "name": "Example Street"},
            ["transportation"], "inside", 2.0, False,
        )

    def test_valid_network_feature_passes_topology_and_identity_contract(self):
        feature = self.make_network_feature()
        geometry, vertices = validate_feature(feature, 2.0)
        self.assertEqual(geometry.geom_type, "LineString")
        self.assertEqual(vertices, 3)

    def test_network_feature_without_node_ids_is_rejected(self):
        feature = self.make_network_feature()
        feature["properties"]["way_node_ids"] = None
        feature["properties"]["way_node_alignment"] = None
        with self.assertRaisesRegex(OSMValidationError, "missing source node IDs"):
            validate_feature(feature, 2.0)

    def test_forbidden_address_tag_is_rejected(self):
        feature = self.make_network_feature()
        feature["properties"]["tags"]["addr:housenumber"] = "123"
        with self.assertRaisesRegex(OSMValidationError, "allowlist"):
            validate_feature(feature, 2.0)

    def test_valid_point_feature_passes(self):
        source = {"id": "n99", "properties": {"@version": 1, "@timestamp": "2026-12-28T00:00:00Z"}}
        feature = build_osm_feature(
            source, Point(-90.2, 38.6), "node", "99",
            {"natural": "tree"}, ["vegetation"], "context", 2.0, False,
        )
        geometry, vertices = validate_feature(feature, 2.0)
        self.assertEqual(geometry.geom_type, "Point")
        self.assertEqual(vertices, 1)

    def test_complete_turn_restriction_relation_passes(self):
        relation = {
            "id": "osm:relation:10",
            "source_object_id": "10",
            "relation_type": "restriction",
            "tags": {"type": "restriction", "restriction": "no_left_turn"},
            "members": [
                {"type": "w", "ref": 100, "role": "from"},
                {"type": "n", "ref": 200, "role": "via"},
                {"type": "w", "ref": 300, "role": "to"},
            ],
            "missing_members": [],
            "missing_member_count": 0,
            "member_reference_complete": True,
        }
        validate_relation(relation)

    def test_incomplete_route_relation_is_preserved_but_flagged(self):
        member = {"type": "w", "ref": 999, "role": ""}
        relation = {
            "id": "osm:relation:11",
            "source_object_id": "11",
            "relation_type": "route",
            "tags": {"type": "route", "route": "bus"},
            "members": [member],
            "missing_members": [member],
            "missing_member_count": 1,
            "member_reference_complete": False,
        }
        validate_relation(relation)

    def test_inconsistent_relation_missing_member_count_is_rejected(self):
        relation = {
            "id": "osm:relation:12",
            "source_object_id": "12",
            "relation_type": "route",
            "tags": {"type": "route"},
            "members": [{"type": "w", "ref": 1, "role": ""}],
            "missing_members": [],
            "missing_member_count": 1,
            "member_reference_complete": True,
        }
        with self.assertRaisesRegex(OSMValidationError, "count is inconsistent"):
            validate_relation(relation)


if __name__ == "__main__":
    unittest.main()
