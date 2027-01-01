"""Unit tests for Masters-Y1 Module 17: Bayesian Inference (MCMC vs. HMC)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m17_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestBayesianMCMC(unittest.TestCase):
    def test_hmc_achieves_much_higher_ess_than_rwmh(self) -> None:
        rw_s, rw_acc = poc.sample_rwmh(n_samples=1000, burn_in=200, seed=7)
        hmc_s, hmc_acc = poc.sample_hmc(n_samples=1000, burn_in=200, seed=7)
        rw_sum = poc.summarize_chain(rw_s, rw_acc)
        hmc_sum = poc.summarize_chain(hmc_s, hmc_acc)
        self.assertGreater(float(hmc_sum["ess_q1"]), float(rw_sum["ess_q1"]) * 5.0)

    def test_hmc_recovers_posterior_mean_variance_and_correlation(self) -> None:
        hmc_s, hmc_acc = poc.sample_hmc(n_samples=1500, burn_in=200, seed=19)
        hmc_sum = poc.summarize_chain(hmc_s, hmc_acc)
        self.assertLess(abs(float(hmc_sum["est_mean_q1"])), 0.15)
        self.assertAlmostEqual(float(hmc_sum["est_var_q1"]), 1.0, delta=0.25)
        self.assertAlmostEqual(float(hmc_sum["est_corr"]), poc.RHO, delta=0.06)
        self.assertGreater(hmc_acc, 70.0)

    def test_ess_of_a_slowly_mixing_chain_is_not_overstated(self) -> None:
        # AR(1) with phi = 0.98 has tau = (1 + phi) / (1 - phi) = 99 exactly
        rng = random.Random(1)
        xs, x = [], 0.0
        for _ in range(10000):
            x = 0.98 * x + rng.gauss(0.0, 1.0)
            xs.append(x)
        self.assertAlmostEqual(poc.effective_sample_size(xs), 10000 / 99, delta=35)
        self.assertEqual(poc.effective_sample_size([2.0] * 50), 1.0)


if __name__ == "__main__":
    unittest.main()
