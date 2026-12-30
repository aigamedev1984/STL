from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlparse

from scripts.research.audit_tnm_dem_source_coverage import (
    build_products_url,
    projected_bounds_to_geographic_bbox,
    query_products,
)


class _ScaledTransformer:
    description = "fixture inverse transform"
    accuracy = 0.0

    def transform(self, easting, northing, *, direction):
        return easting / 1000.0, northing / 1000.0


class TNMDemSourceCoverageTests(unittest.TestCase):
    def test_projected_bounds_are_densified_and_converted_to_lon_lat_bbox(self):
        bbox = projected_bounds_to_geographic_bbox(
            {"east_min": 100.0, "east_max": 200.0, "north_min": 300.0, "north_max": 400.0},
            0.0,
            0.0,
            _ScaledTransformer(),
            edge_sample_spacing_m=25.0,
        )
        self.assertEqual(bbox, [0.1, 0.3, 0.2, 0.4])

    def test_products_url_uses_tnm_access_bbox_and_dataset_parameters(self):
        url = build_products_url(
            "Digital Elevation Model (DEM) 1 meter",
            [-90.2, 38.6, -90.1, 38.7],
        )
        params = parse_qs(urlparse(url).query)

        self.assertTrue(url.startswith("https://tnmaccess.nationalmap.gov/api/v1/products?"))
        self.assertEqual(params["bbox"], ["-90.200000000,38.600000000,-90.100000000,38.700000000"])
        self.assertEqual(params["datasets"], ["Digital Elevation Model (DEM) 1 meter"])
        self.assertEqual(params["prodFormats"], ["GeoTIFF"])
        self.assertEqual(params["outputFormat"], ["JSON"])

    def test_query_products_records_returned_product_metadata(self):
        response = MagicMock()
        response.status = 200
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        response.read.return_value = json.dumps({
            "total": 1,
            "items": [{"title": "tile-a", "downloadURL": "https://example.test/a.tif"}],
        }).encode()

        with patch(
            "scripts.research.audit_tnm_dem_source_coverage.urllib.request.urlopen",
            return_value=response,
        ):
            result = query_products("https://example.test/query", retries=1)

        self.assertEqual(result["status"], "products_found")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["returned_count"], 1)
        self.assertEqual(result["items"][0]["title"], "tile-a")

    def test_query_products_reports_upstream_unavailability_without_fabricating_no_coverage(self):
        with patch(
            "scripts.research.audit_tnm_dem_source_coverage.urllib.request.urlopen",
            side_effect=URLError("temporary upstream failure"),
        ):
            result = query_products("https://example.test/query", retries=1)

        self.assertEqual(result["status"], "upstream_unavailable")
        self.assertIsNone(result["total"])
        self.assertTrue(result["error"])


if __name__ == "__main__":
    unittest.main()
