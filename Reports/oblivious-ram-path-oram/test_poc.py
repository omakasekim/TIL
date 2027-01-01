"""Unit tests for Oblivious RAM (Path ORAM)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_oram_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPathOram(unittest.TestCase):
    def test_read_write_consistency_under_random_workload(self) -> None:
        oram = poc.PathOram(num_blocks=64, bucket_size=4, seed=17)
        rng = random.Random(18)
        oracle: dict[int, str] = {}
        for step in range(300):
            bid = rng.randrange(64)
            if step < 64 or rng.random() < 0.5:
                val = f"payload-{step}-{bid}"
                oram.access("write", bid, val)
                oracle[bid] = val
            else:
                got = oram.access("read", bid)
                self.assertEqual(got, oracle.get(bid))
        for bid, expected in oracle.items():
            self.assertEqual(oram.access("read", bid), expected)

    def test_hotspot_access_pattern_is_leaf_uniform(self) -> None:
        oram = poc.PathOram(num_blocks=16, bucket_size=4, seed=99)
        for i in range(400):
            oram.access("write", 0, f"v{i}")
        tvd = poc._uniformity_tvd(oram.leaf_access_hist)
        self.assertLess(tvd, 0.2)

    def test_uniform_noise_level_explains_measured_tvd(self) -> None:
        # Two draws over two bins: TVD is 1/2 when they agree (half the time), else 0.
        self.assertAlmostEqual(poc.expected_uniform_tvd(2, 2), 0.25)
        noise = poc.expected_uniform_tvd(640, 32)
        oram = poc.PathOram(num_blocks=32, bucket_size=4, seed=303)
        for i in range(640):
            oram.access("write", 0, f"v{i}")
        self.assertLess(poc._uniformity_tvd(oram.leaf_access_hist), 1.4 * noise)

    def test_larger_buckets_shrink_the_average_stash(self) -> None:
        small = poc.measure_stash(2, seeds=6)["mean_max_stash"]
        large = poc.measure_stash(4, seeds=6)["mean_max_stash"]
        self.assertGreater(small, 2.0 * large)


if __name__ == "__main__":
    unittest.main()
