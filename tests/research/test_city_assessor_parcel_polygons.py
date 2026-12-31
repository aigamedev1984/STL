import io
import unittest
import zipfile

from scripts.research.export_city_assessor_parcel_polygons import (
    ParcelPolygonExportError,
    _safe_shapefile_members,
)


class CityAssessorParcelPolygonExportTests(unittest.TestCase):
    def _archive(self, names):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name in names:
                archive.writestr(name, b"fixture")
        buffer.seek(0)
        return zipfile.ZipFile(buffer)

    def test_shapefile_components_may_be_in_one_safe_subdirectory(self):
        archive = self._archive([
            "current/prcl.shp",
            "current/prcl.shx",
            "current/prcl.dbf",
            "current/prcl.prj",
        ])
        with archive:
            members = _safe_shapefile_members(archive)
        self.assertEqual(set(members), {".shp", ".shx", ".dbf", ".prj"})
        self.assertEqual(members[".prj"], b"fixture")

    def test_shapefile_components_must_share_directory_and_stem(self):
        archive = self._archive([
            "prcl.shp",
            "prcl.shx",
            "par.dbf",
            "prcl.prj",
        ])
        with archive, self.assertRaises(ParcelPolygonExportError):
            _safe_shapefile_members(archive)

    def test_shapefile_archive_rejects_path_traversal(self):
        archive = self._archive([
            "../prcl.shp",
            "../prcl.shx",
            "../prcl.dbf",
            "../prcl.prj",
        ])
        with archive, self.assertRaises(ParcelPolygonExportError):
            _safe_shapefile_members(archive)

    def test_shapefile_archive_requires_projection_metadata(self):
        archive = self._archive(["prcl.shp", "prcl.shx", "prcl.dbf"])
        with archive, self.assertRaises(ParcelPolygonExportError):
            _safe_shapefile_members(archive)


if __name__ == "__main__":
    unittest.main()
