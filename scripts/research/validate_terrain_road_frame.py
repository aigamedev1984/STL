"""Fail-closed validation of the road/terrain local coordinate-frame contract."""
from __future__ import annotations

import math
from typing import Any


class TerrainRoadFrameError(ValueError):
    """Raised when road and terrain local frames cannot be proven compatible."""


def validate_local_frame_contract(
    road_document: dict[str, Any],
    terrain_header: dict[str, Any],
    *,
    anchor_tolerance_m: float = 0.01,
) -> dict[str, Any]:
    """Verify CRS, axis order, and shared local-origin evidence.

    Preview road layers identify their anchor by the same provenance object as
    the terrain header. The Stage 2 corridor IR instead records the numeric
    projected anchor. Both forms are accepted; no implicit coordinate shift is
    performed by this validator.
    """
    if not math.isfinite(anchor_tolerance_m) or anchor_tolerance_m < 0:
        raise TerrainRoadFrameError("anchor tolerance must be finite and non-negative")

    road_crs = road_document.get("coordinate_reference") or {}
    terrain_crs = terrain_header.get("coordinate_reference") or {}
    if road_crs.get("projected") != "EPSG:6344":
        raise TerrainRoadFrameError("road projected CRS must be EPSG:6344")
    if terrain_crs.get("horizontal") != "EPSG:6344":
        raise TerrainRoadFrameError("terrain horizontal CRS must be EPSG:6344")
    if road_crs.get("axis_order") != ["east", "north"]:
        raise TerrainRoadFrameError("road axis order must be [east, north]")
    if terrain_crs.get("horizontal_axis_order") != ["east", "north"]:
        raise TerrainRoadFrameError("terrain axis order must be [east, north]")

    road_frame = road_document.get("preview_frame") or {}
    terrain_frame = terrain_header.get("preview_frame") or {}
    terrain_anchor = (terrain_frame.get("anchor_easting"), terrain_frame.get("anchor_northing"))
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in terrain_anchor):
        raise TerrainRoadFrameError("terrain header is missing finite projected anchor coordinates")

    road_coordinate_frame = road_document.get("coordinate_reference") or {}
    road_anchor = road_coordinate_frame.get("anchor_projected_m")
    if road_anchor is not None:
        if not isinstance(road_anchor, list) or len(road_anchor) != 2 or not all(
            isinstance(value, (int, float)) and math.isfinite(value) for value in road_anchor
        ):
            raise TerrainRoadFrameError("road IR projected anchor must contain two finite values")
        delta_east = float(road_anchor[0]) - float(terrain_anchor[0])
        delta_north = float(road_anchor[1]) - float(terrain_anchor[1])
        anchor_delta = math.hypot(delta_east, delta_north)
        anchor_evidence = "numeric_projected_anchor"
    else:
        road_anchor_identity = road_frame.get("anchor")
        terrain_anchor_identity = terrain_frame.get("anchor")
        if not isinstance(road_anchor_identity, dict) or road_anchor_identity != terrain_anchor_identity:
            raise TerrainRoadFrameError("road and terrain anchor provenance does not match")
        # Both preview producers use the same pyproj CRS84 -> EPSG:6344
        # operation and subtract this identical named anchor.
        anchor_delta = 0.0
        anchor_evidence = "matching_anchor_provenance_and_projection_contract"

    if anchor_delta > anchor_tolerance_m:
        raise TerrainRoadFrameError(
            f"road and terrain local origins differ by {anchor_delta:.6f} m "
            f"(tolerance {anchor_tolerance_m:.6f} m)"
        )
    return {
        "status": "passed",
        "horizontal_crs": "EPSG:6344",
        "axis_order": ["east", "north"],
        "anchor_delta_m": anchor_delta,
        "anchor_tolerance_m": anchor_tolerance_m,
        "anchor_evidence": anchor_evidence,
        "coordinate_operation_note": (
            "preview producers use the same CRS84-to-EPSG:6344 PyProj construction"
            if anchor_evidence != "numeric_projected_anchor"
            else "numeric anchor equality verified; projection operation provenance must also match"
        ),
    }
