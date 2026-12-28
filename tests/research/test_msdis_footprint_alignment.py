import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PIL import Image, ImageDraw
    from shapely import wkb
    from shapely.geometry import box
    from scripts.research import inspect_msdis_footprint_alignment as qa
    QA_DEPENDENCIES_AVAILABLE = True
except ImportError:
    QA_DEPENDENCIES_AVAILABLE = False


@unittest.skipUnless(QA_DEPENDENCIES_AVAILABLE, "Install requirements-research-imagery.txt for geospatial overlay tests.")
class MsdisFootprintAlignmentTests(unittest.TestCase):
    def test_decode_overture_geometry_supports_geojson_and_wkb(self):
        geojson = {
            "type": "Polygon",
            "coordinates": [[[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]],
        }
        geo = qa._decode_overture_geometry({"geometry": {"format": "geojson", "data": geojson}})
        binary = wkb.dumps(box(0, 0, 3, 3)).hex()
        binary_geometry = qa._decode_overture_geometry({"geometry": {"format": "wkb_hex", "data": binary}})
        self.assertAlmostEqual(geo.area, 4.0)
        self.assertAlmostEqual(binary_geometry.area, 9.0)
        self.assertIsNone(qa._decode_overture_geometry({"geometry": None}))

    def test_load_overture_artifact_checks_release_aoi_and_geometry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "overture.json"
            geometry = {"format": "geojson", "data": {
                "type": "Polygon",
                "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
            }}
            report = {
                "provider": "Overture Maps Foundation",
                "release": qa.OVERTURE_RELEASE,
                "schemaVersion": qa.OVERTURE_SCHEMA_VERSION,
                "generatedAt": "2026-12-28T00:00:00Z",
                "aoiWgs84": {
                    "west": qa.AOI["west"], "south": qa.AOI["south"],
                    "east": qa.AOI["east"], "north": qa.AOI["north"],
                },
                "aoiResults": {
                    "building": {
                        "featureCount": 1,
                        "featureAudit": [{
                            "id": "feature-1",
                            "geometry": geometry,
                            "sources": [{"dataset": "OpenStreetMap", "record_id": "w123@1"}],
                        }],
                    },
                    "building_part": {
                        "featureCount": 1,
                        "featureAudit": [{
                            "id": "part-1",
                            "buildingId": "arch-parent",
                            "geometry": geometry,
                            "heightMeters": 20.0,
                            "minHeightMeters": 10.0,
                            "sources": [{"dataset": "OpenStreetMap", "record_id": "w456@2"}],
                        }],
                    },
                },
            }
            path.write_text(json.dumps(report), encoding="utf-8")
            records, parts, metadata = qa._load_overture_records(path, qa.OVERTURE_RELEASE)
            self.assertEqual(len(records), 1)
            self.assertEqual(len(parts), 1)
            self.assertAlmostEqual(records[0]["geometry"].area, 1.0)
            self.assertEqual(parts[0]["buildingId"], "arch-parent")
            self.assertEqual(metadata["schemaVersion"], qa.OVERTURE_SCHEMA_VERSION)
            self.assertEqual(metadata["buildingPartFeatureCount"], 1)
            self.assertEqual(qa._source_osm_keys(records[0]), {"way:123"})
            with self.assertRaises(ValueError):
                qa._load_overture_records(path, "different-release")

    def test_source_provenance_audit_reports_unmatched_osm_and_arch_part_tags(self):
        class IdentityTransformer:
            def transform(self, x, y):
                return x, y

        square = box(0, 0, 1, 1)
        parent_records = [{
            "id": "parent-feature",
            "geometry": square,
            "sources": [{"dataset": "OpenStreetMap", "record_id": "w100@1"}],
            "heightMeters": 12.0,
        }]
        part_records = [{
            "id": "arch-part",
            "buildingId": "a185e8da-ec77-4bbb-bb7e-55b882691d51",
            "geometry": square,
            "sources": [{"dataset": "OpenStreetMap", "record_id": "w200@2", "update_time": "2025-08-03T00:00:00Z"}],
            "heightMeters": 82.5,
            "minHeightMeters": 41.25,
            "roofHeightMeters": None,
            "roofShape": "skillion",
        }, {
            "id": "ml-only",
            "geometry": square,
            "sources": [{"dataset": "Microsoft ML Buildings", "record_id": "ml-1"}],
        }]
        def way(object_id, tags, version):
            return {
                "type": "way",
                "id": object_id,
                "version": version,
                "timestamp": "2026-12-20T00:00:00Z",
                "tags": tags,
                "geometry": [
                    {"lon": 0.1, "lat": 0.1}, {"lon": 0.9, "lat": 0.1},
                    {"lon": 0.9, "lat": 0.9}, {"lon": 0.1, "lat": 0.9},
                    {"lon": 0.1, "lat": 0.1},
                ],
            }
        osm = [
            way(100, {"building": "yes"}, 2),
            way(101, {"building": "commercial", "name": "Unmatched Parent"}, 4),
            way(200, {"building:part": "yes", "height": "82.5", "min_height": "41.25"}, 3),
            way(201, {"building:part": "yes", "name": "Unmatched Part"}, 1),
        ]
        result = qa.summarize_source_provenance(osm, parent_records, part_records, IdentityTransformer())
        self.assertEqual(result["rawOsmBuildingObjectCount"], 2)
        self.assertEqual(result["rawOsmBuildingPartObjectCount"], 2)
        self.assertEqual([x["objectKey"] for x in result["osmParentObjectsMissingFromOvertureSourceRecords"]], ["way:101"])
        self.assertEqual([x["objectKey"] for x in result["osmBuildingPartsMissingFromOvertureSourceRecords"]], ["way:201"])
        self.assertEqual(result["overtureFeaturesWithoutOsmSource"][0]["featureId"], "ml-only")
        arch_part = result["gatewayArchBuildingPartSourceAudit"][0]
        self.assertEqual(arch_part["featureId"], "arch-part")
        self.assertEqual(arch_part["sources"][0]["currentOsmVersion"], 3)
        self.assertEqual(arch_part["sources"][0]["currentOsmTags"]["min_height"], "41.25")
        self.assertAlmostEqual(result["osmParentObjectsMissingFromOvertureSourceRecords"][0]["projectedGeometryEPSG26915"]["areaSquareMeters"], 0.64)
        parent_candidate = result["osmParentObjectsMissingFromOvertureSourceRecords"][0]["nearestOvertureGeometryCandidates"][0]
        self.assertEqual(parent_candidate["featureId"], "parent-feature")
        self.assertEqual(parent_candidate["intersectionOverUnion"], 0.64)
        self.assertEqual(parent_candidate["distanceMeters"], 0.0)
        self.assertEqual(parent_candidate["sourceDetails"][0]["currentOsmVersion"], 2)
        self.assertEqual(parent_candidate["sourceDetails"][0]["currentOsmTags"]["building"], "yes")
        parent_part_candidate = result["osmParentObjectsMissingFromOvertureSourceRecords"][0]["nearestOvertureBuildingPartCandidates"][0]
        self.assertEqual(parent_part_candidate["featureId"], "arch-part")
        part_candidate = result["osmBuildingPartsMissingFromOvertureSourceRecords"][0]["nearestOvertureGeometryCandidates"][0]
        self.assertEqual(part_candidate["featureId"], "arch-part")
        self.assertEqual(part_candidate["intersectionOverUnion"], 0.64)
        self.assertEqual(part_candidate["distanceMeters"], 0.0)
        part_parent_candidate = result["osmBuildingPartsMissingFromOvertureSourceRecords"][0]["nearestOvertureParentBuildingCandidates"][0]
        self.assertEqual(part_parent_candidate["featureId"], "parent-feature")

    def test_build_osm_parent_relation_query_validates_focus_way_ids(self):
        query = qa.build_osm_parent_relation_query((123, 456))
        self.assertIn("way(id:123,456)->.focusWays;", query)
        self.assertIn("rel(bw.focusWays)->.parentRelations;", query)
        with self.assertRaises(ValueError):
            qa.build_osm_parent_relation_query(())
        with self.assertRaises(ValueError):
            qa.build_osm_parent_relation_query((123, 123))
        with self.assertRaises(ValueError):
            qa.build_osm_parent_relation_query((0,))

    def test_summarize_osm_parent_relations_reports_exact_membership_and_roles(self):
        payload = {
            "osm3s": {"timestamp_osm_base": "2026-12-28T15:00:00Z"},
            "elements": [
                {
                    "type": "way", "id": 1349287640, "version": 3,
                    "timestamp": "2025-01-18T20:23:54Z",
                    "tags": {"building": "residential", "building:levels": "2"},
                },
                {
                    "type": "relation", "id": 900, "version": 2,
                    "timestamp": "2025-02-26T05:37:17Z",
                    "tags": {"type": "building", "building": "yes", "name": "Tower Complex"},
                    "members": [
                        {"type": "way", "ref": 1349287640, "role": "outline"},
                        {"type": "way", "ref": 313319770, "role": "part"},
                    ],
                },
                {
                    "type": "relation", "id": 901, "version": 1,
                    "timestamp": "2024-11-02T02:55:19Z",
                    "tags": {"type": "building", "name": "Hilton"},
                    "members": [
                        {"type": "way", "ref": 481119267, "role": "part"},
                        {"type": "way", "ref": 108704211, "role": "outline"},
                    ],
                },
            ],
        }
        result = qa.summarize_osm_parent_relations(payload, "https://overpass.test/api", (1349287640, 313319770, 481119267))
        self.assertTrue(result["querySucceeded"])
        self.assertEqual(result["relationCount"], 2)
        self.assertEqual(result["osmTimestamp"], "2026-12-28T15:00:00Z")
        self.assertEqual(result["focusWaysReturned"]["1349287640"]["tags"]["building"], "residential")
        self.assertEqual(result["focusWayParentRelations"]["1349287640"][0]["relationId"], 900)
        self.assertEqual(result["focusWayParentRelations"]["1349287640"][0]["memberRole"], "outline")
        self.assertEqual(result["focusWayParentRelations"]["313319770"][0]["memberRole"], "part")
        self.assertEqual(result["focusWayParentRelations"]["481119267"][0]["relationId"], 901)
        self.assertEqual(result["parentRelations"][0]["tags"]["type"], "building")

    def test_parse_osm_api_relation_xml_preserves_members_and_roles(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
          <relation id="900" version="2" timestamp="2025-02-26T05:37:17Z">
            <member type="way" ref="1349287640" role="outline"/>
            <member type="way" ref="313319770" role="part"/>
            <tag k="type" v="building"/>
            <tag k="name" v="Tower Complex"/>
          </relation>
        </osm>"""
        result = qa.parse_osm_api_relation_xml(xml)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], 900)
        self.assertEqual(result[0]["tags"]["type"], "building")
        self.assertEqual(result[0]["members"][0]["role"], "outline")
        self.assertEqual(result[0]["members"][1]["role"], "part")

    def test_query_osm_api_parent_relations_uses_live_way_membership(self):
        xml_by_way = {
            123: """<osm><relation id="900" version="2" timestamp="2025-02-26T05:37:17Z">
              <member type="way" ref="123" role="outline"/>
              <member type="way" ref="456" role="part"/>
              <tag k="type" v="building"/>
            </relation></osm>""",
            456: """<osm><relation id="900" version="2" timestamp="2025-02-26T05:37:17Z">
              <member type="way" ref="123" role="outline"/>
              <member type="way" ref="456" role="part"/>
              <tag k="type" v="building"/>
            </relation></osm>""",
        }
        with patch.object(qa, "fetch_osm_way_relations", side_effect=lambda way_id: xml_by_way[way_id]), patch.object(qa.time, "sleep"):
            result = qa.query_osm_api_parent_relations((123, 456), [
                {"type": "way", "id": 123, "version": 1, "timestamp": "2025-01-01T00:00:00Z", "tags": {"building": "yes"}},
                {"type": "way", "id": 456, "version": 1, "timestamp": "2025-01-01T00:00:00Z", "tags": {"building:part": "yes"}},
            ])
        self.assertTrue(result["querySucceeded"])
        self.assertEqual(result["queryMethod"], "osm_api")
        self.assertEqual(result["relationCount"], 1)
        self.assertEqual(result["focusWayParentRelations"]["123"][0]["memberRole"], "outline")
        self.assertEqual(result["focusWayParentRelations"]["456"][0]["memberRole"], "part")

    def test_query_osm_parent_relations_falls_back_to_overpass_after_api_failure(self):
        payload = {
            "osm3s": {"timestamp_osm_base": "2026-12-28T15:00:00Z"},
            "elements": [
                {"type": "way", "id": 123, "version": 1, "timestamp": "2025-01-01T00:00:00Z", "tags": {"building": "yes"}},
                {"type": "relation", "id": 901, "version": 1, "timestamp": "2025-01-01T00:00:00Z",
                 "tags": {"type": "building"}, "members": [{"type": "way", "ref": 123, "role": "outline"}]},
            ],
        }
        with patch.object(qa, "query_osm_api_parent_relations", return_value={"querySucceeded": False, "apiErrors": [{"wayId": 123, "error": "API unavailable"}]}), patch.object(qa, "fetch_overpass", return_value=(payload, "https://overpass.test/api")):
            result = qa.query_osm_parent_relations((123,))
        self.assertTrue(result["querySucceeded"])
        self.assertEqual(result["queryMethod"], "overpass_fallback")
        self.assertEqual(result["focusWayParentRelations"]["123"][0]["memberRole"], "outline")

    def test_query_osm_parent_relations_fails_closed_with_diagnostic(self):
        with patch.object(qa, "query_osm_api_parent_relations", return_value={"querySucceeded": False, "apiErrors": [{"wayId": 123, "error": "OSM API unavailable"}]}), patch.object(qa, "fetch_overpass", side_effect=RuntimeError("Overpass unavailable")):
            result = qa.query_osm_parent_relations((123,))
        self.assertFalse(result["querySucceeded"])
        self.assertEqual(result["focusWayIds"], [123])
        self.assertIn("Overpass unavailable", result["overpassError"])
        self.assertEqual(result["focusWayParentRelations"]["123"], [])

    def test_project_uses_shapely_transform_with_xy_callback(self):
        class FakeTransformer:
            def transform(self, x, y):
                return x + 1000, y + 2000

        projected = qa._project(box(0, 0, 2, 3), FakeTransformer())
        self.assertEqual(projected.bounds, (1000.0, 2000.0, 1002.0, 2003.0))

    def test_build_source_layers_uses_decoded_overture_geometry(self):
        class IdentityTransformer:
            def transform(self, x, y):
                return x, y

        records = [{
            "id": "feature-1",
            "geometry": box(10, 10, 20, 20),
            "sources": [{"dataset": "OpenStreetMap", "record_id": "w123@1"}],
        }]
        osm, overture, summary = qa._build_source_layers(
            [], records, IdentityTransformer(), box(0, 0, 100, 100)
        )
        self.assertEqual(osm, [])
        self.assertEqual(len(overture), 1)
        self.assertEqual(overture[0][0], "feature-1")
        self.assertAlmostEqual(overture[0][1].area, 100.0)
        self.assertEqual(summary["overtureBuildingsInQuery"], 1)
        self.assertEqual(summary["overtureBuildingsWithoutOsmSourceInQuery"], 0)

    def test_world_file_loads_north_up_transform(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "sample.jgw"
            path.write_text("0.15\n0\n0\n-0.15\n100.075\n200.075\n", encoding="ascii")
            world = qa.load_world_file(path)
        self.assertEqual(world, (0.15, 0.0, 0.0, -0.15, 100.075, 200.075))

    def test_world_to_pixel_uses_pixel_center_convention(self):
        world = (1.0, 0.0, 0.0, -1.0, 0.5, 99.5)
        self.assertEqual(qa.world_to_pixel(0.5, 99.5, world), (0.0, 0.0))
        self.assertEqual(qa.world_to_pixel(10.5, 89.5, world), (10.0, 10.0))

    def test_world_file_rejects_rotated_or_wrong_axis_transform(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "rotated.jgw"
            path.write_text("1\n0.1\n0\n-1\n0.5\n99.5\n", encoding="ascii")
            with self.assertRaises(ValueError):
                qa.load_world_file(path)

    def test_draw_geometry_clips_and_draws_polygon_outline(self):
        image = Image.new("RGB", (100, 100), (0, 0, 0))
        draw = ImageDraw.Draw(image)
        world = (1.0, 0.0, 0.0, -1.0, 0.5, 99.5)
        rendered = qa.draw_geometry(
            draw, box(10, 10, 20, 20), box(0, 0, 100, 100),
            world, (0, 255, 0), 2, image.size
        )
        self.assertTrue(rendered)
        self.assertNotEqual(image.getpixel((10, 80)), (0, 0, 0))
        self.assertEqual(image.getpixel((50, 50)), (0, 0, 0))

    def test_draw_geometry_ignores_outside_sample(self):
        image = Image.new("RGB", (100, 100), (0, 0, 0))
        draw = ImageDraw.Draw(image)
        world = (1.0, 0.0, 0.0, -1.0, 0.5, 99.5)
        rendered = qa.draw_geometry(
            draw, box(110, 110, 120, 120), box(0, 0, 100, 100),
            world, (0, 255, 0), 2, image.size
        )
        self.assertFalse(rendered)

    def test_sample_loader_verifies_image_checksum_and_world_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            image_path = root / "sample.jpg"
            world_path = root / "sample.jgw"
            report_path = root / "sample.json"
            Image.new("RGB", (100, 100), (1, 2, 3)).save(image_path, format="JPEG")
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            world_values = [1.0, 0.0, 0.0, -1.0, 0.5, 99.5]
            world_path.write_text("\n".join(map(str, world_values)) + "\n", encoding="ascii")
            report = {
                "provider": "MSDIS Missouri Statewide Aerial Imagery Collection",
                "sampleName": "test",
                "export": {
                    "image": {
                        "sha256": digest,
                        "georeferencing": {
                            "spatialReference": "EPSG:26915",
                            "pixelSizeMeters": {"x": 1.0, "y": 1.0},
                            "worldFileValues": world_values,
                        },
                    }
                },
                "coordinateTransformation": {
                    "imageBbox": {
                        "crs": "EPSG:26915",
                        "xmin": 0, "ymin": 0, "xmax": 100, "ymax": 100,
                    }
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            sample = qa._load_sample(report_path, image_path, world_path)
            self.assertEqual(sample["name"], "test")
            self.assertAlmostEqual(sample["bounds"].area, 10000.0)
            report["export"]["image"]["sha256"] = "0" * 64
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaises(ValueError):
                qa._load_sample(report_path, image_path, world_path)

    def test_overlay_render_writes_checksum_report(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            image_path = root / "source.jpg"
            output_path = root / "overlay.jpg"
            Image.new("RGB", (512, 512), (20, 20, 20)).save(image_path, format="JPEG")
            sample = {
                "imagePath": image_path,
                "world": (1.0, 0.0, 0.0, -1.0, 0.5, 99.5),
                "bounds": box(0, 0, 100, 100),
                "name": "test",
            }
            rendered = qa.render_overlay(
                sample,
                [("way:1", box(10, 10, 20, 20))],
                [("feature-1", box(10, 10, 20, 20), {"way:1"})],
                output_path,
                4.0,
            )
            self.assertTrue(output_path.exists())
            self.assertEqual(rendered["osmGeometryCountDrawn"], 1)
            self.assertEqual(rendered["overtureGeometryCountDrawn"], 1)
            self.assertEqual(rendered["sha256"], hashlib.sha256(output_path.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
