#!/usr/bin/env python3
"""ML Theory: Neural Tangent Kernel (NTK) Infinite-Width Limit & Lazy Training Regime.

Implements:
1. Two-layer ReLU MLP in NTK parameterization:
     f_theta(x) = (1 / sqrt(m)) * sum_{r=1}^m a_r * ReLU(w_r^T x)
   with exact analytical parameter gradients (nabla_W f, nabla_a f) and empirical NTK
     Theta_m(x_i, x_j) = <nabla_theta f(x_i), nabla_theta f(x_j)>.
2. Closed-form infinite-width analytic ReLU NTK on unit-sphere inputs (Jacot et al. 2018):
     Theta_inf(x, x') = (1/(2*pi)) * [2*rho*(pi - arccos(rho)) + sqrt(1 - rho^2)]
   where rho = <x, x'> (sum of first-layer and second-layer NTK terms).
3. Empirical verification across widths m in {16, 64, 256, 1024}:
   - Finite-width NTK concentrates to Theta_inf at rate O(1/sqrt(m)).
   - Relative kernel drift ||Theta_m(T) - Theta_m(0)||_F / ||Theta_m(0)||_F during gradient
     descent vanishes as m -> infinity (the Lazy Training Regime).
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import line_chart


def _dot(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def analytic_relu_ntk(xs: List[List[float]]) -> List[List[float]]:
    """Exact infinite-width 2-layer ReLU NTK for unit-norm inputs x in S^{d-1}."""
    n = len(xs)
    mat = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            rho = max(-1.0, min(1.0, _dot(xs[i], xs[j])))
            theta = math.acos(rho)
            # Second-layer contribution (NNGP): (rho*(pi - theta) + sqrt(1 - rho^2)) / (2*pi)
            # First-layer contribution: rho * (pi - theta) / (2*pi)
            nngp = (rho * (math.pi - theta) + math.sqrt(max(0.0, 1.0 - rho * rho))) / (2.0 * math.pi)
            first_layer = rho * (math.pi - theta) / (2.0 * math.pi)
            mat[i][j] = nngp + first_layer
    return mat


def _frob_norm(mat: List[List[float]]) -> float:
    return math.sqrt(sum(v * v for row in mat for v in row))


def _rel_frob_diff(a: List[List[float]], b: List[List[float]]) -> float:
    diff = [[a[i][j] - b[i][j] for j in range(len(a))] for i in range(len(a))]
    return _frob_norm(diff) / max(_frob_norm(b), 1e-12)


class TwoLayerNtkNet:
    """Two-layer ReLU MLP in NTK parameterization (1/sqrt(m))."""

    def __init__(self, d: int, width: int, rng: random.Random) -> None:
        self.d = d
        self.m = width
        self.scale = 1.0 / math.sqrt(width)
        self.w: List[List[float]] = [[rng.gauss(0.0, 1.0) for _ in range(d)] for _ in range(width)]
        self.a: List[float] = [rng.gauss(0.0, 1.0) for _ in range(width)]

    def forward(self, x: List[float]) -> float:
        total = 0.0
        for r in range(self.m):
            pre = _dot(self.w[r], x)
            if pre > 0.0:
                total += self.a[r] * pre
        return self.scale * total

    def empirical_ntk(self, xs: List[List[float]]) -> List[List[float]]:
        """Exact empirical NTK matrix Theta_m(x_i, x_j) = <grad f(x_i), grad f(x_j)>."""
        n = len(xs)
        # Precompute ReLU activations and indicators per sample
        acts: List[List[float]] = []
        inds: List[List[float]] = []
        for x in xs:
            act_row = []
            ind_row = []
            for r in range(self.m):
                pre = _dot(self.w[r], x)
                if pre > 0.0:
                    act_row.append(pre)
                    ind_row.append(1.0)
                else:
                    act_row.append(0.0)
                    ind_row.append(0.0)
            acts.append(act_row)
            inds.append(ind_row)

        k_mat = [[0.0] * n for _ in range(n)]
        inv_m = 1.0 / self.m
        for i in range(n):
            for j in range(i, n):
                xij = _dot(xs[i], xs[j])
                s_a = 0.0
                s_w = 0.0
                ai, aj = acts[i], acts[j]
                ii, ij = inds[i], inds[j]
                for r in range(self.m):
                    s_a += ai[r] * aj[r]
                    if ii[r] and ij[r]:
                        s_w += self.a[r] * self.a[r]
                val = inv_m * (s_a + s_w * xij)
                k_mat[i][j] = val
                k_mat[j][i] = val
        return k_mat

    def loss(self, xs: List[List[float]], ys: List[float]) -> float:
        return sum(0.5 * (self.forward(x) - y) ** 2 for x, y in zip(xs, ys)) / len(xs)

    def gd_step(self, xs: List[List[float]], ys: List[float], lr: float) -> float:
        """One full-batch gradient descent step on 0.5/n * sum (f(x_i) - y_i)^2.

        Returns the loss before the step."""
        n = len(xs)
        grad_w = [[0.0] * self.d for _ in range(self.m)]
        grad_a = [0.0] * self.m
        loss = 0.0
        for x, y in zip(xs, ys):
            pred = self.forward(x)
            err = pred - y
            loss += 0.5 * err * err / n
            coeff = (err / n) * self.scale
            for r in range(self.m):
                pre = _dot(self.w[r], x)
                if pre > 0.0:
                    grad_a[r] += coeff * pre
                    ar_c = coeff * self.a[r]
                    for k in range(self.d):
                        grad_w[r][k] += ar_c * x[k]
        for r in range(self.m):
            self.a[r] -= lr * grad_a[r]
            for k in range(self.d):
                self.w[r][k] -= lr * grad_w[r][k]
        return loss


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)

    # 8 unit-circle data points in R^2 with smooth target y = sin(2*angle)
    n_pts = 8
    xs = [[math.cos(2.0 * math.pi * i / n_pts), math.sin(2.0 * math.pi * i / n_pts)] for i in range(n_pts)]
    ys = [math.sin(4.0 * math.pi * i / n_pts) for i in range(n_pts)]
    theta_inf = analytic_relu_ntk(xs)

    widths = [16, 64, 256, 1024]
    init_err_list: List[float] = []
    drift_list: List[float] = []
    bench: Dict[str, Dict[str, float]] = {}

    for m in widths:
        net = TwoLayerNtkNet(d=2, width=m, rng=random.Random(2026 + m))
        k0 = net.empirical_ntk(xs)
        init_err = _rel_frob_diff(k0, theta_inf)
        loss0 = 0.0
        for step in range(25):
            loss = net.gd_step(xs, ys, lr=0.4)
            if step == 0:
                loss0 = loss
        loss_end = net.loss(xs, ys)
        k_end = net.empirical_ntk(xs)
        drift = _rel_frob_diff(k_end, k0)
        init_err_list.append(round(init_err, 4))
        drift_list.append(round(drift, 4))
        bench[f"m={m}"] = {
            "init_rel_error_to_ntk_inf": round(init_err, 4),
            "kernel_drift_after_25_gd": round(drift, 4),
            "loss_start": round(loss0, 4),
            "loss_end": round(loss_end, 4),
        }

    line_chart(
        title="Finite-Width NTK Convergence to Infinite-Width Limit Theta_inf",
        subtitle="Relative Frobenius error ||Theta_m(0) - Theta_inf||_F / ||Theta_inf||_F decays as O(1/sqrt(m))",
        x_labels=[f"m={m}" for m in widths],
        series=[("Init Error to Theta_inf", init_err_list)],
        y_label="Relative Frobenius Error",
        out_path=out_dir / "ntk_width_convergence.svg",
    )

    line_chart(
        title="Lazy Training Regime: NTK Drift During Gradient Descent vs. Width",
        subtitle="Relative kernel drift ||Theta_m(T) - Theta_m(0)||_F / ||Theta_m(0)||_F vanishes as width grows",
        x_labels=[f"m={m}" for m in widths],
        series=[("NTK Drift (25 GD steps)", drift_list)],
        y_label="Relative Kernel Drift",
        out_path=out_dir / "ntk_lazy_training_drift.svg",
    )

    return {"benchmarks": bench}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
