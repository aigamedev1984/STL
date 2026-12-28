from __future__ import annotations
import copy, hashlib, tempfile, unittest
from pathlib import Path
from scripts.world.validate_tile_manifest import GRID_ID, TileManifestError, feature_id_set_sha256, tile_bounds, tile_identifier, tile_index, validate_manifest

def sample_manifest():
    ids=["osm:way:10","osm:way:20","osm:way:30"]; size=256.0
    anchors={ids[0]:(10.0,20.0),ids[1]:(256.0,20.0),ids[2]:(-0.001,-0.001)}
    owners={fid:tile_identifier(GRID_ID,*tile_index(*point,size)) for fid,point in anchors.items()}
    tiles=[]
    for tid in sorted(set(owners.values())):
        _,x,y=tid.split("/"); ix,iy=int(x),int(y)
        members=sorted(fid for fid,owner in owners.items() if owner==tid)
        tiles.append({"tile_id":tid,"tile_x":ix,"tile_y":iy,"bounds_project_m":tile_bounds(ix,iy,size),
                      "payload":f"tiles/{ix}_{iy}.bin","payload_sha256":hashlib.sha256(b"payload").hexdigest(),"owned_feature_ids":members})
    features=[{"id":fid,"kind":"building","ownership_anchor_project_m":list(anchors[fid]),"anchor_method":"point_on_surface",
               "anchor_method_version":"1.0.0","owner_tile_id":owners[fid]} for fid in ids]
    return {"type":"STLTileManifest","schema_version":"1.0.0","world_schema_version":"1.0.0","coordinate_reference":"EPSG:6344","linear_unit":"metre",
            "source_snapshot":{"snapshot_id":"overture-2026-12-16.0-arch-aoi","release":"2026-12-16.0","feature_count":len(ids),"feature_id_sha256":feature_id_set_sha256(ids)},
            "grid":{"grid_id":GRID_ID,"origin_project_m":[0,0],"tile_size_m":size,"boundary_rule":"min_inclusive_max_exclusive"},
            "feature_catalog":features,"tiles":tiles}

class TileManifestTests(unittest.TestCase):
    def test_accepts_exact_once_deterministic_ownership(self):
        r=validate_manifest(sample_manifest()); self.assertEqual(r["feature_count"],3); self.assertEqual(r["owned_feature_count"],3)
    def test_boundary_and_negative_index_rules(self):
        self.assertEqual(tile_index(255.999,255.999,256),(0,0)); self.assertEqual(tile_index(256,256,256),(1,1)); self.assertEqual(tile_index(-0.001,-0.001,256),(-1,-1))
    def test_feature_hash_is_order_independent(self):
        self.assertEqual(feature_id_set_sha256(["b","a"]),feature_id_set_sha256(["a","b"]))
    def test_rejects_duplicate_catalog_ids(self):
        d=sample_manifest(); d["feature_catalog"].append(copy.deepcopy(d["feature_catalog"][0]))
        with self.assertRaisesRegex(TileManifestError,"duplicate feature catalog id"): validate_manifest(d)
    def test_rejects_duplicate_tile_ownership(self):
        d=sample_manifest(); a,b=d["tiles"][:2]; b["owned_feature_ids"].append(a["owned_feature_ids"][0]); b["owned_feature_ids"].sort()
        with self.assertRaisesRegex(TileManifestError,"more than one tile"): validate_manifest(d)
    def test_rejects_missing_owner(self):
        d=sample_manifest(); d["tiles"][0]["owned_feature_ids"].pop()
        if not d["tiles"][0]["owned_feature_ids"]: d["tiles"].pop(0)
        with self.assertRaises(TileManifestError): validate_manifest(d)
    def test_rejects_wrong_owner_assignment(self):
        d=sample_manifest(); d["feature_catalog"][0]["owner_tile_id"]="epsg6344-global-v1/999/999"
        with self.assertRaisesRegex(TileManifestError,"does not match"): validate_manifest(d)
    def test_rejects_noncanonical_bounds(self):
        d=sample_manifest(); d["tiles"][0]["bounds_project_m"][2]+=1
        with self.assertRaisesRegex(TileManifestError,"does not match"): validate_manifest(d)
    def test_rejects_snapshot_hash_mismatch(self):
        d=sample_manifest(); d["source_snapshot"]["feature_id_sha256"]="0"*64
        with self.assertRaisesRegex(TileManifestError,"canonical feature ID set"): validate_manifest(d)
    def test_rejects_unsafe_payload_paths(self):
        d=sample_manifest(); d["tiles"][0]["payload"]="../outside.bin"
        with self.assertRaisesRegex(TileManifestError,"traversal"): validate_manifest(d)
    def test_verifies_payload_checksum(self):
        d=sample_manifest()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for tile in d["tiles"]:
                payload=root/tile["payload"]; payload.parent.mkdir(parents=True,exist_ok=True); payload.write_bytes(b"payload")
            validate_manifest(d,payload_root=root)
            p=root/d["tiles"][0]["payload"]; p.write_bytes(b"modified")
            with self.assertRaisesRegex(TileManifestError,"does not match file bytes"): validate_manifest(d,payload_root=root)

if __name__=="__main__": unittest.main()
