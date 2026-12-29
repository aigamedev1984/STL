import gzip
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from scripts.world.benchmark_runtime_geometry import _glb, _building_mesh, _road_mesh, benchmark, validate_glb, _json

class RuntimeGeometryBenchmarkTests(unittest.TestCase):
    def test_glb_container_has_valid_header_and_aligned_chunks(self):
        record={"feature_id":"building:b1","identity_id":"stl:building:123e4567-e89b-52d3-a456-426614174000",
                "entity_type":"building","positions":[0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0,0.0],
                "indices":[0,1,2],"mode":4}
        data=_glb([record])
        self.assertEqual(data[:4],b"glTF")
        self.assertEqual(int.from_bytes(data[4:8],"little"),2)
        self.assertEqual(int.from_bytes(data[8:12],"little"),len(data))
        self.assertEqual(len(data)%4,0)
        self.assertEqual(validate_glb(data)["node_count"],1)

    def test_json_reader_supports_gzip_compressed_identity_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"identity.json.gz"
            path.write_bytes(gzip.compress(json.dumps({"release_id":"r1"}).encode(),mtime=0))
            self.assertEqual(_json(path)["release_id"],"r1")

    def test_glb_validator_rejects_corrupt_container(self):
        with self.assertRaisesRegex(ValueError,"magic/header"):
            validate_glb(b"not-a-glb")

    @unittest.skipUnless(importlib.util.find_spec("shapely"), "Shapely is required for geometry meshing tests")
    def test_building_geometry_preserves_unknown_footprint_as_outline(self):
        feature={"geometry":{"type":"Polygon","coordinates":[[[0,0],[10,0],[10,10],[0,10],[0,0]]]},"height_m":None}
        positions,indices,mode=_building_mesh(feature)
        self.assertEqual(mode,1)
        self.assertEqual(len(indices),8)
        self.assertEqual(len(positions),15)

    @unittest.skipUnless(importlib.util.find_spec("shapely"), "Shapely is required for geometry meshing tests")
    def test_building_geometry_extrudes_tagged_footprint(self):
        feature={"geometry":{"type":"Polygon","coordinates":[[[0,0],[10,0],[10,10],[0,10],[0,0]]]},"height_m":12}
        positions,indices,mode=_building_mesh(feature)
        self.assertEqual(mode,4)
        self.assertGreater(len(indices),12)
        self.assertEqual(max(positions[1::3]),12)

    @unittest.skipUnless(importlib.util.find_spec("shapely"), "Shapely is required for geometry meshing tests")
    def test_road_geometry_is_ribbon_mesh(self):
        feature={"geometry":{"type":"LineString","coordinates":[[0,0],[10,0]]},"road_class":"primary"}
        positions,indices,mode=_road_mesh(feature)
        self.assertEqual(mode,4)
        self.assertEqual(len(positions),12)
        self.assertEqual(len(indices),6)

    def test_benchmark_requires_identity_for_each_rendered_feature(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); output=root/"out"; output.mkdir()
            (output/"buildings.json").write_text(json.dumps({"type":"STLPreviewBuildingLayer","features":[{"id":"b1","geometry":{"type":"Polygon","coordinates":[[[0,0],[1,0],[1,1],[0,1],[0,0]]]},"height_m":None}]}))
            (output/"roads.json").write_text(json.dumps({"type":"STLPreviewRoadLayer","features":[]}))
            (output/"ids.json").write_text(json.dumps({"type":"STLWorldIdentityRegistry","schema_version":"1.2.0","registry_id":"stl:saint-louis","release_id":"r1","entries":[],"feature_bindings":[]}))
            (output/"map-manifest.json").write_text(json.dumps({"assets":{"buildings":{"file":"buildings.json"},"roads":{"file":"roads.json"},"identities":{"file":"ids.json"}}}))
            with self.assertRaisesRegex(ValueError,"Missing persistent identity"):
                benchmark(output,root/"benchmark")

if __name__=="__main__": unittest.main()
