import json
import struct
import unittest
from pathlib import Path

from scripts.research.inspect_laz_header import (
    epsg_codes_from_wkt,
    parse_las_header,
    select_all_tiles,
    select_arch_tile,
    tile_validation_passed,
)


class LazHeaderInspectionTests(unittest.TestCase):
    def make_las_14_header(self):
        wkt = b'COMPD_CS["NAD83(2011) + NAVD88",PROJCS["NAD83(2011)",AUTHORITY["EPSG","6344"]],VERT_CS["NAVD88",AUTHORITY["EPSG","5703"]]]'
        header_size = 375
        vlr_size = 54 + len(wkt)
        data = bytearray(header_size + vlr_size)
        data[0:4] = b"LASF"
        struct.pack_into("<H", data, 6, 0x10)
        data[24] = 1
        data[25] = 4
        struct.pack_into("<H", data, 94, header_size)
        struct.pack_into("<I", data, 96, header_size + vlr_size)
        struct.pack_into("<I", data, 100, 1)
        data[104] = 6 | 0x80
        struct.pack_into("<H", data, 105, 30)
        struct.pack_into("<I", data, 107, 0)
        for offset, value in zip((131, 139, 147), (0.001, 0.001, 0.001)):
            struct.pack_into("<d", data, offset, value)
        for offset, value in zip((155, 163, 171), (0.0, 0.0, 0.0)):
            struct.pack_into("<d", data, offset, value)
        for offset, value in zip((179, 187, 195, 203, 211, 219), (745818.9, 744885.0, 4280246.0, 4278746.0, 327.9, 115.1)):
            struct.pack_into("<d", data, offset, value)
        struct.pack_into("<Q", data, 227, 0)
        struct.pack_into("<I", data, 235, 0)
        struct.pack_into("<Q", data, 247, 1234)

        offset = header_size
        data[offset : offset + 2] = b"\x00\x00"
        user_id = b"LASF_Projection".ljust(16, b"\x00")
        data[offset + 2 : offset + 18] = user_id
        struct.pack_into("<H", data, offset + 18, 2112)
        struct.pack_into("<H", data, offset + 20, len(wkt))
        data[offset + 22 : offset + 54] = b"WKT CRS".ljust(32, b"\x00")
        data[offset + 54 : offset + 54 + len(wkt)] = wkt
        return bytes(data)

    def test_parses_las_14_compressed_header_and_wkt_vlr(self):
        header = parse_las_header(self.make_las_14_header())
        self.assertEqual(header["version"], "1.4")
        self.assertEqual(header["pointFormat"], 6)
        self.assertTrue(header["compressed"])
        self.assertEqual(header["pointCount"], 1234)
        self.assertTrue(header["globalEncodingWktFlag"])
        self.assertEqual(epsg_codes_from_wkt(header["wkt"]), ["5703", "6344"])
        wkt2 = 'PROJCRS["NAD83(2011)",ID["EPSG",6344]] VERTCRS["NAVD88",ID["EPSG",5703]]'
        self.assertEqual(epsg_codes_from_wkt(wkt2), ["5703", "6344"])

    def test_selects_arch_tile_from_versioned_vpc_snapshot(self):
        root = Path(__file__).resolve().parents[2]
        snapshot = json.loads(
            (root / "research/results/usgs-2017-arch-aoi-vpc-inventory.json").read_text(encoding="utf-8")
        )
        tile, reference = select_arch_tile(
            snapshot,
            root / "research/aois/arch-downtown-preflight.geojson",
        )
        self.assertTrue(tile["id"].endswith("_7448_4278"))
        self.assertAlmostEqual(reference["longitude"], -90.184914)
        self.assertAlmostEqual(reference["latitude"], 38.624523)

    def test_selects_all_four_aoI_tiles_from_snapshot(self):
        root = Path(__file__).resolve().parents[2]
        snapshot = json.loads(
            (root / "research/results/usgs-2017-arch-aoi-vpc-inventory.json").read_text(encoding="utf-8")
        )
        tiles = select_all_tiles(snapshot)
        self.assertEqual(len(tiles), 4)
        self.assertEqual(
            [tile["id"].rsplit("_", 2)[-2:] for tile in tiles],
            [["7433", "4277"], ["7433", "4278"], ["7448", "4277"], ["7448", "4278"]],
        )

    def test_tile_validation_requires_all_source_checks(self):
        validation = {
            "lasSignatureValid": True,
            "compressedLas": True,
            "headerRangeHonored": True,
            "fileSizeMatchesVPC": True,
            "pointCountMatchesVPC": True,
            "projectedBoundsMatchVPCWithin5cm": True,
            "horizontalEPSG6344InHeaderWkt": True,
            "verticalEPSG5703InHeaderWkt": True,
        }
        self.assertTrue(tile_validation_passed({"validation": validation}))
        validation["pointCountMatchesVPC"] = False
        self.assertFalse(tile_validation_passed({"validation": validation}))

    def test_rejects_non_las_signature(self):
        with self.assertRaises(ValueError):
            parse_las_header(b"NOPE" + bytes(400))


if __name__ == "__main__":
    unittest.main()
