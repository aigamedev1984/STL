import unittest

from scripts.research import compare_osm_overture_buildings as compare


class OverpassEndpointConfigurationTests(unittest.TestCase):
    def test_global_endpoints_use_current_supported_instances(self):
        self.assertEqual(
            compare.OVERPASS_ENDPOINTS,
            (
                "https://overpass-api.de/api/interpreter",
                "https://overpass.private.coffee/api/interpreter",
            ),
        )


if __name__ == "__main__":
    unittest.main()
