#!/usr/bin/env python3
"""Generate a research-only Gateway Arch exterior design mesh.

This is a deterministic mathematical design prototype, not an as-built survey
model. It uses only the Python standard library and writes an engine-neutral
JSON triangle mesh in metres (X east, Y up, Z north).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

FEET_TO_METRES = 0.3048
HALF_SPAN_FT = 299.226
CENTROID_RISE_FT = 625.0925
CATENARY_A_FT = 68.7672
CATENARY_B_PER_FT = 0.0100333
APEX_AREA_FT2 = 125.1406
BASE_AREA_FT2 = 1262.6651
APEX_SIDE_FT = 17.0
BASE_SIDE_FT = 54.0
DEFAULT_SEGMENTS = 142
SQRT3 = math.sqrt(3.0)


def _section_side_ft(drop_from_apex_ft: float) -> float:
    """Derive equilateral side from the published linear area taper."""
    t = min(1.0, max(0.0, drop_from_apex_ft / CENTROID_RISE_FT))
    area = APEX_AREA_FT2 + (BASE_AREA_FT2 - APEX_AREA_FT2) * t
    return math.sqrt(4.0 * area / SQRT3)


def _centerline(x_ft: float) -> tuple[float, float]:
    """Return vertical height and dz/dx for the inverted published catenary."""
    drop = CATENARY_A_FT * (math.cosh(CATENARY_B_PER_FT * x_ft) - 1.0)
    slope = -CATENARY_A_FT * CATENARY_B_PER_FT * math.sinh(CATENARY_B_PER_FT * x_ft)
    return CENTROID_RISE_FT - drop, slope


def generate_mesh(segment_count: int = DEFAULT_SEGMENTS) -> dict[str, Any]:
    """Build a closed triangular-section sweep along the symmetric Arch curve."""
    if isinstance(segment_count, bool) or not isinstance(segment_count, int) or segment_count < 2:
        raise ValueError("segment_count must be an integer >= 2")

    vertices: list[list[float]] = []
    stations: list[dict[str, float]] = []
    for i in range(segment_count + 1):
        x_ft = -HALF_SPAN_FT + (2.0 * HALF_SPAN_FT * i / segment_count)
        y_ft, slope = _centerline(x_ft)
        side_ft = _section_side_ft(CENTROID_RISE_FT - y_ft)
        radius_ft = side_ft / SQRT3

        # The in-plane section normal points toward the open interior:
        # rightward on the left leg, leftward on the right leg, downward at apex.
        nx, ny = slope, -1.0
        norm = math.hypot(nx, ny)
        nx, ny = nx / norm, ny / norm
        cx, cy = x_ft * FEET_TO_METRES, y_ft * FEET_TO_METRES
        r = radius_ft * FEET_TO_METRES

        ring = (
            (cx + nx * r, cy + ny * r, 0.0),
            (cx - nx * r * 0.5, cy - ny * r * 0.5, r * SQRT3 * 0.5),
            (cx - nx * r * 0.5, cy - ny * r * 0.5, -r * SQRT3 * 0.5),
        )
        vertices.extend([[round(a, 9), round(b, 9), round(c, 9)] for a, b, c in ring])
        stations.append({
            "index": float(i),
            "xMetres": round(cx, 9),
            "centerlineYMetres": round(cy, 9),
            "crossSectionSideMetres": round(side_ft * FEET_TO_METRES, 9),
            "crossSectionAreaSquareMetres": round(
                (SQRT3 / 4.0) * (side_ft * FEET_TO_METRES) ** 2, 9
            ),
        })

    faces: list[list[int]] = []
    for i in range(segment_count):
        a, b = 3 * i, 3 * (i + 1)
        for j in range(3):
            jn = (j + 1) % 3
            # Two triangles per swept quad, with a consistent shared diagonal.
            faces.append([a + j, a + jn, b + jn])
            faces.append([a + j, b + jn, b + j])
    faces.append([2, 1, 0])
    end = 3 * segment_count
    faces.append([end, end + 1, end + 2])

    return {
        "schemaVersion": 1,
        "modelKind": "research-only-parametric-exterior-design-mesh",
        "units": "metres",
        "axes": {"x": "east", "y": "up", "z": "north"},
        "sourceReferences": [
            "https://www.nps.gov/jeff/planyourvisit/mathematical-equation.htm",
            "https://www.nps.gov/jeff/planyourvisit/gateway-arch-fact-sheet.htm",
            "https://architecture-history.org/library/AJ/How%20the%20Gateway%20Arch.pdf",
        ],
        "parameters": {
            "halfSpanFeet": HALF_SPAN_FT,
            "centroidRiseFeet": CENTROID_RISE_FT,
            "catenaryAFeet": CATENARY_A_FT,
            "catenaryBPerFoot": CATENARY_B_PER_FT,
            "apexAreaSquareFeet": APEX_AREA_FT2,
            "baseAreaSquareFeet": BASE_AREA_FT2,
            "apexSideFeet": APEX_SIDE_FT,
            "baseSideFeet": BASE_SIDE_FT,
            "sweepSegments": segment_count,
            "sectionShape": "equilateral triangle",
            "sectionVertexDirection": "toward arch opening",
        },
        "limitations": [
            "Mathematical design baseline only; not an as-built survey reconstruction.",
            "The 630 ft nominal overall dimensions are reference facts, not forced mesh bounds.",
            "The continuous sweep does not model the actual double-wall construction, internal structure, or 142 physical construction joints.",
            "Ground anchoring, section orientation, skin thickness, and as-built deviations require authoritative engineering/survey validation.",
            "Do not use as production city geometry or for positional-accuracy claims.",
        ],
        "stations": stations,
        "vertices": vertices,
        "triangles": faces,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segments", type=int, default=DEFAULT_SEGMENTS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    mesh = generate_mesh(args.segments)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(mesh, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "vertices": len(mesh["vertices"]),
        "triangles": len(mesh["triangles"]),
        "stations": len(mesh["stations"]),
        "units": mesh["units"],
        "modelKind": mesh["modelKind"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
