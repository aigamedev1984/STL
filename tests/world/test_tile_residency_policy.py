from __future__ import annotations
import unittest
from scripts.world.tile_spatial_index import build_tile_spatial_index
from scripts.world.tile_residency_policy import TileResidencyPolicyError, plan_tile_residency


def index():
    grid="g"; size=10
    tiles=[]
    for x,y in ((0,0),(1,0),(2,0),(0,1),(1,1)):
        tiles.append({"tile_id":f"g/{x}/{y}","tile_x":x,"tile_y":y,
            "bounds_project_m":[x*size,y*size,(x+1)*size,(y+1)*size]})
    return build_tile_spatial_index({"type":"STLTileManifest","grid":{"grid_id":grid,"tile_size_m":size},"tiles":tiles})


class TileResidencyPolicyTests(unittest.TestCase):
    def test_selects_by_distance_with_stable_tie_break(self):
        plan=plan_tile_residency(index(),focus_east_m=10,focus_north_m=5,radius_m=10,max_resident_tiles=3)
        self.assertEqual(plan["desired_tile_ids"],["g/0/0","g/1/0","g/0/1"])
        self.assertEqual(plan["load_tile_ids"],sorted(plan["desired_tile_ids"]))

    def test_importance_breaks_distance_ties(self):
        plan=plan_tile_residency(index(),focus_east_m=10,focus_north_m=5,radius_m=10,max_resident_tiles=2,
            importance={"g/0/0":5})
        self.assertEqual(plan["desired_tile_ids"][0],"g/0/0")

    def test_pinned_tiles_are_mandatory_and_not_evicted(self):
        plan=plan_tile_residency(index(),focus_east_m=25,focus_north_m=15,radius_m=0,max_resident_tiles=2,
            resident_tile_ids=["g/0/0","g/2/0"],pinned_tile_ids=["g/0/0"])
        self.assertIn("g/0/0",plan["desired_tile_ids"])
        self.assertNotIn("g/0/0",plan["evict_tile_ids"])
        self.assertIn("g/2/0",plan["evict_tile_ids"])

    def test_rejects_pinned_over_budget(self):
        with self.assertRaises(TileResidencyPolicyError):
            plan_tile_residency(index(),focus_east_m=0,focus_north_m=0,radius_m=0,max_resident_tiles=1,
                pinned_tile_ids=["g/0/0","g/1/0"])

    def test_rejects_unknown_resident_tile(self):
        with self.assertRaises(TileResidencyPolicyError):
            plan_tile_residency(index(),focus_east_m=0,focus_north_m=0,radius_m=1,max_resident_tiles=2,
                resident_tile_ids=["missing"])

    def test_rejects_invalid_budget_and_nonfinite_focus(self):
        with self.assertRaises(TileResidencyPolicyError):
            plan_tile_residency(index(),focus_east_m=float("nan"),focus_north_m=0,radius_m=1,max_resident_tiles=2)
        with self.assertRaises(TileResidencyPolicyError):
            plan_tile_residency(index(),focus_east_m=0,focus_north_m=0,radius_m=1,max_resident_tiles=0)


if __name__=="__main__": unittest.main()
