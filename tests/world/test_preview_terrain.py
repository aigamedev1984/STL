import gzip
import importlib.util
import json
import unittest

try:
    import numpy as np
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin
    from scripts.world.build_preview_terrain import build_products, bilinear_sample, TerrainPreviewError
    from scripts.world.validate_map_assets import bounded_gzip_decompress, validate_terrain_header, ValidationError as MapValidationError
    TERRAIN_DEPENDENCIES_AVAILABLE = True
except ImportError:
    TERRAIN_DEPENDENCIES_AVAILABLE = False


@unittest.skipUnless(
    TERRAIN_DEPENDENCIES_AVAILABLE,
    "NumPy and Rasterio are required for terrain preview tests",
)
class TerrainPreviewPipelineTests(unittest.TestCase):
    def test_bilinear_anchor_sample(self):
        array=np.array([[10,20],[30,40]],dtype=np.float64)
        transform=from_origin(0,2,1,1)
        self.assertAlmostEqual(bilinear_sample(array,transform,1,1),25)
    def test_builds_deterministic_relative_grid_and_gzip(self):
        array=np.array([[100,101,102],[99,100,101],[98,99,100]],dtype=np.float32)
        with MemoryFile() as memory:
            with memory.open(driver="GTiff",height=3,width=3,count=1,dtype="float32",
                crs="EPSG:6344",transform=from_origin(100,200,4,4)) as dataset:
                dataset.write(array,1)
            tiff=memory.read()
        bounds={"xmin":100,"ymin":188,"xmax":112,"ymax":200}
        header,compressed=build_products(tiff,bounds,106,194,3,3)
        decoded=gzip.decompress(compressed)
        values=np.frombuffer(decoded,dtype="<f4").reshape(3,3)
        self.assertEqual(header["type"],"STLPreviewTerrainGrid")
        self.assertEqual(header["schema_version"],"0.2.0")
        self.assertEqual(header["vertical_base"],"relative_to_game_coordinate_datum_elevation")
        header["data_file"]="terrain-preview.bin.gz"
        self.assertEqual(validate_terrain_header(header,"terrain-preview.bin.gz")["row_order"],"north_to_south")
        self.assertEqual(header["grid_registration"],"pixel_center")
        self.assertEqual(header["origin_reference"],"centre_of_sample_at_row_0_column_0")
        self.assertEqual(header["row_order"],"north_to_south")
        self.assertEqual(header["column_order"],"west_to_east")
        self.assertEqual(header["array_order"],"C_row_major")
        self.assertIn("row 0 is northmost",header["data_encoding"])
        self.assertAlmostEqual(header["anchor_elevation_metres"],100)
        self.assertAlmostEqual(header["origin_east"],-4)
        self.assertAlmostEqual(header["origin_north"],4)
        self.assertAlmostEqual(header["column_step_east_m"],4)
        self.assertAlmostEqual(header["row_step_north_m"],-4)
        self.assertAlmostEqual(float(values[1,1]),0)
        self.assertAlmostEqual(float(values[0,0]),0.0)
        self.assertAlmostEqual(float(values[0,2]),2.0)
        self.assertAlmostEqual(float(values[2,0]),-2.0)
        self.assertEqual(header["data_bytes"],36)
        invalid=dict(header); invalid["row_order"]="south_to_north"
        with self.assertRaisesRegex(MapValidationError,"orientation"):
            validate_terrain_header(invalid,"terrain-preview.bin.gz")
        invalid=dict(header); invalid["origin_reference"]="corner_of_pixel"
        with self.assertRaisesRegex(MapValidationError,"centre of row 0"):
            validate_terrain_header(invalid,"terrain-preview.bin.gz")
        invalid=dict(header); invalid["preview_frame"]=dict(header["preview_frame"],survey_control=True)
        with self.assertRaisesRegex(MapValidationError,"not survey control"):
            validate_terrain_header(invalid,"terrain-preview.bin.gz")
        self.assertEqual(header["data_gzip_sha256"],__import__("hashlib").sha256(compressed).hexdigest())
    def test_map_asset_validator_bounds_gzip_decompression(self):
        compressed=gzip.compress(b"x"*1024,compresslevel=9,mtime=0)
        with self.assertRaisesRegex(MapValidationError,"decompression limit"):
            bounded_gzip_decompress(compressed,32,"fixture")

    def test_rejects_nodata_and_wrong_crs(self):
        array=np.array([[1,2],[3,-9999]],dtype=np.float32)
        def tiff(crs,nodata):
            with MemoryFile() as memory:
                with memory.open(driver="GTiff",height=2,width=2,count=1,dtype="float32",
                    crs=crs,transform=from_origin(100,200,4,4),nodata=nodata) as dataset:
                    dataset.write(array,1)
                return memory.read()
        bounds={"xmin":100,"ymin":192,"xmax":108,"ymax":200}
        header,compressed=build_products(tiff("EPSG:6344",-9999),bounds,102,198,2,2)
        values=np.frombuffer(gzip.decompress(compressed),dtype="<f4").reshape(2,2)
        self.assertEqual(header["no_data_count"],1)
        self.assertTrue(np.isnan(values[1,1]))
        self.assertAlmostEqual(float(values[0,0]),0)
        clean=np.ones((2,2),dtype=np.float32)
        with MemoryFile() as memory:
            with memory.open(driver="GTiff",height=2,width=2,count=1,dtype="float32",
                crs="EPSG:26915",transform=from_origin(100,200,4,4)) as dataset: dataset.write(clean,1)
            wrong=memory.read()
        with self.assertRaisesRegex(TerrainPreviewError,"CRS"):
            build_products(wrong,bounds,104,196,2,2)
if __name__=="__main__": unittest.main()
