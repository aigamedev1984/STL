import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import from_origin

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "run_whu_building_segmentation.py"
SPEC = importlib.util.spec_from_file_location("run_whu_building_segmentation", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class WhuSegmentationResearchTests(unittest.TestCase):
    def test_georeferences_and_resamples_the_missouri_aerial_chip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "aerial.png"
            audit = root / "audit.json"
            output = root / "aerial.tif"
            Image.new("RGB", (32, 32), (120, 130, 140)).save(image)
            audit.write_text(json.dumps({
                "query": {"longitude": -90.2944, "latitude": 38.6163},
                "imagery": {"halfWidthMeters": 100},
            }))
            metadata = MODULE.create_projected_geotiff(image, audit, output, resolution_m=1.0)
            with rasterio.open(output) as dataset:
                self.assertEqual(dataset.crs.to_epsg(), 26915)
                self.assertEqual(dataset.count, 3)
                self.assertAlmostEqual(dataset.transform.a, 1.0, places=6)
                self.assertAlmostEqual(abs(dataset.transform.e), 1.0, places=6)
                self.assertGreater(dataset.width, 190)
                self.assertLess(dataset.width, 210)
                self.assertGreater(dataset.height, 190)
                self.assertLess(dataset.height, 210)
            self.assertEqual(metadata["resolution_m"], 1.0)
            self.assertEqual(metadata["crs"], "EPSG:26915")

    def test_vectorizes_building_mask_and_attaches_mean_probability(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mask_path = root / "mask.tif"
            probability_path = root / "probability.tif"
            output = root / "candidates.geojson"
            transform = from_origin(500000, 4270000, 1, 1)
            mask = np.zeros((20, 20), dtype=np.uint8)
            mask[5:10, 6:12] = 1
            with rasterio.open(
                mask_path, "w", driver="GTiff", width=20, height=20,
                count=1, dtype="uint8", crs="EPSG:26915", transform=transform,
            ) as dataset:
                dataset.write(mask, 1)
            probabilities = np.zeros((2, 20, 20), dtype=np.float32)
            probabilities[0] = 0.1
            probabilities[1] = 0.9
            with rasterio.open(
                probability_path, "w", driver="GTiff", width=20, height=20,
                count=2, dtype="float32", crs="EPSG:26915", transform=transform,
            ) as dataset:
                dataset.write(probabilities)
            summary = MODULE.vectorize_predictions(mask_path, probability_path, output, min_area_m2=10)
            collection = json.loads(output.read_text())
            self.assertEqual(summary["feature_count"], 1)
            self.assertEqual(len(collection["features"]), 1)
            feature = collection["features"][0]
            self.assertAlmostEqual(feature["properties"]["area_m2"], 30.0)
            self.assertAlmostEqual(feature["properties"]["mean_building_probability"], 0.9, places=5)
            self.assertEqual(feature["properties"]["status"], "research-candidate-not-approved-runtime-geometry")


if __name__ == "__main__":
    unittest.main()
