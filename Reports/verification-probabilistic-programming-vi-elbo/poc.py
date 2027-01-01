#!/usr/bin/env python3
"""Probabilistic Programming: Variational Inference (BBVI vs Pathwise ELBO).

Implements:
1. A conjugate Bayesian Normal-Normal model with exact analytical posterior
   p(z | x_1..x_N) = N(mu_post, sigma_post^2) as ground truth.
2. Evidence Lower Bound (ELBO) maximization for mean-field Gaussian variational
   family q(z; mu, log_sigma) = N(mu, exp(log_sigma)^2) using three estimators:
   - Score-Function BBVI (REINFORCE): E[grad log q(z) * (log p(x,z) - log q(z))].
   - BBVI with a leave-one-out control variate (baseline subtraction) to cut variance.
   - Pathwise Reparameterization Trick (z = mu + sigma * eps, eps ~ N(0,1)).
3. Measures gradient estimator variance, ELBO convergence, and exact KL(q || p)
   divergence to the analytical posterior across optimization steps.
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

LOG_2PI = math.log(2.0 * math.pi)


def log_normal_pdf(x: float, mu: float, sigma: float) -> float:
    z = (x - mu) / sigma
    return -0.5 * LOG_2PI - math.log(sigma) - 0.5 * z * z


def kl_gaussians(mu_q: float, sig_q: float, mu_p: float, sig_p: float) -> float:
    """Exact KL(N(mu_q, sig_q^2) || N(mu_p, sig_p^2))."""
    return math.log(sig_p / sig_q) + (sig_q * sig_q + (mu_q - mu_p) ** 2) / (2.0 * sig_p * sig_p) - 0.5


@dataclass
class BayesianModel:
    prior_mu: float
    prior_sigma: float
    obs_sigma: float
    observations: List[float]

    def log_joint(self, z: float) -> float:
        lp = log_normal_pdf(z, self.prior_mu, self.prior_sigma)
        for x in self.observations:
            lp += log_normal_pdf(x, z, self.obs_sigma)
        return lp

    def grad_log_joint(self, z: float) -> float:
        g = -(z - self.prior_mu) / (self.prior_sigma ** 2)
        inv_var = 1.0 / (self.obs_sigma ** 2)
        for x in self.observations:
            g += (x - z) * inv_var
        return g

    def exact_posterior(self) -> Tuple[float, float]:
        prec_0 = 1.0 / (self.prior_sigma ** 2)
        prec_obs = len(self.observations) / (self.obs_sigma ** 2)
        post_var = 1.0 / (prec_0 + prec_obs)
        post_mu = post_var * (prec_0 * self.prior_mu + sum(self.observations) / (self.obs_sigma ** 2))
        return post_mu, math.sqrt(post_var)


def score_gradient(scores: List[float], weights: List[float], control_variate: bool) -> float:
    """Average score * weight, optionally with a leave-one-out baseline per sample.

    The baseline of sample i is the mean weight of the other samples. It is independent of
    score i, whose mean is zero, so the estimate stays unbiased. The mean over all samples
    would not do: it shrinks the expected gradient by the factor (1 - 1/n).
    """
    n = len(weights)
    if not control_variate:
        return sum(s * w for s, w in zip(scores, weights)) / n
    if n < 2:
        raise ValueError("The leave-one-out baseline needs at least two samples")
    total = sum(weights)
    return sum(s * (w - (total - w) / (n - 1)) for s, w in zip(scores, weights)) / n


def sample_mu_gradients(
    model: BayesianModel,
    mu: float,
    log_sig: float,
    method: str,
    mc_samples: int = 8,
    trials: int = 60,
    seed: int = 123,
) -> List[float]:
    """Draw `trials` independent estimates of d(ELBO)/d(mu)."""
    rng = random.Random(seed)
    sig = math.exp(log_sig)
    grads: List[float] = []

    for _ in range(trials):
        if method == "pathwise":
            g_mu = 0.0
            for _ in range(mc_samples):
                eps = rng.gauss(0.0, 1.0)
                z = mu + sig * eps
                # d/dmu [log p(x, z) - log q(z)] = d log p / dz (entropy is independent of mu)
                g_mu += model.grad_log_joint(z)
            grads.append(g_mu / mc_samples)
        else:
            scores = []
            weights = []
            for _ in range(mc_samples):
                z = rng.gauss(mu, sig)
                score_mu = (z - mu) / (sig * sig)
                w = model.log_joint(z) - log_normal_pdf(z, mu, sig)
                scores.append(score_mu)
                weights.append(w)
            grads.append(score_gradient(scores, weights, control_variate=method == "bbvi_cv"))
    return grads


def estimate_gradient_variance(
    model: BayesianModel,
    mu: float,
    log_sig: float,
    method: str,
    mc_samples: int = 8,
    trials: int = 60,
    seed: int = 123,
) -> float:
    """Measure empirical variance of the d(ELBO)/d(mu) gradient estimator."""
    grads = sample_mu_gradients(model, mu, log_sig, method, mc_samples, trials, seed)
    mean_g = sum(grads) / len(grads)
    return sum((g - mean_g) ** 2 for g in grads) / len(grads)


def optimize_vi(
    model: BayesianModel,
    method: str,
    steps: int = 120,
    mc_samples: int = 10,
    lr: float = 0.04,
    seed: int = 42,
) -> Tuple[float, float, List[float], float]:
    """Run stochastic variational inference (Adam-like RMSProp step) and track KL(q || p)."""
    rng = random.Random(seed)
    mu = 0.0
    log_sig = 0.5
    post_mu, post_sig = model.exact_posterior()

    kl_history: List[float] = []
    v_mu = 1e-6
    v_ls = 1e-6
    beta = 0.9
    t0 = time.perf_counter()

    for step in range(steps):
        sig = math.exp(log_sig)
        if step % 20 == 0 or step == steps - 1:
            kl_history.append(round(kl_gaussians(mu, sig, post_mu, post_sig), 5))

        if method == "pathwise":
            g_mu = 0.0
            g_ls = 0.0
            for _ in range(mc_samples):
                eps = rng.gauss(0.0, 1.0)
                z = mu + sig * eps
                dz = model.grad_log_joint(z)
                g_mu += dz
                # d(log p)/d(log_sig) + d(H(q))/d(log_sig) = dz * sig * eps + 1
                g_ls += dz * sig * eps + 1.0
            g_mu /= mc_samples
            g_ls /= mc_samples
        else:
            s_mu_list = []
            s_ls_list = []
            w_list = []
            for _ in range(mc_samples):
                z = rng.gauss(mu, sig)
                u = (z - mu) / sig
                s_mu_list.append(u / sig)
                s_ls_list.append(u * u - 1.0)
                w_list.append(model.log_joint(z) - log_normal_pdf(z, mu, sig))
            g_mu = score_gradient(s_mu_list, w_list, control_variate=method == "bbvi_cv")
            g_ls = score_gradient(s_ls_list, w_list, control_variate=method == "bbvi_cv")

        # Gradient clipping for numerical stability on high-variance REINFORCE
        g_mu = max(-25.0, min(25.0, g_mu))
        g_ls = max(-25.0, min(25.0, g_ls))

        v_mu = beta * v_mu + (1.0 - beta) * g_mu * g_mu
        v_ls = beta * v_ls + (1.0 - beta) * g_ls * g_ls
        mu += lr * g_mu / (math.sqrt(v_mu) + 1e-6)
        log_sig = max(-3.0, min(2.0, log_sig + lr * g_ls / (math.sqrt(v_ls) + 1e-6)))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return mu, math.exp(log_sig), kl_history, round(elapsed_ms, 2)


def run_benchmarks() -> Dict[str, object]:
    """Compare REINFORCE BBVI, Control-Variate BBVI, and Pathwise Reparameterization."""
    rng = random.Random(2026)
    true_z = 2.8
    obs = [rng.gauss(true_z, 1.2) for _ in range(12)]
    model = BayesianModel(prior_mu=0.0, prior_sigma=2.0, obs_sigma=1.2, observations=obs)
    post_mu, post_sig = model.exact_posterior()

    methods = [
        ("bbvi_raw", "BBVI (REINFORCE)"),
        ("bbvi_cv", "BBVI + Control Variate"),
        ("pathwise", "Pathwise (Reparam)"),
    ]
    summary = []
    kl_curves = {}
    for key, label in methods:
        grad_var = estimate_gradient_variance(model, mu=1.0, log_sig=0.0, method=key, mc_samples=8, trials=60, seed=99)
        mu_hat, sig_hat, kl_hist, ms = optimize_vi(model, method=key, steps=120, mc_samples=10, lr=0.05, seed=42)
        final_kl = kl_gaussians(mu_hat, sig_hat, post_mu, post_sig)
        summary.append(
            {
                "method": label,
                "grad_var": round(grad_var, 2),
                "mu_hat": round(mu_hat, 4),
                "sig_hat": round(sig_hat, 4),
                "final_kl": round(final_kl, 5),
                "time_ms": ms,
            }
        )
        kl_curves[label] = kl_hist

    charts_dir = Path(__file__).parent / "charts"
    bar_chart(
        title="ELBO Gradient Estimator Variance: BBVI vs Control Variate vs Pathwise",
        subtitle="Empirical variance at mu = 1, sigma = 1 with 8 samples per estimate (lower is better)",
        labels=[r["method"] for r in summary],
        values=[r["grad_var"] for r in summary],
        y_label="Var(d ELBO / d mu)",
        out_path=charts_dir / "elbo_gradient_variance.svg",
    )
    x_steps = ["0", "20", "40", "60", "80", "100", "119"]
    line_chart(
        title="Variational Inference Convergence: Exact KL(q || p) Across Steps",
        subtitle="Lower KL divergence indicates closer match to analytical Bayesian posterior",
        x_labels=x_steps,
        series=[(label, kl_curves[label]) for _, label in methods],
        y_label="KL(q || p) (nats)",
        out_path=charts_dir / "vi_kl_convergence.svg",
    )

    return {
        "exact_posterior": {"mu": round(post_mu, 4), "sigma": round(post_sig, 4)},
        "summary": summary,
        "kl_curves": kl_curves,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
