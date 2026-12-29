from __future__ import annotations
import json
import unittest

try:
    from scripts.world.geometry_lod import DEFAULT_LOD_LEVELS, GeometryLODError, generate_geometry_lods
    AVAILABLE=True
except ImportError:
    AVAILABLE=False


@unittest.skipUnless(AVAILABLE,"install requirements-research-overture.txt for geometry LOD tests")
class GeometryLODTests(unittest.TestCase):
    def test_whole_feature_lods_are_deterministic_and_error_bounded(self):
        line={"type":"LineString","coordinates":[[0,0,0],[1,0,1],[2,0.1,2],[3,0,3],[4,0,4],[5,0,5]]}
        first=generate_geometry_lods(line)
        second=generate_geometry_lods(line)
        self.assertEqual(json.dumps(first,sort_keys=True),json.dumps(second,sort_keys=True))
        self.assertEqual([item["lod_id"] for item in first],["lod0","lod1","lod2","lod3"])
        self.assertEqual([item["tolerance_m"] for item in first],[0.0,0.1,0.25,0.5])
        self.assertLessEqual(max(item["tolerance_m"] for item in first),0.5)
        for item in first:
            self.assertLessEqual(item["hausdorff_distance_m"],item["tolerance_m"]+1e-9)
            self.assertEqual(item["geometry"]["type"],"LineString")
            self.assertEqual(len(item["geometry"]["coordinates"][0]),3)

    def test_polygon_topology_and_z_are_preserved(self):
        polygon={"type":"Polygon","coordinates":[[[0,0,10],[1,0,11],[2,0,12],[2,2,14],[1,2,13],[0,2,12],[0,0,10]]]}
        result=generate_geometry_lods(polygon)
        for lod in result:
            self.assertEqual(lod["geometry"]["type"],"Polygon")
            self.assertTrue(all(len(point)==3 for point in lod["geometry"]["coordinates"][0]))

    def test_points_are_not_moved_by_simplification(self):
        point={"type":"Point","coordinates":[10,20,30]}
        result=generate_geometry_lods(point)
        self.assertTrue(all(tuple(item["geometry"]["coordinates"])==tuple(point["coordinates"]) for item in result))

    def test_rejects_non_monotonic_or_duplicate_levels(self):
        line={"type":"LineString","coordinates":[[0,0,0],[1,0,1]]}
        with self.assertRaises(GeometryLODError):
            generate_geometry_lods(line,({"lod_id":"a","tolerance_m":2},{"lod_id":"b","tolerance_m":1}))
        with self.assertRaises(GeometryLODError):
            generate_geometry_lods(line,({"lod_id":"a","tolerance_m":1},{"lod_id":"a","tolerance_m":2}))

    def test_rejects_invalid_tolerance(self):
        line={"type":"LineString","coordinates":[[0,0,0],[1,0,1]]}
        with self.assertRaises(GeometryLODError):
            generate_geometry_lods(line,({"lod_id":"lod0","tolerance_m":float("nan")},))

    def test_rejects_2d_source_geometry(self):
        line={"type":"LineString","coordinates":[[0,0],[1,0]]}
        with self.assertRaises(GeometryLODError):
            generate_geometry_lods(line)


if __name__=="__main__":
    unittest.main()
