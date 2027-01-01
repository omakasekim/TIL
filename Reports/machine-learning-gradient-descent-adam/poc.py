#!/usr/bin/env python3
"""Year 4 Module 10: Machine Learning — Gradient Descent, Momentum, RMSProp & Adam.

Implements:
1. Pure-Python first-order optimizers from scratch:
   - Vanilla Gradient Descent (SGD)
   - Heavy-Ball Momentum
   - RMSProp (adaptive per-parameter squared-gradient moving average)
   - Adam (bias-corrected first and second moment estimates)
2. Benchmark on two canonical optimization problems:
   - Ill-conditioned anisotropic quadratic bowl (condition number kappa = 50)
   - 2D Rosenbrock banana valley f(x, y) = (1 - x)^2 + 100 * (y - x^2)^2
3. Measures loss convergence trajectories and iterations to reach target tolerance.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Callable, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


def quad_loss_grad(x: List[float]) -> Tuple[float, List[float]]:
    """Ill-conditioned quadratic: f(x0, x1) = 0.5 * (x0^2 + 50 * x1^2), kappa = 50."""
    loss = 0.5 * (x[0] * x[0] + 50.0 * x[1] * x[1])
    grad = [x[0], 50.0 * x[1]]
    return loss, grad


def rosenbrock_loss_grad(x: List[float]) -> Tuple[float, List[float]]:
    """Rosenbrock function: minimum at (1, 1) with f(1, 1) = 0."""
    a, b = 1.0, 100.0
    dx = a - x[0]
    dy = x[1] - x[0] * x[0]
    loss = dx * dx + b * dy * dy
    g0 = -2.0 * dx - 4.0 * b * x[0] * dy
    g1 = 2.0 * b * dy
    return loss, [g0, g1]


def optimize(
    method: str,
    loss_grad_fn: Callable[[List[float]], Tuple[float, List[float]]],
    x0: List[float],
    lr: float,
    steps: int = 200,
    tol: float = 1e-4,
) -> Dict[str, object]:
    """Run an optimizer and record loss trajectory + convergence step."""
    x = list(x0)
    d = len(x)
    v = [0.0] * d
    s = [0.0] * d
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    history: List[float] = []
    converged_step = steps

    for t in range(1, steps + 1):
        loss, g = loss_grad_fn(x)
        history.append(loss)
        if loss < tol and converged_step == steps:
            converged_step = t

        if method == "sgd":
            for i in range(d):
                x[i] -= lr * g[i]
        elif method == "momentum":
            for i in range(d):
                v[i] = beta1 * v[i] + g[i]
                x[i] -= lr * v[i]
        elif method == "rmsprop":
            for i in range(d):
                s[i] = 0.9 * s[i] + 0.1 * (g[i] * g[i])
                x[i] -= lr * g[i] / (math.sqrt(s[i]) + eps)
        elif method == "adam":
            for i in range(d):
                v[i] = beta1 * v[i] + (1.0 - beta1) * g[i]
                s[i] = beta2 * s[i] + (1.0 - beta2) * (g[i] * g[i])
                v_hat = v[i] / (1.0 - beta1 ** t)
                s_hat = s[i] / (1.0 - beta2 ** t)
                x[i] -= lr * v_hat / (math.sqrt(s_hat) + eps)
        else:
            raise ValueError(f"Unknown optimizer: {method}")

    final_loss, _ = loss_grad_fn(x)
    return {
        "method": method,
        "final_loss": round(final_loss, 6),
        "converged_step": converged_step,
        "final_x": [round(val, 4) for val in x],
        "history": history,
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Benchmark 1: Ill-conditioned quadratic (kappa=50) from (4.0, 2.0)
    quad_configs = [
        ("sgd", 0.035),
        ("momentum", 0.015),
        ("rmsprop", 0.15),
        ("adam", 0.25),
    ]
    quad_res = {
        m: optimize(m, quad_loss_grad, [4.0, 2.0], lr=lr, steps=150, tol=1e-3)
        for m, lr in quad_configs
    }

    sample_steps = [0, 15, 30, 50, 75, 100, 125, 149]
    line_chart(
        title="Ill-Conditioned Quadratic (kappa=50) Loss Trajectory",
        subtitle="Adam and Momentum settle; RMSProp drops fastest, then keeps oscillating along the steep axis",
        x_labels=[f"t={s}" for s in sample_steps],
        series=[
            ("SGD", [round(float(quad_res["sgd"]["history"][s]), 3) for s in sample_steps]),  # type: ignore[index]
            ("Momentum", [round(float(quad_res["momentum"]["history"][s]), 3) for s in sample_steps]),  # type: ignore[index]
            ("RMSProp", [round(float(quad_res["rmsprop"]["history"][s]), 3) for s in sample_steps]),  # type: ignore[index]
            ("Adam", [round(float(quad_res["adam"]["history"][s]), 3) for s in sample_steps]),  # type: ignore[index]
        ],
        y_label="Objective Loss f(x)",
        out_path=out_dir / "quadratic_convergence.svg",
    )

    bar_chart(
        title="Iterations to Reach Loss < 1e-3 on Ill-Conditioned Quadratic",
        subtitle="First step below 1e-3; RMSProp gets there first but does not stay (final loss 0.18)",
        labels=["SGD", "Momentum", "RMSProp", "Adam"],
        values=[float(quad_res[m]["converged_step"]) for m, _ in quad_configs],
        y_label="Iterations to Convergence (lower is better)",
        out_path=out_dir / "iterations_to_converge.svg",
        colors=["#f43f5e", "#f59e0b", "#38bdf8", "#34d399"],
    )

    # Benchmark 2: Rosenbrock valley from (-1.2, 1.0)
    rosen_adam = optimize("adam", rosenbrock_loss_grad, [-1.2, 1.0], lr=0.05, steps=1500, tol=1e-3)
    rosen_sgd = optimize("sgd", rosenbrock_loss_grad, [-1.2, 1.0], lr=0.001, steps=1500, tol=1e-3)

    return {
        "quadratic": {
            m: {k: v for k, v in r.items() if k != "history"}
            for m, r in quad_res.items()
        },
        "rosenbrock": {
            "adam": {k: v for k, v in rosen_adam.items() if k != "history"},
            "sgd": {k: v for k, v in rosen_sgd.items() if k != "history"},
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
