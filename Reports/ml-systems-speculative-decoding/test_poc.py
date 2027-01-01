"""Unit tests for Master's Year 2: Lossless Speculative Decoding."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("spec_dec_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSpeculativeDecoding(unittest.TestCase):
    def test_rejection_sampling_matches_target_distribution(self) -> None:
        res = poc.verify_distribution_equivalence(num_samples=15000, seed=17)
        self.assertLess(res["tvd"], 0.02)
        self.assertAlmostEqual(res["measured_alpha"], res["theoretical_alpha"], delta=0.02)

    def test_high_acceptance_rate_yields_substantial_speedup(self) -> None:
        low = poc.simulate_speculative_decoding(alpha=0.40, gamma=4, draft_cost_ratio=0.08, num_steps=800, seed=5)
        high = poc.simulate_speculative_decoding(alpha=0.90, gamma=5, draft_cost_ratio=0.08, num_steps=800, seed=5)
        self.assertGreater(high["modeled_speedup_x"], 3.0)
        self.assertGreater(high["modeled_speedup_x"], low["modeled_speedup_x"] * 2.0)

    def test_full_step_matches_exact_sequence_distribution(self) -> None:
        target = [[0.7, 0.3], [0.2, 0.8]]
        draft = [[0.5, 0.5], [0.6, 0.4]]
        rng = random.Random(3)
        n = 20000
        counts: dict[tuple[int, ...], int] = {}
        for _ in range(n):
            seq = [0]
            while len(seq) < 4:
                seq.extend(poc.speculative_decode_step(seq[-1], target, draft, 2, rng))
            key = tuple(seq[1:4])
            counts[key] = counts.get(key, 0) + 1
        tvd = 0.0
        for a in (0, 1):
            for b in (0, 1):
                for c in (0, 1):
                    exact = target[0][a] * target[a][b] * target[b][c]
                    tvd += 0.5 * abs(counts.get((a, b, c), 0) / n - exact)
        self.assertLess(tvd, 0.015)

    def test_expected_speedup_closed_form_and_best_gamma(self) -> None:
        self.assertAlmostEqual(poc.expected_speedup(0.5, 2, 0.08), 1.75 / 1.16)
        best = max(range(1, 9), key=lambda g: poc.expected_speedup(0.5, g, 0.08))
        self.assertEqual(best, 3)
        for alpha, gamma in ((0.5, 3), (0.85, 6), (0.95, 8)):
            sim = poc.simulate_speculative_decoding(alpha, gamma, 0.08, num_steps=20000, seed=1)
            exact = poc.expected_speedup(alpha, gamma, 0.08)
            self.assertAlmostEqual(sim["modeled_speedup_x"] / exact, 1.0, delta=0.02)


if __name__ == "__main__":
    unittest.main()
