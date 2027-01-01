#!/usr/bin/env python3
"""Chinchilla Compute-Optimal Neural Scaling Laws & IsoFLOP Frontier Solver.

Implements:
1. Parametric Hoffmann/Chinchilla cross-entropy loss surface:
     L(N, D) = E + A / N^alpha + B / D^beta
   with empirical constants E = 1.69, A = 406.4, B = 410.7, alpha = 0.34, beta = 0.28
   under training compute constraint C = 6 * N * D.
2. Exact analytical KKT / Lagrange multiplier optimum:
     N_opt(C) = G * (C / 6)^a,   D_opt(C) = (1 / G) * (C / 6)^b
   where a = beta / (alpha + beta), b = alpha / (alpha + beta),
   G = ((alpha * A) / (beta * B))^(1 / (alpha + beta)),
   verified against numerical golden-section search along each IsoFLOP contour.
3. Compares three scaling regimes across compute budgets 10^19 .. 10^23 FLOPs:
   - Kaplan-style Over-Parameterized (4x the optimal N, under-trained tokens)
   - Chinchilla Compute-Optimal (D/N from 32 to 78 over these budgets)
   - Over-Trained (Llama-3 style, fixed D/N = 100 for cheaper serving)
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

# Hoffmann et al. (Chinchilla) empirical scaling parameters
E_IRRED = 1.69
A_COEFF = 406.4
B_COEFF = 410.7
ALPHA = 0.34
BETA = 0.28


def scaling_loss(n_params: float, d_tokens: float) -> float:
    return E_IRRED + A_COEFF / (n_params ** ALPHA) + B_COEFF / (d_tokens ** BETA)


def chinchilla_analytic_optimum(compute_flops: float) -> Tuple[float, float, float]:
    """Closed-form KKT optimum (N*, D*, L*) minimizing L(N, D) s.t. 6*N*D = C."""
    a_exp = BETA / (ALPHA + BETA)
    b_exp = ALPHA / (ALPHA + BETA)
    g_const = ((ALPHA * A_COEFF) / (BETA * B_COEFF)) ** (1.0 / (ALPHA + BETA))
    c6 = compute_flops / 6.0
    n_opt = g_const * (c6 ** a_exp)
    d_opt = (1.0 / g_const) * (c6 ** b_exp)
    return n_opt, d_opt, scaling_loss(n_opt, d_opt)


def golden_section_isoflop_min(compute_flops: float, iters: int = 80) -> Tuple[float, float, float]:
    """Numerical golden-section search over log10(N) along the 6*N*D = C contour."""
    lo = 5.0
    hi = math.log10(compute_flops / 6.0) - 5.0
    phi = (math.sqrt(5.0) - 1.0) / 2.0

    def f(log_n: float) -> float:
        n = 10.0 ** log_n
        d = compute_flops / (6.0 * n)
        return scaling_loss(n, d)

    x1 = hi - phi * (hi - lo)
    x2 = lo + phi * (hi - lo)
    f1, f2 = f(x1), f(x2)
    for _ in range(iters):
        if f1 < f2:
            hi = x2
            x2, f2 = x1, f1
            x1 = hi - phi * (hi - lo)
            f1 = f(x1)
        else:
            lo = x1
            x1, f1 = x2, f2
            x2 = lo + phi * (hi - lo)
            f2 = f(x2)
    best_log_n = 0.5 * (lo + hi)
    n_best = 10.0 ** best_log_n
    d_best = compute_flops / (6.0 * n_best)
    return n_best, d_best, scaling_loss(n_best, d_best)


def isoflop_penalty(compute_flops: float, ratio: float) -> float:
    """Extra loss (nats) of training a model of ratio * N* parameters at the same compute."""
    n_opt, _, l_opt = chinchilla_analytic_optimum(compute_flops)
    n = n_opt * ratio
    return scaling_loss(n, compute_flops / (6.0 * n)) - l_opt


def regime_allocation(compute_flops: float, regime: str) -> Tuple[float, float, float]:
    if regime == "chinchilla":
        return chinchilla_analytic_optimum(compute_flops)
    if regime == "kaplan_overparam":
        # Fixed 4x-oversized model as a stand-in for Kaplan-style allocation
        n_opt, _, _ = chinchilla_analytic_optimum(compute_flops)
        n = n_opt * 4.0
        d = compute_flops / (6.0 * n)
        return n, d, scaling_loss(n, d)
    if regime == "inference_overtrained":
        # Fixed D/N = 100 (smaller model at 1.3x to 3.1x the optimal tokens per parameter)
        n = math.sqrt(compute_flops / 600.0)
        d = 100.0 * n
        return n, d, scaling_loss(n, d)
    raise ValueError(regime)


def run_benchmark() -> Dict[str, object]:
    t0 = time.perf_counter()
    exponents = [19, 20, 21, 22, 23]
    budget_rows: List[Dict[str, object]] = []
    for exp in exponents:
        c = 10.0 ** exp
        n_an, d_an, l_an = chinchilla_analytic_optimum(c)
        n_num, _, l_num = golden_section_isoflop_min(c)
        n_kap, d_kap, l_kap = regime_allocation(c, "kaplan_overparam")
        n_inf, d_inf, l_inf = regime_allocation(c, "inference_overtrained")
        rel_err = abs(n_an - n_num) / n_an
        budget_rows.append(
            {
                "compute_label": f"1e{exp}",
                "chinchilla_N_B": round(n_an / 1e9, 3),
                "chinchilla_D_B": round(d_an / 1e9, 2),
                "tokens_per_param": round(d_an / n_an, 1),
                "chinchilla_loss": round(l_an, 4),
                "kaplan_loss": round(l_kap, 4),
                "overtrained_loss": round(l_inf, 4),
                "overtrained_N_B": round(n_inf / 1e9, 3),
                "kkt_vs_num_rel_err": round(rel_err, 9),
                "loss_num_check": round(l_num, 4),
            }
        )

    # Sample IsoFLOP contour at C = 1e21 FLOPs across N/N_opt ratios
    c_iso = 1e21
    n_star, _, _ = chinchilla_analytic_optimum(c_iso)
    ratios = [0.25, 0.5, 1.0, 2.0, 4.0, 8.0]
    iso_labels = [f"{r}x N*" for r in ratios]
    iso_losses_21 = [round(scaling_loss(n_star * r, c_iso / (6.0 * n_star * r)), 4) for r in ratios]
    n_star_22, _, _ = chinchilla_analytic_optimum(1e22)
    iso_losses_22 = [round(scaling_loss(n_star_22 * r, 1e22 / (6.0 * n_star_22 * r)), 4) for r in ratios]

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="IsoFLOP Loss Contours Around Chinchilla Optimum N*",
        subtitle="Cross-entropy loss L(N, D) along 6ND = C for C = 1e21 and 1e22 FLOPs",
        x_labels=iso_labels,
        series=[
            ("C = 1e21 FLOPs", iso_losses_21),
            ("C = 1e22 FLOPs", iso_losses_22),
        ],
        y_label="Cross-Entropy Loss (nats)",
        out_path=charts_dir / "chinchilla_isoflop_curves.svg",
    )

    grouped_bar_chart(
        title="Validation Loss by Scaling Regime Across Compute Budgets",
        subtitle="Chinchilla Compute-Optimal vs. Kaplan Over-Parameterized vs. Over-Trained (D/N=100)",
        categories=[str(r["compute_label"]) for r in budget_rows],
        series=[
            ("Chinchilla Optimal", [float(r["chinchilla_loss"]) for r in budget_rows]),
            ("Over-Trained (D/N=100)", [float(r["overtrained_loss"]) for r in budget_rows]),
            ("Kaplan (4x N*)", [float(r["kaplan_loss"]) for r in budget_rows]),
        ],
        y_label="Cross-Entropy Loss (nats)",
        out_path=charts_dir / "chinchilla_vs_overtrained_loss.svg",
    )

    return {
        "budget_rows": budget_rows,
        "isoflop_penalty_1e22": {f"{r}x": round(isoflop_penalty(1e22, r), 4) + 0.0 for r in ratios},
        "benchmark_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
