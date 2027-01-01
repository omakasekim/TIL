#!/usr/bin/env python3
"""Differential Privacy: Laplace Mechanism, Gaussian Mechanism & RDP Accountant.

Implements:
1. Exact Laplace mechanism (eps-DP) with empirical vs. theoretical RMSE verification.
2. Gaussian mechanism with Rényi Differential Privacy (RDP) moment accounting:
   RDP(alpha) = alpha / (2 * sigma^2) for a single L2-sensitivity-1 query,
   summing linearly across k adaptive compositions and converting to (eps, delta)-DP via
   eps(delta) = min_{alpha > 1} (k * RDP(alpha) + log(1/delta) / (alpha - 1)).
3. Tightness comparison: Basic Composition vs. Advanced Composition (DRV10) vs. RDP
   Accountant across k = 10..500 compositions.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def sample_laplace(scale: float, rng: random.Random) -> float:
    """Inverse-CDF Laplace(0, scale) sampler using stdlib uniform."""
    u = rng.random() - 0.5
    return -scale * math.copysign(1.0, u) * math.log(max(1.0 - 2.0 * abs(u), 1e-15))


def laplace_mechanism(true_value: float, sensitivity: float, epsilon: float, rng: random.Random) -> float:
    assert sensitivity > 0 and epsilon > 0
    return true_value + sample_laplace(sensitivity / epsilon, rng)


def gaussian_single_eps(sigma: float, delta: float) -> float:
    """Classical Gaussian mechanism (eps, delta)-DP bound. It is proven for eps < 1 only."""
    return math.sqrt(2.0 * math.log(1.25 / delta)) / sigma


def compose_basic(k: int, eps0: float) -> float:
    return k * eps0


def compose_advanced(k: int, eps0: float, delta_prime: float) -> float:
    """Dwork-Rothblum-Vadhan (2010) advanced composition bound."""
    term1 = math.sqrt(2.0 * k * math.log(1.0 / delta_prime)) * eps0
    term2 = k * eps0 * (math.exp(eps0) - 1.0)
    return term1 + term2


def compose_rdp_gaussian(k: int, sigma: float, delta: float) -> float:
    """Exact RDP composition for k Gaussian queries of sensitivity 1 and noise std sigma."""
    # Optimal alpha* minimizes k * alpha / (2 * sigma^2) + log(1/delta) / (alpha - 1)
    # Closed-form derivative = 0 gives alpha* = 1 + sigma * sqrt(2 * log(1/delta) / k)
    alpha_star = 1.0 + sigma * math.sqrt(2.0 * math.log(1.0 / delta) / k)
    best = float("inf")
    candidates = [alpha_star, max(1.01, alpha_star * 0.9), alpha_star * 1.1]
    candidates.extend(float(a) for a in range(2, 128))
    for alpha in candidates:
        if alpha <= 1.0:
            continue
        rdp_total = k * alpha / (2.0 * sigma * sigma)
        eps = rdp_total + math.log(1.0 / delta) / (alpha - 1.0)
        if eps < best:
            best = eps
    return best


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)

    # 1. Privacy composition tightness across k queries
    sigma = 20.0
    delta = 1e-5
    ks = [10, 50, 100, 250, 500]
    basic_eps: List[float] = []
    adv_eps: List[float] = []
    rdp_eps: List[float] = []
    comp_table: Dict[str, Dict[str, float]] = {}

    for k in ks:
        # Allocate delta evenly for basic/advanced (k*delta0 + delta' = delta)
        delta_single = delta / (2.0 * k)
        eps0 = gaussian_single_eps(sigma, delta_single)
        b = round(compose_basic(k, eps0), 2)
        a = round(compose_advanced(k, eps0, delta / 2.0), 2)
        r = round(compose_rdp_gaussian(k, sigma, delta), 2)
        basic_eps.append(b)
        adv_eps.append(a)
        rdp_eps.append(r)
        comp_table[f"k={k}"] = {"basic": b, "advanced": a, "rdp": r}

    # 2. Laplace privacy-utility tradeoff: empirical vs theoretical RMSE (Delta f = 1)
    epsilons = [0.2, 0.5, 1.0, 2.0, 4.0]
    emp_rmse: List[float] = []
    theo_rmse: List[float] = []
    lap_table: Dict[str, Dict[str, float]] = {}
    trials = 2000
    for eps in epsilons:
        sq_err = 0.0
        for _ in range(trials):
            noisy = laplace_mechanism(100.0, sensitivity=1.0, epsilon=eps, rng=rng)
            sq_err += (noisy - 100.0) ** 2
        emp = round(math.sqrt(sq_err / trials), 3)
        theo = round(math.sqrt(2.0) / eps, 3)
        emp_rmse.append(emp)
        theo_rmse.append(theo)
        lap_table[f"eps={eps}"] = {"empirical_rmse": emp, "theoretical_rmse": theo}

    line_chart(
        title="Privacy Budget Composition Tightness (sigma = 20.0, delta = 1e-5)",
        subtitle="RDP moment accounting yields dramatically tighter epsilon bounds than Basic or Advanced Composition",
        x_labels=[f"k={k}" for k in ks],
        series=[
            ("Basic Composition", basic_eps),
            ("Advanced (DRV10)", adv_eps),
            ("RDP Accountant", rdp_eps),
        ],
        y_label="Cumulative Privacy Loss (epsilon)",
        out_path=out_dir / "dp_composition_tightness.svg",
    )

    grouped_bar_chart(
        title="Laplace Mechanism Privacy-Utility Tradeoff (Sensitivity = 1)",
        subtitle="Empirical RMSE (2,000 trials) matches theoretical sqrt(2)/epsilon across privacy budgets",
        categories=[f"eps={e}" for e in epsilons],
        series=[("Empirical RMSE", emp_rmse), ("Theoretical sqrt(2)/eps", theo_rmse)],
        y_label="Root Mean Squared Error",
        out_path=out_dir / "laplace_utility_tradeoff.svg",
    )

    return {
        "sigma": sigma,
        "delta": delta,
        "composition_bounds": comp_table,
        "laplace_rmse": lap_table,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
