from __future__ import annotations

import unittest

from shapely.geometry import box, mapping

from scripts.research.analyze_microsoft_residential_context import (
    build_semantic_sidecar,
    classify_osm_building,
)


def _microsoft_feature(feature_id: str) -> dict:
    return {
        "type": "Feature",
        "id": f"microsoft:test:{feature_id}",
        "properties": {
            "source_feature_id": feature_id,
            "boundary_relation": "inside",
        },
        "geometry": mapping(box(0, 0, 10, 10)),
    }


def _osm_building(feature_id: str, geometry, tags: dict) -> dict:
    return {
        "type": "Feature",
        "id": f"osm:way:{feature_id}:area",
        "properties": {
            "source_feature_id": f"osm:way:{feature_id}",
            "source_object_type": "way",
            "source_object_id": feature_id,
            "geometry_role": "area",
            "layers": ["buildings"],
            "tags": tags,
        },
        "geometry": mapping(geometry),
    }


def _residential_landuse(feature_id: str, geometry) -> dict:
    return {
        "type": "Feature",
        "id": f"osm:way:{feature_id}:area",
        "properties": {
            "source_feature_id": f"osm:way:{feature_id}",
            "geometry_role": "area",
            "layers": ["landuse"],
            "tags": {"landuse": "residential"},
        },
        "geometry": mapping(geometry),
    }


class MicrosoftResidentialContextTests(unittest.TestCase):
    def test_only_explicit_building_tags_receive_occupancy_class(self):
        self.assertEqual(classify_osm_building({"building": "house"}), "residential")
        self.assertEqual(classify_osm_building({"building": "apartments"}), "residential")
        self.assertEqual(classify_osm_building({"building:use": "residential"}), "residential")
        self.assertEqual(classify_osm_building({"building": "industrial"}), "non_residential")
        self.assertEqual(classify_osm_building({"building": "garage"}), "ancillary")
        self.assertEqual(classify_osm_building({"building": "shed"}), "ancillary")
        self.assertEqual(classify_osm_building({"building": "yes"}), "unclassified")
        self.assertEqual(classify_osm_building({}), "unclassified")

    def test_semantics_transfer_only_on_mutual_unique_high_overlap(self):
        microsoft = [_microsoft_feature("a"), _microsoft_feature("b")]
        microsoft_geometries = [box(0, 0, 10, 10), box(20, 0, 30, 10)]
        osm_buildings = [_osm_building("101", box(0, 0, 10, 10), {"building": "house"})]
        osm_geometries = [box(0, 0, 10, 10)]
        landuse = [_residential_landuse("501", box(-5, -5, 15, 15))]
        landuse_geometries = [box(-5, -5, 15, 15)]

        sidecar, summary = build_semantic_sidecar(
            microsoft,
            microsoft_geometries,
            osm_buildings,
            osm_geometries,
            landuse,
            landuse_geometries,
        )

        self.assertEqual(sidecar[0]["semantic_class"], "residential")
        self.assertEqual(sidecar[0]["osm_building_semantic_match"]["iou"], 1.0)
        self.assertTrue(sidecar[0]["residential_landuse_context"])
        self.assertEqual(sidecar[1]["semantic_class"], "unknown")
        self.assertFalse(sidecar[1]["residential_landuse_context"])
        self.assertEqual(summary["semantic_class_counts"]["residential"], 1)
        self.assertEqual(summary["semantic_class_counts"]["unknown"], 1)
        self.assertEqual(summary["city_features_in_residential_landuse_context"], 1)
        self.assertEqual(summary["city_residential_landuse_context_percent"], 50.0)

    def test_landuse_context_does_not_infer_residential_occupancy(self):
        microsoft = [_microsoft_feature("a")]
        microsoft_geometries = [box(0, 0, 10, 10)]
        landuse = [_residential_landuse("501", box(-5, -5, 15, 15))]
        landuse_geometries = [box(-5, -5, 15, 15)]

        sidecar, summary = build_semantic_sidecar(
            microsoft,
            microsoft_geometries,
            [],
            [],
            landuse,
            landuse_geometries,
        )

        self.assertTrue(sidecar[0]["residential_landuse_context"])
        self.assertEqual(sidecar[0]["semantic_class"], "unknown")
        self.assertIsNone(sidecar[0]["osm_building_semantic_match"])
        self.assertEqual(summary["microsoft_features_in_residential_landuse_context"], 1)

    def test_ambiguous_osm_match_does_not_transfer_semantics(self):
        microsoft = [_microsoft_feature("a"), _microsoft_feature("b")]
        same_geometry = box(0, 0, 10, 10)
        microsoft_geometries = [same_geometry, same_geometry]
        osm_buildings = [_osm_building("101", same_geometry, {"building": "house"})]
        osm_geometries = [same_geometry]

        sidecar, summary = build_semantic_sidecar(
            microsoft,
            microsoft_geometries,
            osm_buildings,
            osm_geometries,
            [],
            [],
        )

        self.assertTrue(all(item["semantic_class"] == "unknown" for item in sidecar))
        self.assertTrue(all(item["osm_building_semantic_match"] is None for item in sidecar))
        self.assertGreater(summary["match_quality"]["osm_ambiguous_best_matches"], 0)


if __name__ == "__main__":
    unittest.main()
