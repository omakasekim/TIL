"""Unit tests for Year 4 Module 19: HyperLogLog & Count-Min Sketch."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_19_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestProbabilisticDS(unittest.TestCase):
    def test_hyperloglog_estimates_within_5_percent(self) -> None:
        hll = poc.HyperLogLog(p=12)
        for i in range(10_000):
            hll.add(f"item_{i}")
        est = hll.estimate()
        self.assertLess(abs(est - 10_000) / 10_000, 0.05)

    def test_cms_never_underestimates_and_cu_beats_standard(self) -> None:
        std = poc.CountMinSketch(width=64, depth=4, conservative=False, seed=7)
        cu = poc.CountMinSketch(width=64, depth=4, conservative=True, seed=7)
        for i in range(500):
            k = f"k_{i % 80}"
            std.add(k)
            cu.add(k)
        # Never underestimates true count
        self.assertGreaterEqual(std.query("k_0"), 7)
        self.assertGreaterEqual(cu.query("k_0"), 7)
        # Conservative update has <= standard overestimation
        self.assertLessEqual(cu.query("k_79"), std.query("k_79"))


if __name__ == "__main__":
    unittest.main()
