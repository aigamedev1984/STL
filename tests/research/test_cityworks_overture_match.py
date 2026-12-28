import unittest

try:
    from shapely import transform as shapely_transform
    from shapely.geometry import Polygon, mapping
    from scripts.research.match_cityworks_overture import compare_features, esri_polygon
    SPATIAL_DEPS_AVAILABLE = True
except ImportError:
    SPATIAL_DEPS_AVAILABLE = False



def esri_ring(points):
    return [list(p) for p in points]


@unittest.skipUnless(SPATIAL_DEPS_AVAILABLE, "install requirements-research-imagery.txt for spatial matching tests")
class CityWorksOvertureMatchTests(unittest.TestCase):
    def test_esri_polygon_converts_exterior_and_hole(self):
        shell=[(0,0),(0,10),(10,10),(10,0),(0,0)]  # clockwise
        hole=[(2,2),(8,2),(8,8),(2,8),(2,2)]      # counter-clockwise
        geom=esri_polygon({"rings":[esri_ring(shell),esri_ring(hole)]})
        self.assertTrue(geom.is_valid)
        self.assertAlmostEqual(geom.area,64.0)

    def test_one_to_one_match_and_height_scale_diagnostic(self):
        city=[{"attributes":{"Boundary_T":"Existing","BLDGHEIGHT":100.0},
               "geometry":{"rings":[esri_ring([(741000,4278000),(741000,4278010),(741001,4278010),(741001,4278000),(741000,4278000)])]}}]
        # Create Overture lon/lat geometry by transforming the same projected polygon back.
        from pyproj import Transformer
        to_geo=Transformer.from_crs("EPSG:6344","EPSG:4326",always_xy=True)
        projected=Polygon([(741000,4278000),(741000,4278010),(741001,4278010),(741001,4278000),(741000,4278000)])
        geo=shapely_transform(projected,to_geo.transform,interleaved=False)
        overture=[{"geometry":mapping(geo),"properties":{"height_m":30.0}}]
        out=compare_features(city,overture)
        self.assertEqual(out["matching"]["oneToOneMatches"],1)
        self.assertEqual(out["matching"]["oneToOneCityFeaturesWithHeightCount"],1)
        self.assertEqual(out["matching"]["oneToOneOvertureFeaturesWithHeightCount"],1)
        self.assertEqual(out["matching"]["oneToOneBothSourcesHaveHeightCount"],1)
        self.assertEqual(out["matching"]["oneToOneCityOnlyHeightCount"],0)
        self.assertEqual(out["matching"]["oneToOneOvertureOnlyHeightCount"],0)
        self.assertAlmostEqual(out["matching"]["heightScaleRatioCityRawUnitsPerOvertureMetre"]["median"],100/30,places=4)
        self.assertFalse(out["interpretation"]["productionEligible"])

    def test_height_scale_diagnostics_are_reported_at_stricter_iou_thresholds(self):
        from pyproj import Transformer
        to_geo=Transformer.from_crs("EPSG:6344","EPSG:4326",always_xy=True)
        base=Polygon([(741000,4278000),(741000,4278010),(741010,4278010),(741010,4278000),(741000,4278000)])
        shifted=Polygon([(742001,4278000),(742001,4278010),(742011,4278010),(742011,4278000),(742001,4278000)])
        overture_geometries=[base,Polygon([(742000,4278000),(742000,4278010),(742010,4278010),(742010,4278000),(742000,4278000)])]
        overture=[]
        for geometry in overture_geometries:
            geographic=shapely_transform(geometry,to_geo.transform,interleaved=False)
            overture.append({"geometry":mapping(geographic),"properties":{"height_m":30.0}})
        city=[
            {"attributes":{"Boundary_T":"Existing","BLDGHEIGHT":100.0},"geometry":{"rings":[esri_ring(list(base.exterior.coords))]}},
            {"attributes":{"Boundary_T":"Existing","BLDGHEIGHT":90.0},"geometry":{"rings":[esri_ring(list(shifted.exterior.coords))]}},
        ]
        out=compare_features(city,overture,minimum_iou=0.5,height_iou=0.8)
        diagnostics=out["matching"]["heightScaleDiagnosticsByMinimumIoU"]
        self.assertEqual(diagnostics["0.80"]["pairCount"],2)
        self.assertEqual(diagnostics["0.85"]["pairCount"],1)
        self.assertEqual(diagnostics["0.90"]["pairCount"],1)
        self.assertEqual(diagnostics["0.95"]["pairCount"],1)

    def test_ambiguous_overlapping_city_features_are_not_forced_into_one_to_one(self):
        from pyproj import Transformer
        to_geo=Transformer.from_crs("EPSG:6344","EPSG:4326",always_xy=True)
        projected=Polygon([(741000,4278000),(741000,4278010),(741001,4278010),(741001,4278000),(741000,4278000)])
        geo=shapely_transform(projected,to_geo.transform,interleaved=False)
        feature={"geometry":mapping(geo),"properties":{"height_m":30.0}}
        city=[]
        for h in (90.0,100.0):
            city.append({"attributes":{"Boundary_T":"Existing","BLDGHEIGHT":h},
              "geometry":{"rings":[esri_ring(list(projected.exterior.coords))]}})
        out=compare_features(city,[feature])
        self.assertEqual(out["matching"]["oneToOneMatches"],0)
        self.assertEqual(out["matching"]["ambiguousCityPolygons"],2)

if __name__=="__main__": unittest.main()
