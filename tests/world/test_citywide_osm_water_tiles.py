import json
import tempfile
import unittest
from pathlib import Path

from scripts.world.compile_citywide_osm_water_tiles import (
    classify_water, compile_water_tiles, validate_water_tiles,
)

class IdentityTransformer:
    description = "identity test transform"
    accuracy = 0.0
    def transform(self, x, y, errcheck=False):
        return x, y

def feature(source_id, tags, coordinates, role="area", geometry_type="Polygon"):
    return {"type":"Feature","id":source_id+":feature","properties":{
        "source_feature_id":source_id,"geometry_role":role,"tags":tags,
    },"geometry":{"type":geometry_type,"coordinates":coordinates}}

class CitywideWaterTileTests(unittest.TestCase):
    def test_classifies_water_polygons_and_waterway_lines(self):
        self.assertEqual(classify_water({"natural":"water","water":"lake"},"area"),"lake")
        self.assertEqual(classify_water({"landuse":"reservoir"},"area"),"reservoir")
        self.assertEqual(classify_water({"waterway":"river"},"line"),"river")
        self.assertEqual(classify_water({"waterway":"stream"},"line"),"stream")
        self.assertIsNone(classify_water({"natural":"wood"},"area"))
        self.assertIsNone(classify_water({"natural":"wetland","wetland":"marsh"},"area"))
        self.assertEqual(classify_water({"leisure":"swimming_pool"},"area"),"other_water")
        self.assertEqual(classify_water({"waterway":"dock"},"area"),"other_water")
        self.assertIsNone(classify_water({"waterway":"weir"},"line"))

    def test_full_geometry_pipeline_buffers_lines_and_preserves_polygons(self):
        features=[
            feature("osm:way:1",{"natural":"water","water":"lake"},[[[10,10],[80,10],[80,80],[10,80],[10,10]]]),
            feature("osm:way:2",{"waterway":"stream"},[[100,10],[200,10]],"line","LineString"),
            feature("osm:way:3",{"waterway":"river","width":"20 m"},[[[10,10],[15,10],[15,15],[10,15],[10,10]]],"area","Polygon"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/"water"
            result=compile_water_tiles(features,output,IdentityTransformer(),0.0,0.0,"a"*64,500.0)
            validation=validate_water_tiles(output)
            self.assertEqual(result["summary"]["source_feature_count"],2)
            self.assertEqual(result["summary"]["scanned_feature_count"],3)
            self.assertEqual(result["summary"]["water_tagged_feature_count"],3)
            self.assertEqual(result["summary"]["tile_count"],1)
            self.assertEqual(validation["status"],"passed")
            payload=json.loads(__import__("gzip").decompress(next((output/"tiles").glob("*.json.gz")).read_bytes()))
            self.assertEqual({row["category"] for row in payload["features"]},{"lake","stream"})
            stream=next(row for row in payload["features"] if row["category"]=="stream")
            self.assertEqual(stream["render_width_m"],2.0)
            self.assertEqual(stream["width_source"],"cartographic_default_estimate")

    def test_output_is_deterministic(self):
        features=[feature("osm:way:9",{"natural":"water"},[[[10,10],[30,10],[30,30],[10,30],[10,10]]])]
        with tempfile.TemporaryDirectory() as directory:
            a,b=Path(directory)/"a",Path(directory)/"b"
            compile_water_tiles(features,a,IdentityTransformer(),0,0,"b"*64)
            compile_water_tiles(features,b,IdentityTransformer(),0,0,"b"*64)
            self.assertEqual((a/"manifest.json").read_bytes(),(b/"manifest.json").read_bytes())

    def test_validator_rejects_corrupt_tile(self):
        features=[feature("osm:way:6",{"water":"pond","natural":"water"},[[[10,10],[40,10],[40,40],[10,40],[10,10]]])]
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/"water"
            compile_water_tiles(features,output,IdentityTransformer(),0,0,"c"*64)
            next((output/"tiles").glob("*.json.gz")).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError,"compressed asset integrity"):
                validate_water_tiles(output)

if __name__=="__main__":
    unittest.main()
