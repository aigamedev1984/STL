import json
import tempfile
import sys
from unittest.mock import patch
import unittest
from pathlib import Path
from scripts.world.build_preview_identity_registry import build,normalized_features,main

def layer(kind,features):
    return {"source":{"release":"r1"},"features":features}
def feature(fid,sources):
    return {"id":fid,"sources":sources}
class PreviewIdentityBuildTests(unittest.TestCase):
    def test_builds_canonical_and_unique_upstream_aliases(self):
        buildings=layer("building",[
            feature("b1",[{"dataset":"OpenStreetMap","record_id":"w123@4"}]),
            feature("b2",[{"dataset":"OpenStreetMap","record_id":"w456@2"}]),
            feature("b3",[]),
        ])
        roads=layer("road",[
            feature("r1",[{"provider":"osm","record_id":"w900@1"}]),
            feature("r2",[{"provider":"osm","record_id":"w900@1"}]),
            feature("r3",[{"provider":"tomtom","record_id":"tt3","license":"ODbL-1.0"}]),
        ])
        features,stats=normalized_features(buildings,roads)
        self.assertEqual(len(features),6)
        self.assertEqual(stats["unique_upstream_alias_count"],3)
        self.assertEqual(stats["ambiguous_upstream_alias_count"],1)
        self.assertEqual(features[0]["provenance"][1]["source_id"],"w123")
        self.assertFalse(any(p["source_id"]=="w900" for f in features for p in f["provenance"]))
    def test_connector_nodes_are_deduplicated_and_have_stable_bindings(self):
        buildings=layer("building",[])
        roads=layer("road",[
            {"id":"r1","sources":[],"connectors":[{"connector_id":"c1","at":0.0},{"connector_id":"c2","at":1.0}]},
            {"id":"r2","sources":[],"connectors":[{"connector_id":"c2","at":0.0},{"connector_id":"c3","at":1.0}]},
        ])
        features,stats=normalized_features(buildings,roads)
        connectors=[f for f in features if f["kind"]=="connector"]
        self.assertEqual(len(connectors),3)
        self.assertEqual(stats["connector_reference_count"],4)
        self.assertEqual({f["id"] for f in connectors},{"connector:c1","connector:c2","connector:c3"})

    def test_build_uses_prior_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); build_dir=root/"build"; build_dir.mkdir()
            b=layer("building",[feature("b1",[])])
            r=layer("road",[feature("r1",[])])
            (build_dir/"buildings-preview.json").write_text(json.dumps(b))
            (build_dir/"roads-preview.json").write_text(json.dumps(r))
            first=build(build_dir,root/"one.json","r1")
            second=build(build_dir,root/"two.json","r1",root/"one.json")
            self.assertEqual(first["entries"],second["entries"])
    def test_rejects_previous_registry_checksum_mismatch(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); build_dir=root/"build"; build_dir.mkdir()
            (build_dir/"buildings-preview.json").write_text(json.dumps(layer("building",[feature("b1",[])])))
            (build_dir/"roads-preview.json").write_text(json.dumps(layer("road",[feature("r1",[])])))
            previous=build(build_dir,root/"previous.json","r1")
            previous_path=root/"previous.json"
            with self.assertRaisesRegex(ValueError,"checksum"):
                build(build_dir,root/"next.json","r1",previous_path,"0"*64)

    def test_cli_accepts_previous_registry_checksum_argument(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); build_dir=root/"build"; build_dir.mkdir()
            (build_dir/"buildings-preview.json").write_text(json.dumps(layer("building",[feature("b1",[])])))
            (build_dir/"roads-preview.json").write_text(json.dumps(layer("road",[feature("r1",[])])))
            previous=build(build_dir,root/"previous.json","r1")
            import hashlib
            checksum=hashlib.sha256((root/"previous.json").read_bytes()).hexdigest()
            args=["build_preview_identity_registry.py","--build-dir",str(build_dir),"--previous",str(root/"previous.json"),
                  "--previous-sha256",checksum,"--output",str(root/"next.json"),"--release-id","r1"]
            with patch.object(sys,"argv",args):
                self.assertEqual(main(),0)
            self.assertTrue((root/"next.json").is_file())

    def test_rejects_mismatched_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); build_dir=root/"build"; build_dir.mkdir()
            (build_dir/"buildings-preview.json").write_text(json.dumps(layer("building",[feature("b1",[])])))
            (build_dir/"roads-preview.json").write_text(json.dumps({"source":{"release":"other"},"features":[feature("r1",[])]}))
            with self.assertRaisesRegex(ValueError,"match the requested"): build(build_dir,root/"out.json","r1")
if __name__=="__main__": unittest.main()
