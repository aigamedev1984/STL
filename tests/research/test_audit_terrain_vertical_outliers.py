import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.research.audit_terrain_vertical_outliers import audit_vertical_outliers


class _IdentityTransformer:
    description = "test identity transform"
    accuracy = 0.0

    @staticmethod
    def transform(x, y):
        return x, y


class TerrainVerticalOutlierContextTests(unittest.TestCase):
    def _fixture(self, root: Path):
        osm = root / "osm"
        osm.mkdir()
        features = [
            {
                "id": "way/123",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[100.0, 100.0], [105.0, 105.0]],
                },
                "properties": {
                    "source_object_id": 123,
                    "tags": {"railway": "rail", "tunnel": "yes"},
                },
            },
            {
                "id": "way/456",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[1000.0, 1000.0], [1005.0, 1005.0]],
                },
                "properties": {"tags": {"highway": "service"}},
            },
        ]
        feature_bytes = gzip.compress(
            ("\n".join(json.dumps(item) for item in features) + "\n").encode(),
            mtime=0,
        )
        relation_bytes = gzip.compress(b"", mtime=0)
        (osm / "features.geojsonl.gz").write_bytes(feature_bytes)
        (osm / "relations.geojsonl.gz").write_bytes(relation_bytes)
        manifest = {
            "source": {"snapshot": "test"},
            "assets": {
                "features": {"compressed_sha256": hashlib.sha256(feature_bytes).hexdigest()},
                "relations": {"compressed_sha256": hashlib.sha256(relation_bytes).hexdigest()},
            },
        }
        (osm / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        vertical = root / "vertical.json"
        vertical.write_text(json.dumps({
            "vertical_overlap_comparison_source_minus_preview": {
                "largest_land_residual_outliers": [
                    {
                        "local_east_m": 100.0,
                        "local_north_m": 100.0,
                        "residual_source_minus_preview_m": -10.0,
                    }
                ]
            }
        }), encoding="utf-8")
        header = root / "header.json"
        header.write_text(json.dumps({
            "preview_frame": {"anchor_easting": 0.0, "anchor_northing": 0.0}
        }), encoding="utf-8")
        return osm, vertical, header

    def test_reports_nearby_railway_and_tunnel_context(self):
        with tempfile.TemporaryDirectory() as directory:
            osm, vertical, header = self._fixture(Path(directory))
            with patch(
                "scripts.research.audit_terrain_vertical_outliers.build_transform",
                return_value=_IdentityTransformer(),
            ) as build:
                report = audit_vertical_outliers(osm, Path(directory), vertical, header)

        build.assert_called_once_with("OGC:CRS84", grid_dir=str(Path(directory)))
        self.assertEqual(len(report["windows"]), 1)
        window = report["windows"][0]
        self.assertEqual(window["nearby_feature_count"], 1)
        self.assertEqual(window["features"][0]["feature_id"], "way/123")
        self.assertEqual(window["features"][0]["tags"]["railway"], "rail")
        self.assertEqual(window["features"][0]["tags"]["tunnel"], "yes")

    def test_rejects_osm_asset_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            osm, vertical, header = self._fixture(Path(directory))
            (osm / "features.geojsonl.gz").write_bytes(b"corrupt")
            with patch(
                "scripts.research.audit_terrain_vertical_outliers.build_transform",
                return_value=_IdentityTransformer(),
            ):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    audit_vertical_outliers(osm, Path(directory), vertical, header)


if __name__ == "__main__":
    unittest.main()
