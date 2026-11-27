"""Unit tests for PhD-Y2: Ring AllReduce Collective Communication."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("ml_allreduce_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRingAllReduce(unittest.TestCase):
    def test_ring_allreduce_exact_numerical_equivalence(self) -> None:
        rng = random.Random(42)
        for p in (2, 4, 8):
            n = p * 7
            ranks = [[rng.uniform(-10.0, 10.0) for _ in range(n)] for _ in range(p)]
            expected = [sum(ranks[r][i] for r in range(p)) for i in range(n)]
            out, steps, sent = poc.ring_allreduce_numerical(ranks)
            self.assertEqual(steps, 2 * (p - 1))
            self.assertEqual(sent, 2 * (p - 1) * (n // p))
            for r in range(p):
                for i in range(n):
                    self.assertAlmostEqual(out[r][i], expected[i], places=10)

    def test_tree_beats_ring_on_small_msg_and_ring_beats_ps_on_large(self) -> None:
        # Small 16 KB message at P=32: latency dominates, Tree < Ring
        self.assertLess(poc.hockney_time_us("TREE", 32, 16 * 1024), poc.hockney_time_us("RING", 32, 16 * 1024))
        # Large 64 MB message at P=32: bandwidth dominates, Ring << PS
        self.assertLess(
            poc.hockney_time_us("RING", 32, 64 * 1024 * 1024) * 15,
            poc.hockney_time_us("PS", 32, 64 * 1024 * 1024),
        )


if __name__ == "__main__":
    unittest.main()
