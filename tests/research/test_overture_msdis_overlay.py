import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from scripts.research import overlay_overture_on_msdis_sample as overlay


HAS_GEO_STACK = all(importlib.util.find_spec(name) is not None for name in ("PIL", "shapely", "pyproj"))


class OvertureMsdisOverlayTests(unittest.TestCase):
    def test_world_to_pixel_inverts_north_up_world_file(self):
        world_values = [1.0, 0.0, 0.0, -1.0, 100.5, 199.5]
        column, row = overlay.world_to_pixel(110.5, 189.5, world_values)
        self.assertAlmostEqual(column, 10.0)
        self.assertAlmostEqual(row, 10.0)

    @unittest.skipUnless(HAS_GEO_STACK, "overlay dependencies are installed in the isolated overlay environment")
    def test_geometry_from_payload_supports_geojson_and_wkb(self):
        from shapely.geometry import Polygon, mapping

        polygon = Polygon([(0, 0), (1, 0), (1, 1), (0, 0)])
        geojson = overlay.geometry_from_payload({"format": "geojson", "data": mapping(polygon)})
        wkb = overlay.geometry_from_payload({"format": "wkb_hex", "data": polygon.wkb_hex})
        self.assertEqual(geojson.geom_type, "Polygon")
        self.assertEqual(wkb.geom_type, "Polygon")
        self.assertAlmostEqual(wkb.area, 0.5)

    @unittest.skipUnless(HAS_GEO_STACK, "overlay dependencies are installed in the isolated overlay environment")
    def test_build_overlay_creates_georeferenced_footprint_preview(self):
        from PIL import Image
        from pyproj import Transformer
        from shapely.geometry import Polygon

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            sample_dir = root / "sample"
            sample_dir.mkdir()
            image_path = sample_dir / "sample.jpg"
            Image.new("RGB", (100, 100), (180, 180, 180)).save(image_path, quality=95)

            world_values = [1.0, 0.0, 0.0, -1.0, 500000.5, 4270099.5]
            (sample_dir / "sample.jgw").write_text(
                "".join("{:.12f}\n".format(value) for value in world_values), encoding="ascii"
            )
            from pyproj import CRS
            (sample_dir / "sample.prj").write_text(CRS.from_epsg(26915).to_wkt("WKT1_ESRI"), encoding="utf-8")

            to_wgs84 = Transformer.from_crs(26915, 4326, always_xy=True)
            projected_polygon = Polygon([
                (500020.0, 4270020.0),
                (500060.0, 4270020.0),
                (500060.0, 4270060.0),
                (500020.0, 4270060.0),
                (500020.0, 4270020.0),
            ])
            wgs84_polygon = Polygon([to_wgs84.transform(x, y) for x, y in projected_polygon.exterior.coords])

            sample = {
                "sampleName": "synthetic",
                "export": {
                    "image": {
                        "fileName": "sample.jpg",
                        "georeferencing": {"worldFile": "sample.jgw", "projectionFile": "sample.prj", "pixelSizeMeters": {"x": 1.0, "y": 1.0}},
                    },
                    "returnedMetadata": {
                        "extent": {
                            "xmin": 500000.0, "ymin": 4270000.0, "xmax": 500100.0, "ymax": 4270100.0,
                            "spatialReference": {"wkid": 26915},
                        }
                    },
                },
            }
            overture = {
                "release": "test-release",
                "schemaVersion": "test-schema",
                "aoiResults": {
                    "building": {
                        "featureCount": 1,
                        "featureAudit": [{
                            "id": "test-building",
                            "geometry": {"format": "wkb_hex", "data": wgs84_polygon.wkb_hex},
                            "heightMeters": 10.0,
                            "numFloors": 2,
                            "sources": [{"dataset": "OpenStreetMap"}],
                        }],
                    },
                    "building_part": {"featureCount": 0},
                },
            }
            overture_path = root / "overture.json"
            sample_path = sample_dir / "sample.json"
            overture_path.write_text(json.dumps(overture), encoding="utf-8")
            sample_path.write_text(json.dumps(sample), encoding="utf-8")
            output_path = sample_dir / "overlay.png"

            report = overlay.build_overlay(overture_path, sample_path, output_path)

            self.assertTrue(output_path.exists())
            self.assertEqual(report["counts"]["featuresDrawn"], 1)
            self.assertEqual(report["counts"]["lowRiseCandidatesDrawn"], 1)
            self.assertEqual(report["sourceDatasetFeatureCounts"]["OpenStreetMap"], 1)
            self.assertEqual(report["sample"]["crs"], "EPSG:26915")
            self.assertEqual(report["output"]["format"], "PNG")


if __name__ == "__main__":
    unittest.main()
