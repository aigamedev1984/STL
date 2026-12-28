from __future__ import annotations
import json, tempfile, unittest
from pathlib import Path
from scripts.research.benchmark_tile_packages import compare_reports, inspect_manifest

class TilePackageBenchmarkTests(unittest.TestCase):
    def package(self, root: Path, candidate="custom-index") -> Path:
        (root / "tiles").mkdir()
        (root / "tiles/a.glb").write_bytes(b"glTF-sample-a" * 10)
        (root / "tiles/b.glb").write_bytes(b"glTF-sample-b" * 7)
        data={"schema_version":1,"candidate":candidate,"source_snapshot_sha256":"a"*64,
          "expected_feature_ids":["f1","f2","f3"],
          "tiles":[{"id":"a","bounds":[0,0,0,10,10,10],"content":"tiles/a.glb","feature_ids":["f1","f2"]},
                   {"id":"b","bounds":[10,0,0,20,10,10],"content":"tiles/b.glb","feature_ids":["f3"]}],
          "scenarios":[{"id":"west","bounds":[1,1,1,9,9,9]},
                       {"id":"cross-boundary","bounds":[9,1,1,11,9,9]}]}
        path=root/"benchmark-manifest.json"
        path.write_text(json.dumps(data),encoding="utf-8")
        return path
    def test_sizes_and_camera_request_estimates(self):
        with tempfile.TemporaryDirectory() as tmp:
            report=inspect_manifest(self.package(Path(tmp)))
        self.assertEqual(report["tile_count"],2)
        self.assertEqual(report["feature_count"],3)
        self.assertEqual(report["scenarios"][0]["estimated_requests"],1)
        self.assertEqual(report["scenarios"][1]["estimated_requests"],2)
        self.assertGreater(report["total_raw_bytes"],report["total_gzip_bytes"])
    def test_rejects_missing_feature(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=self.package(Path(tmp)); data=json.loads(path.read_text())
            data["tiles"][1]["feature_ids"]=[]; path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,"feature conservation"): inspect_manifest(path)
    def test_rejects_duplicate_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=self.package(Path(tmp)); data=json.loads(path.read_text())
            data["tiles"][1]["feature_ids"]=["f2","f3"]; path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,"multiple tiles"): inspect_manifest(path)
    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=self.package(Path(tmp)); data=json.loads(path.read_text())
            data["tiles"][0]["content"]="../outside.glb"; path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,"unsafe"): inspect_manifest(path)
    def test_compare_rejects_different_source(self):
        a={"source_snapshot_sha256":"a","feature_count":1,"candidate":"a","scenarios":[]}
        b={"source_snapshot_sha256":"b","feature_count":1,"candidate":"b","scenarios":[]}
        with self.assertRaisesRegex(ValueError,"different source snapshots"): compare_reports(a,b)
    def test_compare_rejects_different_feature_ids_with_same_count(self):
        a={"source_snapshot_sha256":"a","feature_count":1,"feature_id_sha256":"x","candidate":"ogc-3d-tiles","scenarios":[]}
        b={"source_snapshot_sha256":"a","feature_count":1,"feature_id_sha256":"y","candidate":"custom-index","scenarios":[]}
        with self.assertRaisesRegex(ValueError,"different feature ID sets"): compare_reports(a,b)
    def test_compare_rejects_different_scenario_bounds(self):
        a={"source_snapshot_sha256":"a","feature_count":1,"feature_id_sha256":"x","candidate":"ogc-3d-tiles","scenarios":[{"id":"x","bounds":[0,0,0,1,1,1]}]}
        b={"source_snapshot_sha256":"a","feature_count":1,"feature_id_sha256":"x","candidate":"custom-index","scenarios":[{"id":"x","bounds":[0,0,0,2,2,2]}]}
        with self.assertRaisesRegex(ValueError,"different scenario bounds"): compare_reports(a,b)
    def test_compare_rejects_different_scenarios(self):
        a={"source_snapshot_sha256":"a","feature_count":1,"candidate":"a","scenarios":[{"id":"x"}]}
        b={"source_snapshot_sha256":"a","feature_count":1,"candidate":"b","scenarios":[{"id":"y"}]}
        with self.assertRaisesRegex(ValueError,"different scenario IDs"): compare_reports(a,b)

if __name__ == "__main__": unittest.main()
