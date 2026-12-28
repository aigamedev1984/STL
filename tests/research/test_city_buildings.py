import json, unittest
from unittest.mock import patch
from scripts.research import inspect_city_buildings as city

class CityBuildingsTests(unittest.TestCase):
    def test_numeric_summary(self):
        self.assertEqual(city.numeric_summary([1,2,3,4,5]),{"count":5,"zeroCount":0,"positiveCount":5,"negativeCount":0,"min":1,"p10":1.4,"median":3,"p90":4.6,"max":5})
    @patch("scripts.research.inspect_city_buildings.request_json")
    def test_aggregate_only_output_and_closed_gates(self, req):
        req.side_effect=[
          {"name":"BUILDINGS","hasZ":False,"extent":{"spatialReference":{"wkid":102100}},
           "fields":[{"name":n,"alias":"Building Height" if n=="BLDGHEIGHT" else n,"type":"esriFieldTypeOID" if n=="OBJECTID" else "esriFieldTypeString"} for n in ("OBJECTID","BLDGHEIGHT","ROOFFORM","Boundary_T")]},
          {"features":[
            {"attributes":{"OBJECTID":1,"BLDGHEIGHT":12.0,"ROOFFORM":"Flat","Boundary_T":"Existing"},"geometry":{"rings":[[[0,0],[1,0],[1,1],[0,0]]]}},
            {"attributes":{"OBJECTID":2,"BLDGHEIGHT":None,"ROOFFORM":"Gable","Boundary_T":"Demolition"},"geometry":{"rings":[[[0,0],[1,0],[1,1],[0,0]]]}}
          ],"exceededTransferLimit":False}]
        out=city.inspect()
        self.assertEqual(out["coverage"]["returnedFeatureCount"],2)
        self.assertEqual(out["fieldMetadata"][0]["alias"],"Building Height")
        self.assertEqual(out["layerMetadata"]["objectIdField"],"OBJECTID")
        self.assertEqual(out["fields"]["BLDGHEIGHT"]["presentCount"],1)
        self.assertEqual(out["fields"]["ROOFFORM"]["categories"],{"Flat":1,"Gable":1})
        self.assertEqual(out["statusCounts"],{"Demolition":1,"Existing":1})
        self.assertEqual(out["fieldPresenceByBoundaryType"]["Existing"]["BLDGHEIGHT"],1)
        self.assertEqual(out["fields"]["BLDGHEIGHT"]["numeric"]["positiveCount"],1)
        self.assertFalse(out["interpretation"]["productionEligible"])
        text=json.dumps(out); self.assertNotIn("OBJECTID",text); self.assertNotIn("GlobalID",text)
    @patch("scripts.research.inspect_city_buildings.request_json")
    def test_service_error_fails_closed(self, req):
        req.return_value={"error":{"message":"denied"}}
        with self.assertRaises(city.CityServiceError): city.inspect()

if __name__=="__main__": unittest.main()
