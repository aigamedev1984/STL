"""Deterministic request scheduling policies for future tile/resource streaming."""
from __future__ import annotations

from typing import Any


class ResourceRequestSchedulerError(ValueError):
    """Raised when request scheduling state is malformed or inconsistent."""


def _integer(value: Any, label: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ResourceRequestSchedulerError(f"{label} must be an integer >= {minimum}")
    return value


def _ids(values: list[str], label: str) -> list[str]:
    if not isinstance(values, list) or any(not isinstance(item, str) or not item for item in values):
        raise ResourceRequestSchedulerError(f"{label} must be a list of non-empty IDs")
    if len(values) != len(set(values)):
        raise ResourceRequestSchedulerError(f"{label} must not contain duplicate IDs")
    return list(values)


def compute_retry_delay_ticks(attempt: int, *, base_delay_ticks: int, max_delay_ticks: int) -> int:
    """Return capped exponential backoff; attempt 1 receives the base delay."""
    attempt = _integer(attempt, "attempt", minimum=1)
    base = _integer(base_delay_ticks, "base_delay_ticks", minimum=1)
    maximum = _integer(max_delay_ticks, "max_delay_ticks", minimum=1)
    if maximum < base:
        raise ResourceRequestSchedulerError("max_delay_ticks cannot be less than base_delay_ticks")
    delay = base
    for _ in range(attempt - 1):
        if delay >= maximum or delay > maximum // 2:
            return maximum
        delay *= 2
    return min(delay, maximum)


def plan_resource_requests(
    desired_resource_ids: list[str], *, in_flight_requests: list[dict[str, Any]],
    loaded_resource_ids: list[str] | None = None,
    retry_state: dict[str, dict[str, int]] | None = None,
    now_tick: int, max_concurrent_requests: int, max_attempts: int,
    next_request_sequence: int,
) -> dict[str, Any]:
    """Plan cancellations and new starts without performing asynchronous work.

    Desired IDs are already ordered by caller-computed priority. The caller owns
    the request sequence counter and retry state, and applies the returned actions.
    """
    desired = _ids(desired_resource_ids, "desired_resource_ids")
    loaded = _ids(loaded_resource_ids or [], "loaded_resource_ids")
    now = _integer(now_tick, "now_tick")
    concurrency = _integer(max_concurrent_requests, "max_concurrent_requests", minimum=1)
    attempts_limit = _integer(max_attempts, "max_attempts", minimum=1)
    sequence = _integer(next_request_sequence, "next_request_sequence")

    if not isinstance(in_flight_requests, list):
        raise ResourceRequestSchedulerError("in_flight_requests must be a list")
    active_by_resource: dict[str, dict[str, Any]] = {}
    active_request_ids: set[str] = set()
    for item in in_flight_requests:
        if not isinstance(item, dict):
            raise ResourceRequestSchedulerError("in-flight request entries must be objects")
        request_id, resource_id = item.get("request_id"), item.get("resource_id")
        if not isinstance(request_id, str) or not request_id or not isinstance(resource_id, str) or not resource_id:
            raise ResourceRequestSchedulerError("in-flight entries require non-empty request_id and resource_id")
        if request_id in active_request_ids or resource_id in active_by_resource:
            raise ResourceRequestSchedulerError("in-flight request IDs and resource IDs must be unique")
        attempt = _integer(item.get("attempt"), f"{request_id}.attempt", minimum=1)
        active_request_ids.add(request_id)
        active_by_resource[resource_id] = {"request_id": request_id, "resource_id": resource_id, "attempt": attempt}

    cancel = sorted(
        item["request_id"] for resource_id, item in active_by_resource.items()
        if resource_id not in set(desired) or resource_id in set(loaded)
    )
    cancel_set = set(cancel)
    active = {
        resource_id: item for resource_id, item in active_by_resource.items()
        if item["request_id"] not in cancel_set
    }
    active_ids = set(active)
    loaded_set = set(loaded)
    pending = [resource_id for resource_id in desired if resource_id not in loaded_set and resource_id not in active_ids]

    retries = {} if retry_state is None else retry_state
    if not isinstance(retries, dict):
        raise ResourceRequestSchedulerError("retry_state must be a mapping")
    normalized_retry: dict[str, tuple[int, int]] = {}
    for resource_id, state in retries.items():
        if not isinstance(resource_id, str) or not resource_id or not isinstance(state, dict):
            raise ResourceRequestSchedulerError("retry_state entries must map resource IDs to objects")
        retry_attempts = _integer(state.get("attempts"), f"{resource_id}.attempts")
        retry_after = _integer(state.get("retry_after_tick"), f"{resource_id}.retry_after_tick")
        normalized_retry[resource_id] = (retry_attempts, retry_after)

    available_slots = max(0, concurrency - len(active))
    start: list[dict[str, Any]] = []
    waiting: list[str] = []
    exhausted: list[str] = []
    retry_wait: list[dict[str, Any]] = []
    for resource_id in pending:
        attempts, retry_after = normalized_retry.get(resource_id, (0, 0))
        if attempts >= attempts_limit:
            exhausted.append(resource_id)
            continue
        if now < retry_after:
            retry_wait.append({"resource_id": resource_id, "retry_after_tick": retry_after})
            continue
        if available_slots <= 0:
            waiting.append(resource_id)
            continue
        attempt = attempts + 1
        start.append({
            "request_id": f"stl-resource-{sequence}",
            "resource_id": resource_id,
            "attempt": attempt,
        })
        sequence += 1
        available_slots -= 1
    return {
        "type": "STLResourceRequestPlan",
        "policy_version": "1.0.0",
        "cancel_request_ids": cancel,
        "keep_in_flight": [active[key] for key in sorted(active)],
        "start_requests": start,
        "queued_resource_ids": waiting,
        "retry_wait": retry_wait,
        "attempts_exhausted_resource_ids": exhausted,
        "next_request_sequence": sequence,
        "active_request_count_after_plan": len(active) + len(start),
        "max_concurrent_requests": concurrency,
        "note": "Planning only. The runtime must execute cancellation/start actions, persist sequence and retry state, enforce timeouts, and validate every completion against current in-flight identity and desired state.",
    }


def is_current_resource_response(
    request_id: str, resource_id: str, *, desired_resource_ids: list[str],
    in_flight_requests: list[dict[str, Any]],
) -> bool:
    """Accept a completion only while its exact request is active and desired."""
    desired = set(_ids(desired_resource_ids, "desired_resource_ids"))
    if resource_id not in desired or not isinstance(request_id, str) or not request_id:
        return False
    if not isinstance(in_flight_requests, list):
        raise ResourceRequestSchedulerError("in_flight_requests must be a list")
    matches = [
        item for item in in_flight_requests
        if isinstance(item, dict) and item.get("request_id") == request_id
        and item.get("resource_id") == resource_id
    ]
    if len(matches) > 1:
        raise ResourceRequestSchedulerError("request identity is duplicated")
    return len(matches) == 1
