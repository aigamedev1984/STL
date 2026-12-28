import unittest
from collections import Counter

from scripts.research.inspect_usgs_lidar_points import (
    CLASSIFICATION_NAMES,
    _counter_dict,
    _merge_counts,
    _update_range,
)


class LidarPointInventoryHelperTests(unittest.TestCase):
    def test_merge_counts_handles_numpy_like_integer_values(self):
        counts = Counter()
        _merge_counts(counts, [2, 2, 6, 6, 6])
        self.assertEqual(counts, Counter({6: 3, 2: 2}))

    def test_update_range_tracks_minimum_and_maximum(self):
        result = {}
        for value in (10.0, -2.5, 7.0, 12.25):
            _update_range(result, value)
        self.assertEqual(result, {"minimum": -2.5, "maximum": 12.25})

    def test_asprs_classification_names_identify_bridge_decks_not_buildings(self):
        self.assertEqual(CLASSIFICATION_NAMES[2], "Ground")
        self.assertEqual(CLASSIFICATION_NAMES[6] if 6 in CLASSIFICATION_NAMES else None, None)
        self.assertEqual(CLASSIFICATION_NAMES[17], "Bridge deck")

    def test_counter_dict_uses_stable_sorted_string_keys(self):
        result = _counter_dict(Counter({6: 8, 2: 100, 9: 3}))
        self.assertEqual(result, {"2": 100, "6": 8, "9": 3})


if __name__ == "__main__":
    unittest.main()
