import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from rasterio.transform import from_origin

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "run_usa_maskrcnn_buildings.py"
SPEC = importlib.util.spec_from_file_location("run_usa_maskrcnn_buildings", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class UsaMaskRcnnBuildingTests(unittest.TestCase):
    def test_vectorizes_instance_masks_and_filters_low_confidence_or_non_building(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "usa-maskrcnn.geojson"
            first = np.zeros((1, 512, 512), dtype=np.float32)
            first[:, 10:30, 15:45] = 0.9
            second = np.zeros((1, 512, 512), dtype=np.float32)
            second[:, 50:70, 50:70] = 0.9
            third = np.zeros((1, 512, 512), dtype=np.float32)
            third[:, 80:100, 80:100] = 0.9
            summary = MODULE.vectorize_instance_masks(
                [first, second, third],
                [0.91, 0.99, 0.2],
                [1, 2, 1],
                from_origin(500000, 4270000, 1, 1),
                output,
                min_area_m2=12.0,
                confidence_threshold=0.5,
            )
            collection = json.loads(output.read_text())
            self.assertEqual(summary["feature_count"], 1)
            self.assertEqual(len(collection["features"]), 1)
            feature = collection["features"][0]
            self.assertAlmostEqual(feature["properties"]["area_m2"], 600.0)
            self.assertAlmostEqual(feature["properties"]["confidence"], 0.91)
            self.assertEqual(feature["properties"]["model_license"], "MIT")
            self.assertEqual(
                feature["properties"]["status"],
                "research-candidate-not-approved-runtime-geometry",
            )


if __name__ == "__main__":
    unittest.main()
