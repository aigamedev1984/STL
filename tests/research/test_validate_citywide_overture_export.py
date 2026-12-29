import unittest

from shapely.geometry import Polygon

from scripts.research.export_citywide_overture import build_feature_record
from scripts.research.validate_citywide_overture_export import (
    SnapshotValidationError,
    validate_feature,
)


class CitywideOvertureSnapshotValidationTests(unittest.TestCase):
    def make_feature(self, feature_type="building", property_path="/properties/height"):
        polygon = Polygon([
            (-90.2, 38.6), (-90.19, 38.6), (-90.19, 38.61),
            (-90.2, 38.61), (-90.2, 38.6),
        ])
        return build_feature_record(
            {
                "id": "feature-1",
                "building_id": "parent-1" if feature_type == "building_part" else None,
                "height": 12.5,
                "num_floors": 4,
                "geometry": polygon,
                "sources": [
                    {
                        "dataset": "OpenStreetMap",
                        "property": property_path,
                        "record_id": "way/1",
                    }
                ],
            },
            feature_type,
            "inside",
            "release-1",
            "2.1.0",
            boundary_relation_uncertainty_m=2.0,
        )

    def test_valid_feature_passes_geometry_and_provenance_contract(self):
        feature = self.make_feature()
        geometry, vertices = validate_feature(feature, "building", "release-1", "2.1.0")
        self.assertEqual(geometry.geom_type, "Polygon")
        self.assertEqual(vertices, 5)

    def test_invalid_json_pointer_is_rejected(self):
        feature = self.make_feature(property_path="/properties/height~2")
        with self.assertRaisesRegex(SnapshotValidationError, "JSON Pointer"):
            validate_feature(feature, "building", "release-1", "2.1.0")

    def test_unknown_schema_version_is_rejected(self):
        feature = self.make_feature()
        with self.assertRaisesRegex(SnapshotValidationError, "schema version"):
            validate_feature(feature, "building", "release-1", "unknown")

    def test_building_part_requires_parent_link(self):
        feature = self.make_feature(feature_type="building_part")
        feature["properties"]["building_id"] = None
        with self.assertRaisesRegex(SnapshotValidationError, "parent building ID"):
            validate_feature(feature, "building_part", "release-1", "2.1.0")


if __name__ == "__main__":
    unittest.main()
