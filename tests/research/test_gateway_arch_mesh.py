from __future__ import annotations

import math
import unittest

from scripts.research.generate_gateway_arch_mesh import (
    BASE_SIDE_FT,
    CENTROID_RISE_FT,
    DEFAULT_SEGMENTS,
    FEET_TO_METRES,
    HALF_SPAN_FT,
    generate_mesh,
)


class GatewayArchMeshTests(unittest.TestCase):
    def test_default_mesh_has_expected_deterministic_topology(self) -> None:
        mesh = generate_mesh()
        self.assertEqual(len(mesh["stations"]), DEFAULT_SEGMENTS + 1)
        self.assertEqual(len(mesh["vertices"]), 3 * (DEFAULT_SEGMENTS + 1))
        self.assertEqual(len(mesh["triangles"]), 6 * DEFAULT_SEGMENTS + 2)
        self.assertEqual(mesh["units"], "metres")
        self.assertEqual(mesh["modelKind"], "research-only-parametric-exterior-design-mesh")

    def test_centerline_is_symmetric_and_reaches_reference_apex(self) -> None:
        mesh = generate_mesh()
        stations = mesh["stations"]
        left, center, right = stations[0], stations[len(stations) // 2], stations[-1]
        self.assertAlmostEqual(left["xMetres"], -right["xMetres"], places=8)
        self.assertAlmostEqual(left["centerlineYMetres"], right["centerlineYMetres"], places=8)
        self.assertAlmostEqual(center["centerlineYMetres"], CENTROID_RISE_FT * FEET_TO_METRES, places=6)
        self.assertAlmostEqual(left["centerlineYMetres"], 0.0, delta=0.01)

    def test_cross_section_tapers_from_54_ft_to_17_ft(self) -> None:
        stations = generate_mesh()["stations"]
        self.assertAlmostEqual(stations[0]["crossSectionSideMetres"], BASE_SIDE_FT * FEET_TO_METRES, places=5)
        self.assertAlmostEqual(stations[-1]["crossSectionSideMetres"], BASE_SIDE_FT * FEET_TO_METRES, places=5)
        self.assertLess(stations[len(stations) // 2]["crossSectionSideMetres"], 17.1 * FEET_TO_METRES)
        self.assertGreater(stations[0]["crossSectionAreaSquareMetres"], stations[len(stations) // 2]["crossSectionAreaSquareMetres"])

    def test_mesh_is_closed_two_manifold_by_edge_incidence(self) -> None:
        mesh = generate_mesh(12)
        edge_use: dict[tuple[int, int], int] = {}
        for face in mesh["triangles"]:
            self.assertEqual(len(face), 3)
            for a, b in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
                edge = tuple(sorted((a, b)))
                edge_use[edge] = edge_use.get(edge, 0) + 1
        self.assertTrue(edge_use)
        self.assertEqual(set(edge_use.values()), {2})

    def test_mesh_is_deterministic(self) -> None:
        self.assertEqual(generate_mesh(8), generate_mesh(8))

    def test_invalid_segment_count_is_rejected(self) -> None:
        for count in (True, 1, 0, -2):
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    generate_mesh(count)

    def test_all_vertices_are_finite(self) -> None:
        mesh = generate_mesh()
        self.assertTrue(all(math.isfinite(value) for vertex in mesh["vertices"] for value in vertex))


if __name__ == "__main__":
    unittest.main()
