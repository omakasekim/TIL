"""Unit tests for Master's Year 2: Lossless Speculative Decoding."""

from __future__ import annotations

import importlib.util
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
        self.assertGreater(high["wall_clock_speedup_x"], 3.0)
        self.assertGreater(high["wall_clock_speedup_x"], low["wall_clock_speedup_x"] * 2.0)


if __name__ == "__main__":
    unittest.main()
