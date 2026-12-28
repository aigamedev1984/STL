import unittest

from scripts.research.inspect_usgs_lidar_resources import (
    DirectoryLinkParser,
    aoi_bbox_from_report,
    bbox_intersects,
    extract_geographic_bbox,
    epsg_codes_from_wkt,
    extract_metadata_details,
    extract_s3_prefix,
    geometry_bbox,
    resolve_vpc_url,
)


class UsgsResourceInventoryTests(unittest.TestCase):
    def test_extracts_s3_prefix(self):
        link = "https://prd-tnm.s3.amazonaws.com/index.html?prefix=StagedProducts%2FElevation%2Fmetadata%2FMO_StLouis_2017"
        self.assertEqual(
            extract_s3_prefix(link),
            "StagedProducts/Elevation/metadata/MO_StLouis_2017",
        )

    def test_extracts_fgdc_geographic_bbox(self):
        xml = b"""<?xml version="1.0"?>
        <metadata><idinfo><spdom><bounding>
        <westbc>-90.20</westbc><eastbc>-90.17</eastbc>
        <northbc>38.64</northbc><southbc>38.61</southbc>
        </bounding></spdom></idinfo></metadata>"""
        self.assertEqual(
            extract_geographic_bbox(xml),
            {"west": -90.20, "east": -90.17, "north": 38.64, "south": 38.61},
        )

    def test_extracts_metadata_field_names_and_horizontal_datum(self):
        xml = b"<metadata><spref><horizdn>NAD83(2011)</horizdn></spref><eainfo><detailed><attr><attrlabl>Tile_ID</attrlabl></attr></detailed></eainfo></metadata>"
        details = extract_metadata_details(xml)
        self.assertEqual(details["spatialReferenceMetadata"]["horizdn"], "NAD83(2011)")
        self.assertEqual(details["attributeLabels"], ["Tile_ID"])

    def test_extracts_access_and_use_constraints_from_fgdc_metadata(self):
        xml = b"""<metadata>
        <idinfo>
          <citation><citeinfo><title>2017 LiDAR</title><origin>Survey Provider</origin><pubdate>2017</pubdate></citeinfo></citation>
          <descript><abstract>Elevation data.</abstract><purpose>Mapping.</purpose></descript>
        </idinfo>
        <accconst>None</accconst>
        <useconst>Public domain; attribution recommended.</useconst>
        <distinfo><distliab>No warranty.</distliab></distinfo>
        <metainfo><metstdn>FGDC CSDGM</metstdn><metstdv>FGDC-STD-001-1998</metstdv></metainfo>
        </metadata>"""
        details = extract_metadata_details(xml)
        access = details["accessAndUseMetadata"]
        self.assertEqual(access["accessConstraints"], ["None"])
        self.assertEqual(access["useConstraints"], ["Public domain; attribution recommended."])
        self.assertEqual(access["distributionLiability"], ["No warranty."])
        self.assertEqual(access["metadataStandardName"], ["FGDC CSDGM"])

    def test_extracts_bbox_from_nested_geojson_geometry(self):
        geometry = {
            "type": "Polygon",
            "coordinates": [[
                [-90.2, 38.6, 100],
                [-90.1, 38.6, 100],
                [-90.1, 38.7, 150],
                [-90.2, 38.7, 150],
                [-90.2, 38.6, 100],
            ]],
        }
        self.assertEqual(
            geometry_bbox(geometry),
            {"west": -90.2, "south": 38.6, "east": -90.1, "north": 38.7},
        )

    def test_extracts_epsg_codes_from_compound_wkt(self):
        wkt = 'COMPD_CS["local",PROJCS["NAD83(2011)",AUTHORITY["EPSG","6344"]],VERT_CS["NAVD88",AUTHORITY["EPSG","5703"]]]'
        self.assertEqual(epsg_codes_from_wkt(wkt), ["5703", "6344"])

    def test_rejects_incomplete_bbox(self):
        xml = b"<metadata><westbc>-90.2</westbc><eastbc>-90.1</eastbc></metadata>"
        self.assertIsNone(extract_geographic_bbox(xml))

    def test_bbox_intersection(self):
        aoi = {"west": -90.196, "south": 38.615, "east": -90.1735, "north": 38.634}
        touching = {"west": -90.2, "south": 38.62, "east": -90.19, "north": 38.63}
        outside = {"west": -90.4, "south": 38.62, "east": -90.3, "north": 38.63}
        self.assertTrue(bbox_intersects(aoi, touching))
        self.assertFalse(bbox_intersects(aoi, outside))

    def test_aoi_bbox_from_preflight_report(self):
        report = {
            "aoi": {
                "geometry": {
                    "coordinates": [[
                        [-90.2, 38.6],
                        [-90.1, 38.6],
                        [-90.1, 38.7],
                        [-90.2, 38.7],
                        [-90.2, 38.6],
                    ]]
                }
            }
        }
        self.assertEqual(
            aoi_bbox_from_report(report),
            {"west": -90.2, "south": 38.6, "east": -90.1, "north": 38.7},
        )

    def test_directory_link_parser_collects_file_links(self):
        parser = DirectoryLinkParser()
        parser.feed('<html><a href="tile-a.laz">tile-a</a><a href="../">parent</a></html>')
        self.assertEqual(parser.links, ["tile-a.laz", "../"])

    def test_resolves_vpc_from_directory_listing(self):
        url, source = resolve_vpc_url(
            "https://example.gov/project",
            "workunit",
            [{"name": "workunit.vpc", "url": "https://example.gov/project/workunit.vpc"}],
        )
        self.assertEqual(url, "https://example.gov/project/workunit.vpc")
        self.assertEqual(source, "directory listing")

    def test_falls_back_to_observed_workunit_vpc_filename(self):
        url, source = resolve_vpc_url(
            "https://example.gov/project",
            "workunit",
            [],
        )
        self.assertEqual(url, "https://example.gov/project/workunit.vpc")
        self.assertEqual(source, "observed work-unit filename fallback")

    def test_requires_workunit_for_vpc_fallback(self):
        self.assertEqual(resolve_vpc_url("https://example.gov/project", None, []), (None, None))


if __name__ == "__main__":
    unittest.main()
