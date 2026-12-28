from __future__ import annotations
import unittest
from scripts.world.tile_spatial_index import TileSpatialIndexError, build_tile_spatial_index, query_tiles, tile_at_point


def manifest():
    grid="epsg6344-global-v1"; size=10
    tiles=[]
    for x,y in ((0,0),(1,0),(0,1),(2,0)):
        tiles.append({"tile_id":f"{grid}/{x}/{y}","tile_x":x,"tile_y":y,
                      "bounds_project_m":[x*size,y*size,(x+1)*size,(y+1)*size]})
    return {"type":"STLTileManifest","grid":{"grid_id":grid,"tile_size_m":size},"tiles":tiles}


class TileSpatialIndexTests(unittest.TestCase):
    def test_builds_deterministic_neighbor_graph(self):
        first=build_tile_spatial_index(manifest()); second=build_tile_spatial_index(manifest())
        self.assertEqual(first,second)
        center=next(item for item in first["tiles"] if item["tile_id"].endswith("/0/0"))
        self.assertIn("epsg6344-global-v1/1/0",center["neighbors"])
        self.assertIn("epsg6344-global-v1/0/1",center["neighbors"])
        self.assertNotIn("epsg6344-global-v1/2/0",center["neighbors"])

    def test_queries_aabb_intersections(self):
        index=build_tile_spatial_index(manifest())
        self.assertEqual(query_tiles(index,[9,2,11,8]),["epsg6344-global-v1/0/0","epsg6344-global-v1/1/0"])
        self.assertEqual(query_tiles(index,[10,0,20,10]),["epsg6344-global-v1/1/0"])

    def test_point_lookup_uses_half_open_boundary(self):
        index=build_tile_spatial_index(manifest())
        self.assertEqual(tile_at_point(index,10,5),"epsg6344-global-v1/1/0")
        self.assertEqual(tile_at_point(index,9.999,5),"epsg6344-global-v1/0/0")
        self.assertEqual(tile_at_point(index,20,5),"epsg6344-global-v1/2/0")
        self.assertIsNone(tile_at_point(index,30,5))

    def test_rejects_duplicate_grid_coordinate(self):
        data=manifest(); data["tiles"].append(dict(data["tiles"][0]))
        with self.assertRaises(TileSpatialIndexError): build_tile_spatial_index(data)

    def test_rejects_bounds_inconsistent_with_grid(self):
        data=manifest(); data["tiles"][0]["bounds_project_m"]=[0,0,9,10]
        with self.assertRaises(TileSpatialIndexError): build_tile_spatial_index(data)

    def test_rejects_invalid_query_extent(self):
        with self.assertRaises(TileSpatialIndexError): query_tiles(build_tile_spatial_index(manifest()),[0,0,0,10])


if __name__=="__main__": unittest.main()
