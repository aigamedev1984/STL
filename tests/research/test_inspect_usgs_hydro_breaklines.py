import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.research.inspect_usgs_hydro_breaklines import (
    BreaklineInspectionError,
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
