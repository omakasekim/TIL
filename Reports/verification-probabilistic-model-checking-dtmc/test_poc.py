"""Unit tests for Probabilistic Model Checking (DTMC / PCTL) PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_dtmc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestProbabilisticModelChecking(unittest.TestCase):
    def test_knuth_yao_die_exact_probabilities_and_expected_flips(self) -> None:
        die = poc.build_knuth_yao_die()
        for face_state in range(7, 13):
            p = poc.pctl_unbounded_reachability(die, {face_state})[0]
            self.assertAlmostEqual(p, 1.0 / 6.0, places=6)
        exp_flips = poc.pctl_expected_reward(die, set(range(7, 13)))[0]
        self.assertAlmostEqual(exp_flips, 11.0 / 3.0, places=6)
        # Gauss-Seidel converges strictly faster than Jacobi
        _, it_j = poc.pctl_reachability_iterative(die, {7}, gauss_seidel=False)
        _, it_gs = poc.pctl_reachability_iterative(die, {7}, gauss_seidel=True)
        self.assertLess(it_gs, it_j)

    def test_brp_exact_formula_match(self) -> None:
        p_loss = 0.25
        brp = poc.build_brp_dtmc(p_loss=p_loss, max_retries=4)
        p_deliv = poc.pctl_unbounded_reachability(brp, {5})[0]
        self.assertAlmostEqual(p_deliv, 1.0 - p_loss**5, places=6)

    def test_expected_reward_is_infinite_when_target_can_be_missed(self) -> None:
        # Delivery fails with probability p_loss^5, so "transmissions until delivered" has
        # no finite mean; reaching delivered or failed is certain and has one.
        brp = poc.build_brp_dtmc(p_loss=0.25, max_retries=4)
        until_delivered = poc.pctl_expected_reward(brp, {5})
        self.assertEqual(until_delivered[0], float("inf"))
        self.assertEqual(until_delivered[6], float("inf"))
        self.assertEqual(until_delivered[5], 0.0)
        until_done = poc.pctl_expected_reward(brp, {5, 6})
        self.assertAlmostEqual(until_done[0], (1 - 0.25**5) / 0.75, places=9)


if __name__ == "__main__":
    unittest.main()
