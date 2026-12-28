from __future__ import annotations
import hashlib, json, tempfile, unittest
from pathlib import Path

try:
    from scripts.world.validate_tile_fragments import TileFragmentError, validate_tile_fragments
    from scripts.world.geometry_lod import DEFAULT_LOD_LEVELS, generate_geometry_lods
    from scripts.world.geometry_clipping import clip_geometry_to_tile
    from scripts.world.validate_tile_manifest import feature_id_set_sha256, tile_bounds, tile_identifier
    AVAILABLE=True
except ImportError:
    AVAILABLE=False


def fixture(root: Path):
    polygon={"type":"Polygon","coordinates":[[[0,0,10],[10,0,20],[10,10,30],[0,10,40],[0,0,10]]]}
    dataset={"features":[{"id":"building:1","kind":"building","geometry":polygon,"height":{"metres":20}}]}
    tiles=[]
    catalog=[{"id":"building:1","kind":"building","ownership_anchor_project_m":[2,2],"anchor_method":"point_on_surface","anchor_method_version":"1.0.0","owner_tile_id":"epsg6344-global-v1/0/0"}]
    lod_sources={item["lod_id"]:item["geometry"] for item in generate_geometry_lods(polygon)}
    for tx in (0,1):
        tid=tile_identifier("epsg6344-global-v1",tx,0)
        fragment={"fragment_id":f"building:1@{tid}","feature_id":"building:1","owner_tile_id":"epsg6344-global-v1/0/0",
                  "geometry":{"type":"Polygon","coordinates":[([[0,0,10],[5,0,15],[5,10,35],[0,10,40],[0,0,10]] if tx==0 else [[5,0,15],[10,0,20],[10,10,30],[5,10,35],[5,0,15]])]}}
        lod_descriptors={}
        for level in DEFAULT_LOD_LEVELS:
            lod_id=level["lod_id"]
            lod_geometry=clip_geometry_to_tile(lod_sources[lod_id],[tx*5,0,(tx+1)*5,5])
            resource_fragments=[] if lod_geometry is None else [
                {"fragment_id":fragment["fragment_id"],"feature_id":"building:1","geometry":lod_geometry}
            ]
            resource={"type":"STLTileLODResource","schema_version":"1.0.0","tile_id":tid,"lod_id":lod_id,
                      "source_snapshot":{"snapshot_id":"fixture","release":"1"},
                      "fragments":resource_fragments}
            resource_path=f"lod/{tx}_0_{lod_id}.json"
            resource_file=root/resource_path; resource_file.parent.mkdir(parents=True,exist_ok=True)
            resource_raw=json.dumps(resource,sort_keys=True,separators=(",",":")).encode()
            resource_file.write_bytes(resource_raw)
            lod_descriptors[lod_id]={"path":resource_path,"sha256":hashlib.sha256(resource_raw).hexdigest(),"byte_count":len(resource_raw)}
        payload={"type":"STLTilePayload","schema_version":"1.2.0","tile_id":tid,
                 "lod_levels":[{"lod_id":level["lod_id"],"tolerance_m":level["tolerance_m"]} for level in DEFAULT_LOD_LEVELS],
                 "lod_resources":lod_descriptors,
                 "features":[{"id":"building:1","kind":"building","height":{"metres":20}}] if tx==0 else [],
                 "fragments":[fragment]}
        path=root/f"tiles/{tx}_0.json"; path.parent.mkdir(parents=True,exist_ok=True)
        raw=json.dumps(payload,sort_keys=True,separators=(",",":")).encode()
        path.write_bytes(raw)
        tiles.append({"tile_id":tid,"tile_x":tx,"tile_y":0,"bounds_project_m":tile_bounds(tx,0,5),
                      "payload":f"tiles/{tx}_0.json","payload_sha256":hashlib.sha256(raw).hexdigest(),
                      "owned_feature_ids":["building:1"] if tx==0 else [],"fragment_feature_ids":["building:1"]})
    manifest={"type":"STLTileManifest","schema_version":"1.0.0","world_schema_version":"1.0.0",
              "coordinate_reference":"EPSG:6344","linear_unit":"metre",
              "source_snapshot":{"snapshot_id":"fixture","release":"1","feature_count":1,"feature_id_sha256":feature_id_set_sha256(["building:1"])},
              "grid":{"grid_id":"epsg6344-global-v1","origin_project_m":[0,0],"tile_size_m":5,"boundary_rule":"min_inclusive_max_exclusive"},
              "feature_catalog":catalog,"tiles":tiles}
    return manifest,dataset


@unittest.skipUnless(AVAILABLE,"world fragment validator dependencies unavailable")
class TileFragmentContractTests(unittest.TestCase):
    def test_accepts_single_owner_and_two_seam_fragments(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); manifest,dataset=fixture(root)
            result=validate_tile_fragments(manifest,payload_root=root,source_dataset=dataset)
            self.assertEqual(result,{"feature_count":1,"fragment_count":2,"owner_metadata_count":1,"tile_count":2,"lod_resource_count":8})

    def test_rejects_modified_lod_resource_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); manifest,dataset=fixture(root)
            resource_path=root/manifest["tiles"][0]["payload"]
            payload=json.loads(resource_path.read_text())
            lod_file=root/payload["lod_resources"]["lod0"]["path"]
            lod_file.write_bytes(lod_file.read_bytes()+b" ")
            with self.assertRaisesRegex(TileFragmentError,"byte_count or SHA-256"):
                validate_tile_fragments(manifest,payload_root=root,source_dataset=dataset)

    def test_rejects_duplicate_owner_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); manifest,dataset=fixture(root)
            p=root/"tiles/1_0.json"; payload=json.loads(p.read_text())
            payload["features"]=[{"id":"building:1","kind":"building","height":{"metres":20}}]
            raw=json.dumps(payload,sort_keys=True,separators=(",",":")).encode(); p.write_bytes(raw)
            manifest["tiles"][1]["payload_sha256"]=hashlib.sha256(raw).hexdigest()
            with self.assertRaisesRegex(TileFragmentError,"more than one"):
                validate_tile_fragments(manifest,payload_root=root,source_dataset=dataset)

    def test_rejects_fragment_with_wrong_owner(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); manifest,dataset=fixture(root)
            p=root/"tiles/1_0.json"; payload=json.loads(p.read_text())
            payload["fragments"][0]["owner_tile_id"]=payload["tile_id"]
            raw=json.dumps(payload,sort_keys=True,separators=(",",":")).encode(); p.write_bytes(raw)
            manifest["tiles"][1]["payload_sha256"]=hashlib.sha256(raw).hexdigest()
            with self.assertRaisesRegex(TileFragmentError,"incorrect owner"):
                validate_tile_fragments(manifest,payload_root=root,source_dataset=dataset)

    def test_rejects_missing_seam_fragment(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); manifest,dataset=fixture(root)
            p=root/"tiles/1_0.json"; payload=json.loads(p.read_text()); payload["fragments"]=[]
            raw=json.dumps(payload,sort_keys=True,separators=(",",":")).encode(); p.write_bytes(raw)
            manifest["tiles"][1]["payload_sha256"]=hashlib.sha256(raw).hexdigest()
            manifest["tiles"][1]["fragment_feature_ids"]=[]
            with self.assertRaisesRegex(TileFragmentError,"references a fragment absent from its base tile"):
                validate_tile_fragments(manifest,payload_root=root,source_dataset=dataset)

    def test_rejects_geometry_in_owner_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); manifest,dataset=fixture(root)
            p=root/"tiles/0_0.json"; payload=json.loads(p.read_text())
            payload["features"][0]["geometry"]=dataset["features"][0]["geometry"]
            raw=json.dumps(payload,sort_keys=True,separators=(",",":")).encode(); p.write_bytes(raw)
            manifest["tiles"][0]["payload_sha256"]=hashlib.sha256(raw).hexdigest()
            with self.assertRaisesRegex(TileFragmentError,"must not duplicate"):
                validate_tile_fragments(manifest,payload_root=root,source_dataset=dataset)

if __name__=="__main__": unittest.main()
