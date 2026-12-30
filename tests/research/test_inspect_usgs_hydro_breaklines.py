import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from shapely.geometry import box

from scripts.research.inspect_usgs_hydro_breaklines import (
    BreaklineInspectionError,
    _build_review_windows,
    extract_archive,
)


class USGSHydroBreaklineTests(unittest.TestCase):
    def test_extracts_single_file_geodatabase(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "breaklines.zip"
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("source/Breaklines.gdb/a00000001.gdbtable", b"test")
            result = extract_archive(archive, root / "extracted")
            self.assertTrue(result.is_dir())
            self.assertEqual(result.name, "Breaklines.gdb")

    def test_rejects_zip_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "breaklines.zip"
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("../outside.txt", b"unsafe")
                output.writestr("source/Breaklines.gdb/a.gdbtable", b"test")
            with self.assertRaises(BreaklineInspectionError):
                extract_archive(archive, root / "extracted")
            self.assertFalse((root.parent / "outside.txt").exists())

    def test_builds_outlier_review_windows_from_vertical_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "audit.json"
            report_path.write_text(json.dumps({
                "vertical_overlap_comparison_source_minus_preview": {
                    "largest_land_residual_outliers": [
                        {"local_east_m": 200.0, "local_north_m": 200.0, "residual_source_minus_preview_m": -10.0},
                        {"local_east_m": 205.0, "local_north_m": 205.0, "residual_source_minus_preview_m": -9.0},
                        {"local_east_m": 400.0, "local_north_m": 400.0, "residual_source_minus_preview_m": -5.0},
                    ],
                },
            }), encoding="utf-8")
            region = box(0, 0, 100, 100)
            combined, windows, report_windows = _build_review_windows(region, report_path)

        self.assertEqual(len(windows), 3)
        self.assertEqual(len(report_windows), 3)
        self.assertEqual(report_windows[0]["id"], "preview_nodata_region")
        self.assertEqual(report_windows[1]["kind"], "vertical_residual_review")
        self.assertTrue(combined.covers(box(185, 185, 215, 215)))
        self.assertTrue(combined.covers(box(385, 385, 415, 415)))

    def test_rejects_multiple_geodatabases(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "breaklines.zip"
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("one.gdb/a.gdbtable", b"one")
                output.writestr("two.gdb/a.gdbtable", b"two")
            with self.assertRaises(BreaklineInspectionError):
                extract_archive(archive, root / "extracted")


if __name__ == "__main__":
    unittest.main()
