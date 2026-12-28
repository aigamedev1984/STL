from __future__ import annotations
import hashlib, json, tempfile, unittest
from pathlib import Path
try:
    from scripts.world.bake_world_tiles import bake_world_dataset, geometry_anchor
    from scripts.world.validate_tile_manifest import validate_manifest
    from scripts.world.validate_bake_manifest import validate_bake_manifest
    BAKE_DEPENDENCIES_AVAILABLE = True
except ImportError:
    BAKE_DEPENDENCIES_AVAILABLE = False


def source_snapshots():
    return [{"source_id":"fixture-source","release":"fixture-1","license":"CC0-1.0","sha256":"a"*64}]

def coordinate_operations():
    return [{"source_crs":"EPSG:6344","target_crs":"EPSG:6344","operation":"Identity transform EPSG:6344",
             "operation_accuracy_m":0.0,"pyproj_version":"3.8.0","proj_version":"9.5.1",
             "vertical_operation":"none; source and origin vertical CRS match"}]

def sample_dataset():
    origin={"status":"resolved","anchor":"Gateway Arch ground-level midpoint",
            "projected_easting_northing_m":[743000.0,4276000.0],"elevation_m":130.0,
            "horizontal_crs":"EPSG:6344","vertical_crs":"EPSG:5703","evidence":["survey:arch-control-report"]}
    provenance=[{"provider":"test-fixture","dataset":"fixture","source_id":"fixture:1","license":"CC0-1.0"}]
    return {"type":"STLWorldDataset","schema_version":"1.0.0",
            "coordinate_reference":{"horizontal":"EPSG:6344","linear_unit":"metre","axis_order":["east","north","up"]},
            "local_origin":origin,
            "features":[
                {"id":"building:1","kind":"building","geometry":{"type":"Polygon","coordinates":[[[10,10,5],[30,10,5],[30,30,5],[10,30,5],[10,10,5]]]},
                 "provenance":provenance,"height":{"metres":5,"method":"authoritative_source","method_version":"1","confidence":"high","review_state":"accepted"}},
                {"id":"road:1","kind":"road","geometry":{"type":"LineString","coordinates":[[160,20,0],[180,20,0]]},"provenance":provenance},
                {"id":"landmark:1","kind":"landmark","geometry":{"type":"Point","coordinates":[-1,-1,0]},"provenance":provenance}
            ]}

@unittest.skipUnless(BAKE_DEPENDENCIES_AVAILABLE, "install requirements-research-overture.txt for geometry-baker tests")
class WorldTileBakerTests(unittest.TestCase):
    def test_anchor_methods_are_geometry_appropriate(self):
        _,_,polygon_method=geometry_anchor({"type":"Polygon","coordinates":[[[0,0],[10,0],[10,10],[0,10],[0,0]]]})
        _,_,line_method=geometry_anchor({"type":"LineString","coordinates":[[0,0],[10,0]]})
        _,_,point_method=geometry_anchor({"type":"Point","coordinates":[2,3]})
        self.assertEqual(polygon_method,"point_on_surface")
        self.assertEqual(line_method,"length_midpoint")
        self.assertEqual(point_method,"point_representative")

    def test_bake_is_deterministic_and_manifest_validates(self):
        data=sample_dataset()
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            a=bake_world_dataset(data,snapshot_id="fixture-v1",release="fixture-1",tile_size_m=256,output_dir=Path(first),source_snapshots=source_snapshots(),coordinate_operations=coordinate_operations())
            b=bake_world_dataset(data,snapshot_id="fixture-v1",release="fixture-1",tile_size_m=256,output_dir=Path(second),source_snapshots=source_snapshots(),coordinate_operations=coordinate_operations())
            self.assertEqual(a,b)
            for relative in ["tile-manifest.json","bake-manifest.json","bake-report.json","tiles/2902_16703.json","tiles/2903_16703.json","tiles/2902_16718.json"]:
                pa,pb=Path(first)/relative,Path(second)/relative
                if pa.exists() or pb.exists():
                    self.assertEqual(pa.read_bytes(),pb.read_bytes())
            manifest=json.loads((Path(first)/"tile-manifest.json").read_text())
            self.assertEqual(validate_manifest(manifest,payload_root=Path(first))["feature_count"],3)
            bake=json.loads((Path(first)/"bake-manifest.json").read_text())
            result=validate_bake_manifest(bake,output_root=Path(first))
            self.assertEqual(result["output_count"],len(manifest["tiles"])*5+2)
            self.assertEqual(a["build_id"],b["build_id"])

    def test_all_features_have_one_owner_even_when_geometry_crosses_tile_edge(self):
        with tempfile.TemporaryDirectory() as directory:
            bake_world_dataset(sample_dataset(),snapshot_id="fixture-v1",release="fixture-1",tile_size_m=256,output_dir=Path(directory),source_snapshots=source_snapshots(),coordinate_operations=coordinate_operations())
            manifest=json.loads((Path(directory)/"tile-manifest.json").read_text())
            self.assertEqual(sum(len(tile["owned_feature_ids"]) for tile in manifest["tiles"]),3)
            road=next(f for f in manifest["feature_catalog"] if f["id"]=="road:1")
            self.assertEqual(road["anchor_method"],"length_midpoint")

    def test_cross_tile_feature_has_one_owner_and_two_geometry_fragments(self):
        with tempfile.TemporaryDirectory() as directory:
            report=bake_world_dataset(sample_dataset(),snapshot_id="fixture-v1",release="fixture-1",tile_size_m=256,
                output_dir=Path(directory),source_snapshots=source_snapshots(),coordinate_operations=coordinate_operations())
            manifest=json.loads((Path(directory)/"tile-manifest.json").read_text())
            self.assertEqual(report["feature_count"],3)
            road=next(f for f in manifest["feature_catalog"] if f["id"]=="road:1")
            road_tiles=[tile for tile in manifest["tiles"] if "road:1" in tile["fragment_feature_ids"]]
            self.assertEqual(len(road_tiles),2)
            self.assertEqual(sum("road:1" in tile["owned_feature_ids"] for tile in manifest["tiles"]),1)
            self.assertEqual(road["owner_tile_id"],next(tile["tile_id"] for tile in road_tiles if "road:1" in tile["owned_feature_ids"]))
            for tile in road_tiles:
                payload=json.loads((Path(directory)/tile["payload"]).read_text())
                self.assertEqual(payload["schema_version"],"1.2.0")
                self.assertEqual(len([f for f in payload["fragments"] if f["feature_id"]=="road:1"]),1)
            self.assertEqual(sum(1 for tile in road_tiles if "road:1" not in tile["owned_feature_ids"]),1)

    def test_multipoint_components_are_partitioned_by_half_open_tile_ownership(self):
        data=sample_dataset()
        data["features"].append({"id":"poi:multi","kind":"landmark",
            "geometry":{"type":"MultiPoint","coordinates":[[160,40,1],[180,40,2]]},
            "provenance":[{"provider":"test-fixture","dataset":"fixture","source_id":"fixture:multi","license":"CC0-1.0"}]})
        with tempfile.TemporaryDirectory() as directory:
            bake_world_dataset(data,snapshot_id="fixture-v1",release="fixture-1",tile_size_m=256,
                output_dir=Path(directory),source_snapshots=source_snapshots(),coordinate_operations=coordinate_operations())
            manifest=json.loads((Path(directory)/"tile-manifest.json").read_text())
            point_tiles=[tile for tile in manifest["tiles"] if "poi:multi" in tile["fragment_feature_ids"]]
            self.assertEqual(len(point_tiles),2)
            self.assertEqual(sum("poi:multi" in tile["owned_feature_ids"] for tile in manifest["tiles"]),1)

    def test_bake_emits_independent_checksummed_lod_resources(self):
        with tempfile.TemporaryDirectory() as directory:
            report=bake_world_dataset(sample_dataset(),snapshot_id="fixture-v1",release="fixture-1",tile_size_m=256,
                output_dir=Path(directory),source_snapshots=source_snapshots(),coordinate_operations=coordinate_operations())
            manifest=json.loads((Path(directory)/"tile-manifest.json").read_text())
            self.assertEqual(len(report["payload_metrics"]["lod_resources"]),len(manifest["tiles"])*4)
            self.assertGreater(report["payload_metrics"]["lod_resource_total_raw_bytes"],0)
            self.assertGreater(report["payload_metrics"]["lod_resource_total_gzip_bytes"],0)
            comparison=report["payload_metrics"]["lod_packaging_comparison"]
            self.assertEqual(comparison["legacy_tile_count"],len(manifest["tiles"]))
            self.assertEqual(len(comparison["base_plus_selected_lod"]),4)
            self.assertGreater(comparison["legacy_monolithic_all_lods"]["raw_bytes"],0)
            self.assertEqual(comparison["split_all_lods"]["raw_bytes"],report["payload_metrics"]["combined_resource_total_raw_bytes"])
            self.assertEqual(comparison["split_all_lods"]["gzip_bytes"],report["payload_metrics"]["combined_resource_total_gzip_bytes"])
            for item in comparison["base_plus_selected_lod"]:
                self.assertEqual(item["legacy_all_lods_raw_bytes"],comparison["legacy_monolithic_all_lods"]["raw_bytes"])
                self.assertGreater(item["base_plus_selected_lod_raw_bytes"],0)
            for tile in manifest["tiles"]:
                payload=json.loads((Path(directory)/tile["payload"]).read_text())
                self.assertEqual(payload["schema_version"],"1.2.0")
                self.assertEqual(set(payload["lod_resources"]),{"lod0","lod1","lod2","lod3"})
                for fragment in payload["fragments"]:
                    self.assertNotIn("lod_geometries",fragment)
                for lod_id,descriptor in payload["lod_resources"].items():
                    resource=json.loads((Path(directory)/descriptor["path"]).read_text())
                    self.assertEqual(resource["type"],"STLTileLODResource")
                    self.assertEqual(resource["lod_id"],lod_id)
                    self.assertEqual(resource["tile_id"],tile["tile_id"])
                    self.assertEqual(len(resource["fragments"]),len(payload["fragments"]))
                    self.assertEqual(hashlib.sha256((Path(directory)/descriptor["path"]).read_bytes()).hexdigest(),descriptor["sha256"])
    def test_rejects_unresolved_origin_before_writing(self):
        data=sample_dataset(); data["local_origin"]["status"]="unresolved"
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(Exception):
                bake_world_dataset(data,snapshot_id="fixture-v1",release="fixture-1",tile_size_m=256,output_dir=Path(directory))
            self.assertEqual(list(Path(directory).iterdir()),[])

    def test_rejects_invalid_geometry(self):
        data=sample_dataset(); data["features"][0]["geometry"]["coordinates"]=[[[0,0,0],[1,1,1]]]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(Exception):
                bake_world_dataset(data,snapshot_id="fixture-v1",release="fixture-1",tile_size_m=256,output_dir=Path(directory))

if __name__=="__main__": unittest.main()
