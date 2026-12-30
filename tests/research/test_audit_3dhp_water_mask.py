import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from shapely.geometry import box
from types import SimpleNamespace
from unittest.mock import patch

from scripts.research.audit_3dhp_water_mask import (
    HydrographyAuditError,
    _apply_conservative_hydro_exclusion,
    _audit_grid_overlap,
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

    def test_grid_overlap_keeps_all_3dhp_water_nodes_unfilled(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            preview = np.array([[np.nan, np.nan], [3.0, 4.0]], dtype="<f4")
            candidate = np.array([[np.nan, 5.0], [3.0, 4.0]], dtype="<f4")
            preview_raw = preview.tobytes()
            preview_gzip = gzip.compress(preview_raw, mtime=0)
            candidate_gzip = gzip.compress(candidate.tobytes(), mtime=0)
            (root / "preview.bin.gz").write_bytes(preview_gzip)
            candidate_path = root / "candidate.bin.gz"
            candidate_path.write_bytes(candidate_gzip)
            header = {
                "width": 2,
                "height": 2,
                "origin_east": 0.0,
                "origin_north": 2.0,
                "spacing_east": 1.0,
                "spacing_north": 1.0,
                "data_file": "preview.bin.gz",
                "data_gzip_sha256": hashlib.sha256(preview_gzip).hexdigest(),
                "data_sha256": hashlib.sha256(preview_raw).hexdigest(),
                "no_data_count": 2,
            }
            header_path = root / "header.json"
            header_path.write_text(json.dumps(header), encoding="utf-8")
            water = box(-0.2, 1.8, 0.2, 2.2)

            result = _audit_grid_overlap(header_path, candidate_path, water, water)

            self.assertEqual(result["original_nodata_nodes"], 2)
            self.assertEqual(result["candidate_filled_nodes"], 1)
            self.assertEqual(result["remaining_nodata_nodes"], 1)
            self.assertEqual(result["usgs_3dhp_water_polygon"]["original_nodata_nodes_inside"], 1)
            self.assertEqual(result["usgs_3dhp_water_polygon"]["candidate_filled_nodes_inside"], 0)
            self.assertEqual(result["candidate_filled_nodes_inside_any_usgs_3dhp_water"], 0)
            self.assertEqual(result["policy_result"], "passed_no_candidate_fill_overlaps_3dhp_water")

    def test_applies_3dhp_boundary_exclusion_to_candidate_grid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            preview = np.array([[np.nan, np.nan], [3.0, 4.0]], dtype="<f4")
            candidate = np.array([[np.nan, 5.0], [3.0, 4.0]], dtype="<f4")
            original_raw = preview.tobytes()
            original_gzip = gzip.compress(original_raw, mtime=0)
            candidate_gzip = gzip.compress(candidate.tobytes(), mtime=0)
            water = np.array([[1, 0], [0, 0]], dtype=np.uint8)
            water_gzip = gzip.compress(water.tobytes(), mtime=0)
            (root / "preview.bin.gz").write_bytes(original_gzip)
            candidate_path = root / "candidate.bin.gz"
            candidate_path.write_bytes(candidate_gzip)
            water_path = root / "water.bin.gz"
            water_path.write_bytes(water_gzip)
            header = {
                "width": 2,
                "height": 2,
                "origin_east": 0.0,
                "origin_north": 2.0,
                "spacing_east": 1.0,
                "spacing_north": 1.0,
                "data_file": "preview.bin.gz",
                "data_gzip_sha256": hashlib.sha256(original_gzip).hexdigest(),
                "data_sha256": hashlib.sha256(original_raw).hexdigest(),
                "no_data_count": 2,
            }
            header_path = root / "header.json"
            header_path.write_text(json.dumps(header), encoding="utf-8")
            report = {
                "candidate_grid": {"sha256": hashlib.sha256(candidate_gzip).hexdigest()},
                "water_mask_grid": {"sha256": hashlib.sha256(water_gzip).hexdigest()},
            }
            report_path = root / "water-grade.json"
            report_path.write_text(json.dumps(report), encoding="utf-8")
            osm_water = box(-0.2, 1.8, 0.2, 2.2)
            hydro_water = box(0.8, 1.8, 1.2, 2.2)

            result = _apply_conservative_hydro_exclusion(
                header_path, candidate_path, water_path, report_path, osm_water, hydro_water
            )

            corrected = np.frombuffer(gzip.decompress(candidate_path.read_bytes()), dtype="<f4").reshape((2, 2))
            combined_mask = np.frombuffer(gzip.decompress(water_path.read_bytes()), dtype=np.uint8).reshape((2, 2))
            updated_report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(result["newly_excluded_by_3dhp"], 1)
            self.assertTrue(np.isnan(corrected[0, 1]))
            self.assertEqual(updated_report["candidate_grid"]["filled_land_grid_nodes"], 0)
            self.assertEqual(updated_report["candidate_grid"]["remaining_nodata_grid_nodes"], 2)
            self.assertEqual(int(np.count_nonzero(combined_mask)), 2)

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
