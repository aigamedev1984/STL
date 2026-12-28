from __future__ import annotations

import unittest

from scripts.world.resource_request_scheduler import (
    ResourceRequestSchedulerError,
    compute_retry_delay_ticks,
    is_current_resource_response,
    plan_resource_requests,
)


class ResourceRequestSchedulerTests(unittest.TestCase):
    def plan(self, desired, **kwargs):
        defaults = dict(in_flight_requests=[], now_tick=0, max_concurrent_requests=2,
                        max_attempts=3, next_request_sequence=10)
        defaults.update(kwargs)
        return plan_resource_requests(desired, **defaults)

    def test_starts_requests_in_priority_order_with_bounded_concurrency(self):
        plan = self.plan(["near", "next", "far"], max_concurrent_requests=2)
        self.assertEqual([item["resource_id"] for item in plan["start_requests"]], ["near", "next"])
        self.assertEqual(plan["queued_resource_ids"], ["far"])
        self.assertEqual(plan["active_request_count_after_plan"], 2)

    def test_keeps_desired_inflight_and_cancels_obsolete_requests(self):
        plan = self.plan(["wanted"], in_flight_requests=[
            {"request_id": "r1", "resource_id": "wanted", "attempt": 1},
            {"request_id": "r2", "resource_id": "obsolete", "attempt": 1},
        ])
        self.assertEqual(plan["cancel_request_ids"], ["r2"])
        self.assertEqual(plan["keep_in_flight"][0]["request_id"], "r1")
        self.assertEqual(plan["start_requests"], [])

    def test_loaded_resource_cancels_duplicate_inflight_request(self):
        plan = self.plan(["ready"], in_flight_requests=[
            {"request_id": "r1", "resource_id": "ready", "attempt": 1}],
            loaded_resource_ids=["ready"])
        self.assertEqual(plan["cancel_request_ids"], ["r1"])

    def test_retry_wait_and_exhaustion_are_explicit(self):
        plan = self.plan(["waiting", "spent", "free"], now_tick=5,
            retry_state={"waiting": {"attempts": 1, "retry_after_tick": 8},
                         "spent": {"attempts": 3, "retry_after_tick": 0}})
        self.assertEqual(plan["retry_wait"], [{"resource_id": "waiting", "retry_after_tick": 8}])
        self.assertEqual(plan["attempts_exhausted_resource_ids"], ["spent"])
        self.assertEqual(plan["start_requests"][0]["resource_id"], "free")

    def test_concurrency_accounts_for_kept_inflight_requests(self):
        plan = self.plan(["a", "b", "c"], in_flight_requests=[
            {"request_id": "active", "resource_id": "a", "attempt": 1}],
            max_concurrent_requests=2)
        self.assertEqual([item["resource_id"] for item in plan["start_requests"]], ["b"])
        self.assertEqual(plan["queued_resource_ids"], ["c"])

    def test_request_sequence_is_monotonic_and_deterministic(self):
        plan = self.plan(["a", "b"], next_request_sequence=41)
        self.assertEqual([item["request_id"] for item in plan["start_requests"]],
                         ["stl-resource-41", "stl-resource-42"])
        self.assertEqual(plan["next_request_sequence"], 43)

    def test_late_or_cancelled_responses_are_rejected(self):
        active = [{"request_id": "stl-resource-2", "resource_id": "tile-a", "attempt": 2}]
        self.assertTrue(is_current_resource_response("stl-resource-2", "tile-a",
            desired_resource_ids=["tile-a"], in_flight_requests=active))
        self.assertFalse(is_current_resource_response("stl-resource-1", "tile-a",
            desired_resource_ids=["tile-a"], in_flight_requests=active))
        self.assertFalse(is_current_resource_response("stl-resource-2", "tile-a",
            desired_resource_ids=["tile-b"], in_flight_requests=active))

    def test_exponential_backoff_is_capped(self):
        self.assertEqual([compute_retry_delay_ticks(n, base_delay_ticks=2, max_delay_ticks=10)
                          for n in range(1, 6)], [2, 4, 8, 10, 10])

    def test_rejects_malformed_inflight_and_duplicate_desired_ids(self):
        with self.assertRaises(ResourceRequestSchedulerError):
            self.plan(["a", "a"])
        with self.assertRaises(ResourceRequestSchedulerError):
            self.plan(["a"], in_flight_requests=[
                {"request_id": "r", "resource_id": "a", "attempt": 1},
                {"request_id": "r", "resource_id": "b", "attempt": 1},
            ])

    def test_rejects_invalid_retry_and_budget_values(self):
        with self.assertRaises(ResourceRequestSchedulerError):
            self.plan(["a"], max_concurrent_requests=0)
        with self.assertRaises(ResourceRequestSchedulerError):
            self.plan(["a"], retry_state={"a": {"attempts": -1, "retry_after_tick": 0}})


if __name__ == "__main__":
    unittest.main()
