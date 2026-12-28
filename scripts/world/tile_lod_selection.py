"""Screen-space geometry LOD selection with deterministic hysteresis."""
from __future__ import annotations

import math
from typing import Any


class TileLODSelectionError(ValueError):
    """Raised when screen-space LOD selection inputs are invalid."""


def _finite_positive(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise TileLODSelectionError(f"{label} must be a positive finite number")
    return float(value)


def _prepare_levels(levels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(levels, list) or not levels:
        raise TileLODSelectionError("lod_levels must be a non-empty list")
    prepared: list[dict[str, Any]] = []
    seen: set[str] = set()
    previous = -1.0
    for index, level in enumerate(levels):
        if not isinstance(level, dict):
            raise TileLODSelectionError(f"lod_levels[{index}] must be an object")
        lod_id, tolerance = level.get("lod_id"), level.get("tolerance_m")
        if not isinstance(lod_id, str) or not lod_id.strip() or lod_id in seen:
            raise TileLODSelectionError(f"lod_levels[{index}].lod_id must be unique and non-empty")
        if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or not math.isfinite(tolerance) or tolerance < 0:
            raise TileLODSelectionError(f"{lod_id}.tolerance_m must be finite and non-negative")
        tolerance = float(tolerance)
        if (index == 0 and tolerance != 0.0) or (index > 0 and tolerance <= previous):
            raise TileLODSelectionError("LOD tolerances must start at zero and increase strictly from finest to coarsest")
        prepared.append({"lod_id": lod_id, "tolerance_m": tolerance})
        seen.add(lod_id)
        previous = tolerance
    return prepared


def select_tile_lod(
    lod_levels: list[dict[str, Any]], *, camera_distance_m: float,
    viewport_height_px: int, vertical_fov_degrees: float,
    max_screen_error_px: float, previous_lod_id: str | None = None,
    hysteresis_ratio: float = 0.1,
) -> dict[str, Any]:
    """Select the coarsest LOD within a projected pixel-error budget.

    This is a conservative pinhole-camera approximation using the supplied
    distance to the nearest relevant tile geometry/bounds. It does not account
    for occlusion, camera orientation, local screen-space derivatives, or
    renderer-specific geometric error.
    """
    levels = _prepare_levels(lod_levels)
    distance = _finite_positive(camera_distance_m, "camera_distance_m")
    viewport = _finite_positive(viewport_height_px, "viewport_height_px")
    fov = _finite_positive(vertical_fov_degrees, "vertical_fov_degrees")
    if fov >= 179:
        raise TileLODSelectionError("vertical_fov_degrees must be less than 179")
    max_error = _finite_positive(max_screen_error_px, "max_screen_error_px")
    if isinstance(hysteresis_ratio, bool) or not isinstance(hysteresis_ratio, (int, float)) or not math.isfinite(hysteresis_ratio) or not 0 <= hysteresis_ratio < 1:
        raise TileLODSelectionError("hysteresis_ratio must be finite and in [0, 1)")
    if previous_lod_id is not None and (not isinstance(previous_lod_id, str) or previous_lod_id not in {item["lod_id"] for item in levels}):
        raise TileLODSelectionError("previous_lod_id must identify a declared LOD")

    if not float(viewport).is_integer():
        raise TileLODSelectionError("viewport_height_px must be an integer")
    pixels_per_metre = viewport / (2.0 * distance * math.tan(math.radians(fov) / 2.0))
    errors = [item["tolerance_m"] * pixels_per_metre for item in levels]
    comparison_epsilon = max(1e-12, max_error * 1e-12)
    acceptable = [index for index, error in enumerate(errors) if error <= max_error + comparison_epsilon]
    target_index = max(acceptable)
    selected_index = target_index
    reason = "screen_error_budget"

    if previous_lod_id is not None:
        previous_index = next(index for index, item in enumerate(levels) if item["lod_id"] == previous_lod_id)
        if target_index > previous_index:
            coarsen_limit = max_error * (1.0 - float(hysteresis_ratio))
            eligible = [index for index in range(previous_index + 1, len(levels)) if errors[index] <= coarsen_limit + comparison_epsilon]
            if eligible:
                selected_index = max(eligible)
                reason = "coarsened_with_hysteresis_margin"
            else:
                selected_index = previous_index
                reason = "held_previous_lod_with_hysteresis"
        elif target_index < previous_index:
            refine_limit = max_error * (1.0 + float(hysteresis_ratio))
            if errors[previous_index] > refine_limit + comparison_epsilon:
                selected_index = target_index
                reason = "refined_after_error_threshold"
            else:
                selected_index = previous_index
                reason = "held_previous_lod_with_hysteresis"
        else:
            selected_index = previous_index
            reason = "previous_lod_remains_optimal"

    selected = levels[selected_index]
    return {
        "type": "STLTileLODSelection",
        "policy_version": "1.0.0",
        "selected_lod_id": selected["lod_id"],
        "projected_error_px": errors[selected_index],
        "max_screen_error_px": max_error,
        "previous_lod_id": previous_lod_id,
        "target_lod_id": levels[target_index]["lod_id"],
        "reason": reason,
        "pixels_per_metre": pixels_per_metre,
        "note": "Projected error is a simplified pinhole-camera estimate based on horizontal LOD tolerance; visual calibration and renderer-specific error measurement remain required.",
    }
