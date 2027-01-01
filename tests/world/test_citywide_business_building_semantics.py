import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from shapely.geometry import Point, box, mapping
from shapely.strtree import STRtree

from scripts.world.address_matching import address_match_keys
from scripts.world.compile_citywide_business_building_semantics import (
    BusinessSemanticError,
    _associate_building_to_parcels,
    _associate_point,
    _business_license_metadata,
    append_osm_place_if_unique,
    register_osm_place_building_assignment,
    _load_parcel_polygons,
    _load_osm_building_tags,
    _resolve_address_building,
    _resolve_place_address,
    classify_osm_tags,
    game_category_for_place,
    summarize_building,
    summarize_parcel_use,
)


class CitywideBusinessSemanticTests(unittest.TestCase):
    def test_open_source_only_semantics_has_no_assessor_redistribution_terms(self):
        license_metadata = _business_license_metadata(False, False)
        self.assertEqual(license_metadata["additional_terms"], [])
        self.assertEqual(
            license_metadata["source_licenses"],
            ["ODbL-1.0", "CDLA-Permissive-2.0", "Apache-2.0", "CC0-1.0"],
        )
        self.assertNotIn("Assessor", license_metadata["database"])
        self.assertNotIn("City of St. Louis", license_metadata["reason"])

    def test_assessor_enrichment_records_its_separate_terms(self):
        table_only = _business_license_metadata(True, False)
        self.assertEqual(len(table_only["additional_terms"]), 1)
        self.assertIn("Assessor land-use", table_only["source_licenses"][-1])
        polygon_only = _business_license_metadata(False, True)
        self.assertEqual(len(polygon_only["additional_terms"]), 1)
        self.assertIn("GIS terms", polygon_only["additional_terms"][0])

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

    def test_parcel_polygon_loader_streams_and_verifies_integrity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = (
                json.dumps(
                    {"handle": "parcel-1", "geometry": mapping(box(0, 0, 10, 10))},
                    sort_keys=True,
                    separators=(",", ":"),
                ) + "\n"
            ).encode("utf-8")
            compressed = gzip.compress(raw, mtime=0)
            (root / "parcel-polygons.jsonl.gz").write_bytes(compressed)
            manifest = {
                "type": "STLCityAssessorParcelPolygonSnapshot",
                "schema_version": "1.0.0",
                "assets": {
                    "parcel_polygons": {
                        "file": "parcel-polygons.jsonl.gz",
                        "bytes": len(compressed),
                        "sha256": hashlib.sha256(compressed).hexdigest(),
                        "uncompressed_bytes": len(raw),
                        "uncompressed_sha256": hashlib.sha256(raw).hexdigest(),
                        "feature_count": 1,
                    }
                },
                "coordinate_reference": {"target": "EPSG:6344", "axis_order": ["east", "north"]},
            }
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            handles, geometries, loaded_manifest = _load_parcel_polygons(root, minimum_feature_count=1)
            self.assertEqual(handles, ["parcel-1"])
            self.assertEqual(geometries[0].area, 100.0)
            self.assertEqual(loaded_manifest["type"], "STLCityAssessorParcelPolygonSnapshot")


    def test_parcel_polygon_association_accepts_a_single_high_coverage_parcel(self):
        building = box(0, 0, 10, 10)
        parcels = [box(-1, -1, 11, 11)]
        result = _associate_building_to_parcels(building, STRtree(parcels), parcels)
        self.assertEqual(result["method"], "parcel_polygon_intersection")
        self.assertEqual(result["parcel_indices"], [0])
        self.assertEqual(result["coverage"], 1.0)
        self.assertEqual(result["confidence"], "high")

    def test_parcel_polygon_association_combines_multiple_lots_only_when_they_cover_the_building(self):
        building = box(0, 0, 10, 10)
        parcels = [box(0, 0, 5, 10), box(5, 0, 10, 10)]
        result = _associate_building_to_parcels(building, STRtree(parcels), parcels)
        self.assertEqual(result["method"], "parcel_polygon_intersection")
        self.assertEqual(result["parcel_indices"], [0, 1])
        self.assertEqual(result["coverage"], 1.0)
        self.assertEqual(result["confidence"], "medium")

    def test_parcel_polygon_association_rejects_partial_or_overlapping_candidates(self):
        building = box(0, 0, 10, 10)
        partial = [box(0, 0, 6, 10)]
        partial_result = _associate_building_to_parcels(building, STRtree(partial), partial)
        self.assertEqual(partial_result["method"], "partial_or_ambiguous_parcel_intersection")
        self.assertEqual(partial_result["parcel_indices"], [])

        overlapping = [box(-1, -1, 11, 11), box(0, 0, 10, 10)]
        overlap_result = _associate_building_to_parcels(building, STRtree(overlapping), overlapping)
        self.assertEqual(overlap_result["method"], "ambiguous_overlapping_parcel_polygons")
        self.assertEqual(overlap_result["parcel_indices"], [])

    def test_spatial_parcel_match_method_is_preserved_in_summary(self):
        parcel_use = summarize_parcel_use([{
            "handle": "parcel-spatial",
            "landuse_codes": [
                {"code": "5810", "description": "Eating Places", "game_category": "food_and_drink"}
            ],
            "_match_method": "parcel_polygon_coverage",
            "_match_source": "city_assessor_parcel_polygon",
            "_match_confidence": "high",
        }])
        self.assertEqual(parcel_use["association_method"], "parcel_polygon_intersection")
        self.assertEqual(parcel_use["association_methods"], ["parcel_polygon_coverage"])
        self.assertEqual(parcel_use["association_confidence"], "high")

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

    def test_osm_place_source_identity_cannot_attach_to_multiple_buildings(self):
        assignments = {}
        register_osm_place_building_assignment(assignments, "osm:node:1", 7)
        register_osm_place_building_assignment(assignments, "osm:node:1", 7)
        with self.assertRaisesRegex(BusinessSemanticError, "multiple building footprints"):
            register_osm_place_building_assignment(assignments, "osm:node:1", 8)

    def test_osm_poi_dedup_uses_exact_source_identity_not_name_or_category(self):
        building = {"places": [{
            "place_id": "osm:node:1",
            "name": "UMB Bank",
            "game_category": "professional_services",
            "source_type": "osm",
            "sources": [{
                "source": "OpenStreetMap",
                "source_feature_id": "osm:node:1",
                "license": "ODbL-1.0",
            }],
        }]}
        exact_duplicate = {
            "source_feature_id": "osm:node:1",
            "tags": {"name": "UMB Bank", "amenity": "atm"},
        }
        self.assertFalse(append_osm_place_if_unique(building, exact_duplicate, "professional_services"))
        self.assertEqual(len(building["places"]), 1)

        distinct_bank_and_atm = {
            "source_feature_id": "osm:node:2",
            "tags": {"name": "UMB Bank", "amenity": "bank"},
        }
        self.assertTrue(append_osm_place_if_unique(building, distinct_bank_and_atm, "professional_services"))
        self.assertEqual(len(building["places"]), 2)
        self.assertEqual(building["places"][-1]["place_id"], "osm:node:2")


    def test_assessor_parcel_use_fills_building_category_without_a_place(self):
        parcel_use = summarize_parcel_use([{
            "handle": "parcel-1",
            "address_base_key_sha256": "a" * 64,
            "_match_method": "address_hash_unit",
            "_match_source": "osm_building_address_hash",
            "landuse_codes": [
                {"code": "5810", "description": "Eating Places", "game_category": "food_and_drink"}
            ],
        }])
        self.assertEqual(parcel_use["primary_game_category"], "food_and_drink")
        self.assertEqual(parcel_use["association_confidence"], "high")
        summary = summarize_building("unknown", [], {}, parcel_use)
        self.assertEqual(summary["primary_game_category"], "food_and_drink")

    def test_zoning_is_separate_from_actual_use_and_does_not_override_it(self):
        parcel_use = summarize_parcel_use([{
            "handle": "parcel-zoned-industrial",
            "landuse_codes": [
                {"code": "5810", "description": "Eating Places", "game_category": "food_and_drink"}
            ],
            "zoning_codes": [
                {
                    "field": "ZONING1",
                    "code": "J",
                    "district_name": "Industrial District",
                    "zoning_category": "industrial_zoning",
                }
            ],
        }])
        self.assertEqual(parcel_use["primary_game_category"], "food_and_drink")
        self.assertEqual(parcel_use["zoning_primary_category"], "industrial_zoning")
        summary = summarize_building("unknown", [], {}, parcel_use)
        self.assertEqual(summary["primary_game_category"], "food_and_drink")
        self.assertEqual(summary["zoning_primary_category"], "industrial_zoning")

    def test_zoning_only_parcel_keeps_unknown_current_use(self):
        parcel_use = summarize_parcel_use([{
            "handle": "parcel-zoned-commercial",
            "landuse_codes": [],
            "zoning_codes": [
                {
                    "field": "ZONING1",
                    "code": "F",
                    "district_name": "Neighborhood Commercial District",
                    "zoning_category": "commercial_zoning",
                }
            ],
        }])
        self.assertEqual(parcel_use["primary_game_category"], "unknown")
        self.assertEqual(parcel_use["zoning_primary_category"], "commercial_zoning")
        summary = summarize_building("non_residential", [], {}, parcel_use)
        self.assertEqual(summary["primary_game_category"], "generic_non_residential")
        self.assertEqual(summary["zoning_primary_category"], "commercial_zoning")

    def test_multiple_assessor_use_categories_mark_parcel_mixed_use(self):
        parcel_use = summarize_parcel_use([{
            "handle": "parcel-2",
            "landuse_codes": [
                {"code": "5810", "description": "Eating Places", "game_category": "food_and_drink"},
                {"code": "6110", "description": "Banking", "game_category": "professional_services"},
            ],
        }])
        self.assertEqual(parcel_use["primary_game_category"], "mixed_use")

    def test_osm_loader_reads_building_and_address_point_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "features.geojsonl.gz"
            features = [
                {
                    "type": "Feature",
                    "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]},
                    "properties": {
                        "source_license": "ODbL-1.0",
                        "source_feature_id": "osm:way:1",
                        "geometry_role": "area",
                        "layers": ["buildings"],
                        "tags": {"building": "commercial"},
                        "address_base_key_sha256": "a" * 64,
                    },
                },
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-90.2, 38.6]},
                    "properties": {
                        "source_license": "ODbL-1.0",
                        "source_feature_id": "osm:node:2",
                        "geometry_role": "point",
                        "layers": ["address_points"],
                        "tags": {},
                        "address_base_key_sha256": "b" * 64,
                    },
                },
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-90.21, 38.61]},
                    "properties": {
                        "source_license": "ODbL-1.0",
                        "source_feature_id": "osm:node:3",
                        "geometry_role": "point",
                        "layers": ["shops"],
                        "tags": {"shop": "supermarket", "name": "Market"},
                    },
                },
            ]
            with gzip.open(path, "wt", encoding="utf-8") as stream:
                for feature in features:
                    stream.write(json.dumps(feature) + "\n")
            buildings, points = _load_osm_building_tags(path)
            self.assertIn("osm:way:1", buildings)
            self.assertEqual(len(points), 2)
            self.assertEqual(points[0]["address_base_key_sha256"], "b" * 64)
            self.assertEqual(points[1]["game_category"], "retail")

    def test_address_match_requires_a_unique_building_and_exact_unit_when_present(self):
        candidates = {
            "base": [
                {"building_index": 2, "unit_hash": "unit-a", "source": "osm_address_point_hash"},
                {"building_index": 2, "unit_hash": "unit-b", "source": "osm_address_point_hash"},
            ]
        }
        exact = _resolve_address_building(candidates["base"], "unit-a")
        self.assertEqual(exact["building_index"], 2)
        self.assertEqual(exact["confidence"], "high")
        no_match = _resolve_address_building(candidates["base"], "unit-c")
        self.assertNotIn("building_index", no_match)

    def test_place_can_be_associated_by_exact_normalized_address(self):
        keys = address_match_keys("1000", "S Grand Blvd", "2")
        address_candidates = {
            keys["base"]: [
                {"building_index": 4, "unit_hash": keys["unit"], "source": "osm_address_point_hash"}
            ]
        }
        place = {"addresses": [{"freeform": "1000 S Grand Blvd #2, St. Louis, MO 63104"}]}
        result = _resolve_place_address(place, address_candidates)
        self.assertEqual(result["building_index"], 4)
        self.assertEqual(result["confidence"], "high")
        self.assertEqual(result["method"], "address_match_osm_building_or_point")

    def test_place_address_with_multiple_candidate_buildings_is_ambiguous(self):
        keys = address_match_keys("1000", "S Grand Blvd")
        address_candidates = {
            keys["base"]: [
                {"building_index": 4, "unit_hash": None, "source": "osm_building_address_hash"},
                {"building_index": 5, "unit_hash": None, "source": "osm_address_point_hash"},
            ]
        }
        place = {"addresses": [{"freeform": "1000 S Grand Blvd, St. Louis, MO 63104"}]}
        result = _resolve_place_address(place, address_candidates)
        self.assertEqual(result["method"], "ambiguous_address_building_match")
        self.assertEqual(result["building_indices"], [4, 5])

    def test_residential_building_with_business_place_becomes_mixed_use(self):
        summary = summarize_building("residential", [{"game_category": "professional_services"}], {"building": "house"})
        self.assertEqual(summary["primary_game_category"], "mixed_use")


if __name__ == "__main__":
    unittest.main()
