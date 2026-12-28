from __future__ import annotations
import unittest

try:
    from scripts.world.geometry_clipping import (
        GeometryClipError, clip_geometry_to_tile, validate_fragment_partition,
    )
    CLIP_AVAILABLE = True
except ImportError:
    CLIP_AVAILABLE = False


@unittest.skipUnless(CLIP_AVAILABLE, "install requirements-research-overture.txt for Shapely clipping tests")
class GeometryClippingTests(unittest.TestCase):
    def test_polygon_clips_to_adjacent_tiles_and_preserves_interpolated_z(self):
        polygon = {"type":"Polygon","coordinates":[[[0,0,10],[10,0,20],[10,10,30],[0,10,40],[0,0,10]]]}
        left = clip_geometry_to_tile(polygon,[0,0,5,10])
        right = clip_geometry_to_tile(polygon,[5,0,10,10])
        self.assertIsNotNone(left)
        self.assertIsNotNone(right)
        self.assertTrue(any(abs(x-5)<1e-9 and abs(z-15)<1e-9 for x,y,z in left["coordinates"][0]))
        self.assertTrue(any(abs(x-5)<1e-9 and abs(z-35)<1e-9 for x,y,z in left["coordinates"][0]))
        result=validate_fragment_partition(polygon,[left,right])
        self.assertEqual(result["coverage_error"],0.0)

    def test_line_clipping_interpolates_z_at_tile_seam(self):
        line={"type":"LineString","coordinates":[[0,0,10],[10,0,30]]}
        left=clip_geometry_to_tile(line,[0,-1,5,1])
        right=clip_geometry_to_tile(line,[5,-1,10,1])
        self.assertEqual(tuple(left["coordinates"][-1]),(5.0,0.0,20.0))
        self.assertEqual(tuple(right["coordinates"][0]),(5.0,0.0,20.0))
        self.assertEqual(validate_fragment_partition(line,[left,right])["coverage_error"],0.0)

    def test_boundary_only_contacts_are_not_fragments(self):
        polygon={"type":"Polygon","coordinates":[[[0,0,0],[5,0,0],[5,5,0],[0,5,0],[0,0,0]]]}
        self.assertIsNone(clip_geometry_to_tile(polygon,[5,0,10,5]))

    def test_rejects_fragment_gaps(self):
        polygon={"type":"Polygon","coordinates":[[[0,0,0],[10,0,0],[10,10,0],[0,10,0],[0,0,0]]]}
        left=clip_geometry_to_tile(polygon,[0,0,5,10])
        with self.assertRaisesRegex(GeometryClipError,"does not reconstruct"):
            validate_fragment_partition(polygon,[left])

    def test_rejects_overlapping_fragments(self):
        polygon={"type":"Polygon","coordinates":[[[0,0,0],[10,0,0],[10,10,0],[0,10,0],[0,0,0]]]}
        left=clip_geometry_to_tile(polygon,[0,0,7,10])
        overlap=clip_geometry_to_tile(polygon,[3,0,10,10])
        with self.assertRaisesRegex(GeometryClipError,"overlap"):
            validate_fragment_partition(polygon,[left,overlap])

    def test_rejects_non_3d_geometry(self):
        line={"type":"LineString","coordinates":[[0,0],[10,0]]}
        with self.assertRaises(GeometryClipError):
            clip_geometry_to_tile(line,[0,-1,5,1])

    def test_rejects_invalid_tile_bounds(self):
        line={"type":"LineString","coordinates":[[0,0,0],[10,0,10]]}
        with self.assertRaises(GeometryClipError):
            clip_geometry_to_tile(line,[5,0,0,1])

if __name__=="__main__":
    unittest.main()
