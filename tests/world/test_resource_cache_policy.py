from __future__ import annotations

import unittest

from scripts.world.resource_cache_policy import ResourceCachePolicyError, plan_resource_cache


class ResourceCachePolicyTests(unittest.TestCase):
    def test_requested_order_is_respected_within_byte_budget(self):
        plan = plan_resource_cache(
            {"a": 40, "b": 35, "c": 30}, requested_resource_ids=["b", "a", "c"],
            max_cache_bytes=70,
        )
        self.assertEqual(plan["selected_resource_ids"], ["b", "c"])
        self.assertEqual(plan["load_resource_ids"], ["b", "c"])
        self.assertEqual(plan["deferred_resource_ids"], ["a"])
        self.assertEqual(plan["selected_resource_bytes"], 65)

    def test_pinned_resources_are_mandatory_and_count_toward_budget(self):
        plan = plan_resource_cache(
            {"a": 40, "b": 30, "c": 20}, requested_resource_ids=["b"],
            max_cache_bytes=70, resident_resource_ids=["a", "c"],
            pinned_resource_ids=["a"],
        )
        self.assertEqual(plan["selected_resource_ids"], ["a", "b"])
        self.assertEqual(plan["evict_resource_ids"], ["c"])

    def test_resident_retention_uses_recency_then_stable_id(self):
        plan = plan_resource_cache(
            {"a": 30, "b": 30, "c": 30}, requested_resource_ids=[],
            max_cache_bytes=60, resident_resource_ids=["c", "b", "a"],
            last_used={"a": 2, "b": 9, "c": 9},
        )
        self.assertEqual(plan["selected_resource_ids"], ["b", "c"])
        self.assertEqual(plan["evict_resource_ids"], ["a"])

    def test_inflight_reservations_reduce_available_budget(self):
        plan = plan_resource_cache(
            {"a": 60, "b": 40}, requested_resource_ids=["a", "b"],
            max_cache_bytes=100, reserved_bytes=40,
        )
        self.assertEqual(plan["available_bytes"], 60)
        self.assertEqual(plan["selected_resource_ids"], ["a"])
        self.assertEqual(plan["total_committed_bytes"], 100)

    def test_pinned_resource_may_be_loaded_and_cannot_be_deferred(self):
        plan = plan_resource_cache(
            {"pinned": 50, "optional": 60}, requested_resource_ids=["optional"],
            max_cache_bytes=50, pinned_resource_ids=["pinned"],
        )
        self.assertEqual(plan["load_resource_ids"], ["pinned"])
        self.assertEqual(plan["deferred_resource_ids"], ["optional"])

    def test_zero_byte_resources_are_supported(self):
        plan = plan_resource_cache(
            {"empty": 0, "large": 10}, requested_resource_ids=["empty", "large"],
            max_cache_bytes=10,
        )
        self.assertEqual(plan["selected_resource_ids"], ["empty", "large"])

    def test_rejects_pinned_over_budget(self):
        with self.assertRaises(ResourceCachePolicyError):
            plan_resource_cache(
                {"a": 60}, requested_resource_ids=[], max_cache_bytes=50,
                pinned_resource_ids=["a"],
            )

    def test_rejects_reserved_over_budget(self):
        with self.assertRaises(ResourceCachePolicyError):
            plan_resource_cache(
                {"a": 1}, requested_resource_ids=["a"], max_cache_bytes=10,
                reserved_bytes=11,
            )

    def test_rejects_unknown_and_duplicate_ids(self):
        with self.assertRaises(ResourceCachePolicyError):
            plan_resource_cache({"a": 1}, requested_resource_ids=["missing"], max_cache_bytes=1)
        with self.assertRaises(ResourceCachePolicyError):
            plan_resource_cache({"a": 1}, requested_resource_ids=["a", "a"], max_cache_bytes=1)

    def test_rejects_invalid_byte_sizes_and_recency(self):
        with self.assertRaises(ResourceCachePolicyError):
            plan_resource_cache({"a": True}, requested_resource_ids=["a"], max_cache_bytes=1)
        with self.assertRaises(ResourceCachePolicyError):
            plan_resource_cache(
                {"a": 1}, requested_resource_ids=["a"], max_cache_bytes=1,
                last_used={"a": -1},
            )


if __name__ == "__main__":
    unittest.main()
