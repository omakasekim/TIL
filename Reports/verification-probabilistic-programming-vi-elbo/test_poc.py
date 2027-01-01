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

    def test_all_gradient_estimators_are_unbiased(self) -> None:
        # d(ELBO)/d(mu) = E_q[d log p(x, z) / dz], and log p is quadratic in z, so the exact
        # gradient is the derivative at the mean of q.
        obs = [2.5, 3.1, 2.8, 3.4, 2.2, 2.9]
        model = poc.BayesianModel(prior_mu=0.0, prior_sigma=2.0, obs_sigma=1.0, observations=obs)
        exact = model.grad_log_joint(1.0)
        for method in ("bbvi_raw", "bbvi_cv", "pathwise"):
            grads = poc.sample_mu_gradients(model, 1.0, 0.0, method, mc_samples=4, trials=12000, seed=3)
            mean = sum(grads) / len(grads)
            var = sum((g - mean) ** 2 for g in grads) / len(grads)
            self.assertLess(abs(mean - exact), 4.0 * (var / len(grads)) ** 0.5, method)


if __name__ == "__main__":
    unittest.main()
