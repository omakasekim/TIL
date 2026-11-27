"""Unit tests for Probabilistic Programming Variational Inference (ELBO) PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_vi_elbo_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestVariationalInferenceELBO(unittest.TestCase):
    def test_pathwise_converges_to_exact_posterior(self) -> None:
        rng = random.Random(10)
        obs = [rng.gauss(3.0, 1.0) for _ in range(15)]
        model = poc.BayesianModel(prior_mu=0.0, prior_sigma=2.0, obs_sigma=1.0, observations=obs)
        post_mu, post_sig = model.exact_posterior()
        mu_hat, sig_hat, _, _ = poc.optimize_vi(model, method="pathwise", steps=140, mc_samples=12, lr=0.05, seed=7)
        kl = poc.kl_gaussians(mu_hat, sig_hat, post_mu, post_sig)
        self.assertLess(kl, 0.02)
        self.assertAlmostEqual(mu_hat, post_mu, delta=0.08)

    def test_variance_ordering_pathwise_lt_cv_lt_raw(self) -> None:
        obs = [2.5, 3.1, 2.8, 3.4, 2.2, 2.9]
        model = poc.BayesianModel(prior_mu=0.0, prior_sigma=2.0, obs_sigma=1.0, observations=obs)
        v_raw = poc.estimate_gradient_variance(model, 1.0, 0.0, "bbvi_raw", mc_samples=8, trials=80, seed=5)
        v_cv = poc.estimate_gradient_variance(model, 1.0, 0.0, "bbvi_cv", mc_samples=8, trials=80, seed=5)
        v_path = poc.estimate_gradient_variance(model, 1.0, 0.0, "pathwise", mc_samples=8, trials=80, seed=5)
        self.assertLess(v_path, v_cv)
        self.assertLess(v_cv, v_raw)


if __name__ == "__main__":
    unittest.main()
