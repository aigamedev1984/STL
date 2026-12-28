import unittest
try:
    from pyproj import Transformer
    from shapely import transform as shapely_transform
    from shapely.geometry import Polygon, mapping
    from scripts.research.compare_cityworks_lidar_heights import compare_cityworks_to_lidar, load_parent_lidar_audit
    SPATIAL_DEPS_AVAILABLE=True
except ImportError:
    SPATIAL_DEPS_AVAILABLE=False

def esri_ring(points):
    return [list(p) for p in points]

@unittest.skipUnless(SPATIAL_DEPS_AVAILABLE,"install roof extraction dependencies for spatial tests")
class CityWorksLidarHeightTests(unittest.TestCase):
    def setUp(self):
        transformer=Transformer.from_crs("EPSG:6344","EPSG:4326",always_xy=True)
        self.projected=Polygon([(741000,4278000),(741000,4278010),(741010,4278010),(741010,4278000),(741000,4278000)])
        geographic=shapely_transform(self.projected,transformer.transform,interleaved=False)
        self.city=[{"attributes":{"Boundary_T":"Existing","BLDGHEIGHT":40.0},"geometry":{"rings":[esri_ring(list(self.projected.exterior.coords))]}}]
        self.overture=[{"id":"parent-1","geometry":mapping(geographic)}]
        self.audit={"footprintAudit":[{"featureType":"building","featureId":"parent-1","groundReferencedPointCount":50,"positiveAboveGroundPointCount":45,"heightAboveGroundP95Meters":12.5,"groundReferenceCoveragePercent":90.0}]}

    def test_aggregate_ratio_uses_supported_parent_candidate(self):
        result=compare_cityworks_to_lidar(self.city,self.overture,load_parent_lidar_audit(self.audit))
        self.assertEqual(result["matching"]["oneToOneMatches"],1)
        self.assertEqual(result["matching"]["oneToOneMatchesWithParentLiDARAudit"],1)
        metric=result["heightDiagnostics"]["iou_0.80_ground_points_20"]
        self.assertEqual(metric["pairsWithCityHeightAndLiDARSupport"],1)
        self.assertEqual(metric["cityRawUnitsPerLiDARMetreRatio"]["median"],3.2)
        self.assertFalse(result["interpretation"]["productionEligible"])

    def test_insufficient_ground_support_is_excluded(self):
        audit={"footprintAudit":[dict(self.audit["footprintAudit"][0],groundReferencedPointCount=19)]}
        result=compare_cityworks_to_lidar(self.city,self.overture,load_parent_lidar_audit(audit))
        self.assertEqual(result["heightDiagnostics"]["iou_0.80_ground_points_20"]["pairsWithCityHeightAndLiDARSupport"],0)

    def test_building_parts_are_not_used_as_parent_height_records(self):
        audit={"footprintAudit":[dict(self.audit["footprintAudit"][0],featureType="building_part")]}
        self.assertEqual(load_parent_lidar_audit(audit),{})

    def test_duplicate_parent_audit_ids_are_rejected(self):
        item=self.audit["footprintAudit"][0]
        with self.assertRaises(ValueError):
            load_parent_lidar_audit({"footprintAudit":[item,item]})

if __name__=="__main__": unittest.main()
