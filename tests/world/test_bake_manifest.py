from __future__ import annotations
import copy, hashlib, tempfile, unittest
from pathlib import Path
from scripts.world.validate_bake_manifest import BakeManifestError, build_id_for_inputs, validate_bake_manifest

def sample_manifest():
    payload=b"baked-payload"
    inputs={
        "pipeline_version":"stl-bake-0.1.0",
        "world_schema_version":"1.0.0",
        "world_dataset_sha256":"1"*64,
        "local_origin":{"status":"resolved","anchor":"Gateway Arch ground-level midpoint","horizontal_crs":"EPSG:6344",
                        "vertical_crs":"EPSG:5703","projected_easting_northing_m":[743000.0,4276000.0],
                        "elevation_m":130.0,"evidence":["survey:origin-control-report"]},
        "source_snapshots":[{"source_id":"overture-buildings","release":"2026-12-16.0","license":"ODbL-1.0","sha256":"2"*64}],
        "coordinate_operations":[{"source_crs":"EPSG:4326","target_crs":"EPSG:6344","operation":"NAD83(2011) to WGS 84 (1) + UTM zone 15N",
                                  "operation_accuracy_m":2.0,"pyproj_version":"3.8.0","proj_version":"9.5.1",
                                  "vertical_operation":"none; source and origin both EPSG:5703"}],
        "tile_manifest":{"path":"tiles/manifest.json","sha256":"3"*64,"schema_version":"1.0.0"},
        "spatial_index":{"path":"tiles/spatial-index.json","sha256":"4"*64,"schema_version":"1.0.0"},
        "bake_settings":{"tile_size_m":256,"geometry_lod":"source","payload_profile":"benchmark-baseline"}
    }
    return {"type":"STLBakeManifest","schema_version":"1.0.0","build_inputs":inputs,
            "build_id":build_id_for_inputs(inputs),
            "outputs":[{"path":"tiles/0_0.bin","sha256":hashlib.sha256(payload).hexdigest(),"byte_count":len(payload)}]}

class BakeManifestTests(unittest.TestCase):
    def test_accepts_reproducible_manifest(self):
        report=validate_bake_manifest(sample_manifest())
        self.assertEqual(report["output_count"],1)
        self.assertEqual(report["total_output_bytes"],len(b"baked-payload"))
    def test_build_id_is_order_independent_for_json_objects(self):
        self.assertEqual(build_id_for_inputs({"b":2,"a":1}),build_id_for_inputs({"a":1,"b":2}))
    def test_rejects_build_input_change_without_new_build_id(self):
        data=sample_manifest(); data["build_inputs"]["bake_settings"]["tile_size_m"]=512
        with self.assertRaisesRegex(BakeManifestError,"does not match"): validate_bake_manifest(data)
    def test_rejects_unresolved_origin(self):
        data=sample_manifest(); data["build_inputs"]["local_origin"]["status"]="unresolved"
        data["build_id"]=build_id_for_inputs(data["build_inputs"])
        with self.assertRaisesRegex(BakeManifestError,"resolved evidence-backed"): validate_bake_manifest(data)
    def test_rejects_missing_origin_evidence(self):
        data=sample_manifest(); data["build_inputs"]["local_origin"]["evidence"]=[]
        data["build_id"]=build_id_for_inputs(data["build_inputs"])
        with self.assertRaisesRegex(BakeManifestError,"evidence"): validate_bake_manifest(data)
    def test_rejects_ballpark_operation(self):
        data=sample_manifest(); data["build_inputs"]["coordinate_operations"][0]["operation"]="Ballpark geographic offset"
        data["build_id"]=build_id_for_inputs(data["build_inputs"])
        with self.assertRaisesRegex(BakeManifestError,"ballpark"): validate_bake_manifest(data)
    def test_rejects_unsorted_or_duplicate_sources(self):
        data=sample_manifest(); data["build_inputs"]["source_snapshots"].append(copy.deepcopy(data["build_inputs"]["source_snapshots"][0]))
        data["build_id"]=build_id_for_inputs(data["build_inputs"])
        with self.assertRaisesRegex(BakeManifestError,"unique source_id"): validate_bake_manifest(data)
    def test_rejects_unsafe_output_path(self):
        data=sample_manifest(); data["outputs"][0]["path"]="../escape.bin"
        with self.assertRaisesRegex(BakeManifestError,"traversal"): validate_bake_manifest(data)
    def test_verifies_output_hash_and_size(self):
        data=sample_manifest()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); p=root/"tiles/0_0.bin"; p.parent.mkdir(parents=True); p.write_bytes(b"baked-payload")
            validate_bake_manifest(data,output_root=root)
            p.write_bytes(b"tampered")
            with self.assertRaisesRegex(BakeManifestError,"does not match"): validate_bake_manifest(data,output_root=root)
    def test_rejects_nonfinite_settings(self):
        data=sample_manifest(); data["build_inputs"]["bake_settings"]["invalid"]=float("nan")
        with self.assertRaisesRegex(BakeManifestError,"canonical JSON"): validate_bake_manifest(data)

if __name__=="__main__": unittest.main()
