"""Unit tests for Masters-Y1 Module 20: Streaming Algorithms."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from collections import Counter
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m20_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestStreamingAlgorithms(unittest.TestCase):
    def test_misra_gries_error_guarantee_n_over_k(self) -> None:
        stream = poc.generate_zipf_stream(n_events=10_000, vocab=500, s=1.2, seed=5)
        exact = Counter(stream)
        k = 50
        mg = poc.MisraGries(k=k)
        for x in stream:
            mg.add(x)
        bound = len(stream) / k
        for item, true_cnt in exact.most_common(10):
            est = mg.estimate(item)
            self.assertLessEqual(est, true_cnt)
            self.assertGreaterEqual(est, true_cnt - bound)

    def test_count_min_sketch_never_underestimates(self) -> None:
        stream = poc.generate_zipf_stream(n_events=8000, vocab=400, s=1.1, seed=9)
        exact = Counter(stream)
        cms = poc.CountMinSketch(width=256, depth=4)
        for x in stream:
            cms.add(x)
        for item, true_cnt in exact.most_common(20):
            self.assertGreaterEqual(cms.estimate(item), true_cnt)

    def test_count_min_rows_do_not_collide_together(self) -> None:
        stream = poc.generate_zipf_stream(n_events=8000, vocab=1000, s=1.2, seed=9)
        exact = Counter(stream)
        total_error = {}
        for depth in (1, 4):
            cms = poc.CountMinSketch(width=128, depth=depth)
            for x in stream:
                cms.add(x)
            total_error[depth] = sum(cms.estimate(x) - exact[x] for x in exact)
        self.assertLess(total_error[4], total_error[1] * 0.5)

    def test_reservoir_sampling_uniform_inclusion(self) -> None:
        counts = Counter()
        trials = 600
        for sd in range(trials):
            rs = poc.ReservoirSampler(k=2, seed=sd)
            for x in range(10):
                rs.add(x)
            for x in rs.reservoir:
                counts[x] += 1
        # Expected count per item = 600 * (2/10) = 120
        for x in range(10):
            self.assertGreater(counts[x], 80)
            self.assertLess(counts[x], 165)


if __name__ == "__main__":
    unittest.main()
