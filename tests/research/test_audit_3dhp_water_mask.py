import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.research.audit_3dhp_water_mask import (
    HydrographyAuditError,
    _query_waterbodies,
    audit_3dhp_water_mask,
)


class IdentityTransformer:
    description = "identity test transform"
    accuracy = 0.0

    def transform(self, x, y, **kwargs):
        if isinstance(x, list):
            return x, y
        return x, y


class ThreeDHPWaterMaskTests(unittest.TestCase):
    def _snapshot(self, root: Path) -> Path:
        anchor_e, anchor_n = 1000.0, 2000.0
        snapshot = {
            "schema_version": "1.0.0",
            "license": "ODbL-1.0",
            "coordinate_reference": {
                "crs": "EPSG:6344-local-preview-frame",
                "anchor_easting": anchor_e,
                "anchor_northing": anchor_n,
            },
            "no_data_region_local_m": {
                "east_min": 0.0, "east_max": 100.0,
                "north_min": 0.0, "north_max": 100.0,
            },
            "water_features": [{
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[10, 10], [60, 10], [60, 60], [10, 60], [10, 10]]],
                },
            }],
        }
        path = root / "osm-mask.json"
        path.write_text(json.dumps(snapshot), encoding="utf-8")
        return path

    def test_compares_usgs_waterbody_geometry_with_osm_mask(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = self._snapshot(root)
            output = root / "audit.json"
            feature = {
                "type": "Feature",
                "properties": {
                    "OBJECTID": 7,
                    "id3dhp": "1234567",
                    "gnisidlabel": "Mississippi River",
                    "featuretype": 1,
                    "featuretypelabel": "River",
                    "workunitid": "test-workunit",
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[1010, 2010], [1060, 2010], [1060, 2060], [1010, 2060], [1010, 2010]]],
                },
            }
            with patch("scripts.research.audit_3dhp_water_mask.build_transform", return_value=(
                IdentityTransformer(),
                SimpleNamespace(operation="test operation", operation_accuracy_m=0.1, grid_manifest_sha256="a" * 64),
            )), patch("scripts.research.audit_3dhp_water_mask._query_waterbodies", return_value=[feature]):
                result = audit_3dhp_water_mask(snapshot, root, output)

            self.assertEqual(result["waterbody_feature_count_intersecting_region"], 1)
            self.assertAlmostEqual(result["comparison"]["intersection_over_union"], 1.0)
            self.assertAlmostEqual(result["comparison"]["usgs_3dhp_only_area_m2"], 0.0)
            self.assertTrue(output.is_file())

    def test_query_uses_spatial_ids_then_batches_geometry(self):
        from scripts.research import audit_3dhp_water_mask as module

        responses = [
            {"objectIds": [3, 1, 2]},
            {"features": [{"id": 1}, {"id": 2}, {"id": 3}]},
        ]
        with patch.object(module, "_request_json", side_effect=responses) as request:
            result = _query_waterbodies((-90.3, 38.5, -90.1, 38.7))
        self.assertEqual(len(result), 3)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[1].args[1]["objectIds"], "1,2,3")

    def test_rejects_invalid_snapshot_license(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = self._snapshot(root)
            data = json.loads(snapshot.read_text(encoding="utf-8"))
            data["license"] = "unknown"
            snapshot.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(HydrographyAuditError):
                audit_3dhp_water_mask(snapshot, root, root / "out.json")


if __name__ == "__main__":
    unittest.main()
