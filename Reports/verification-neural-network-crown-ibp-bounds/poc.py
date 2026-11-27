#!/usr/bin/env python3
"""Formal Neural Network Verification: IBP, CROWN & CROWN-IBP Robustness Bounds.

Implements:
1. Exact Interval Bound Propagation (IBP) through a multi-layer ReLU MLP for
   l_inf input perturbation balls B_inf(x0, eps).
2. CROWN (Linear Relaxation-based Perturbation Analysis / LiRPA): backward
   symbolic linear bound propagation through affine layers and unstable ReLU
   neurons using triangle upper relaxation y <= u/(u-l)*(x - l) and adaptive
   lower relaxation y >= alpha*x (alpha = 1 if u > -l else 0).
3. Hybrid CROWN-IBP: computes fast IBP intermediate pre-activation bounds and
   tightens the final output margin via backward CROWN back-substitution.
4. Benchmarks bound tightness (average output interval width) and certified
   robustness rate across perturbation radii eps.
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

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class LinearLayer:
    weights: List[List[float]]  # shape [out_dim][in_dim]
    bias: List[float]           # shape [out_dim]


def forward_mlp(layers: Sequence[LinearLayer], x: Sequence[float]) -> List[float]:
    cur = list(x)
    for idx, layer in enumerate(layers):
        nxt = [
            sum(w * v for w, v in zip(row, cur)) + b
            for row, b in zip(layer.weights, layer.bias)
        ]
        if idx < len(layers) - 1:
            nxt = [max(0.0, v) for v in nxt]
        cur = nxt
    return cur


def ibp_bounds(
    layers: Sequence[LinearLayer],
    x0: Sequence[float],
    eps: float,
) -> Tuple[List[Tuple[List[float], List[float]]], List[float], List[float]]:
    """Forward Interval Bound Propagation returning all pre-activation (l, u) pairs and final (lb, ub)."""
    lo = [v - eps for v in x0]
    hi = [v + eps for v in x0]
    pre_bounds: List[Tuple[List[float], List[float]]] = []

    for idx, layer in enumerate(layers):
        next_lo: List[float] = []
        next_hi: List[float] = []
        for row, b in zip(layer.weights, layer.bias):
            l_acc = b
            u_acc = b
            for w, xl, xu in zip(row, lo, hi):
                if w >= 0.0:
                    l_acc += w * xl
                    u_acc += w * xu
                else:
                    l_acc += w * xu
                    u_acc += w * xl
            next_lo.append(l_acc)
            next_hi.append(u_acc)
        pre_bounds.append((next_lo, next_hi))
        if idx < len(layers) - 1:
            lo = [max(0.0, v) for v in next_lo]
            hi = [max(0.0, v) for v in next_hi]
        else:
            lo, hi = next_lo, next_hi

    return pre_bounds, lo, hi


def _relu_relaxation(l: float, u: float) -> Tuple[float, float, float, float]:
    """Return (alpha_L, beta_L, alpha_U, beta_U) such that:
    alpha_L * x + beta_L <= ReLU(x) <= alpha_U * x + beta_U for x in [l, u].
    """
    if l >= 0.0:
        return 1.0, 0.0, 1.0, 0.0
    if u <= 0.0:
        return 0.0, 0.0, 0.0, 0.0
    # Unstable neuron: l < 0 < u
    slope_u = u / (u - l)
    bias_u = -l * slope_u
    # Adaptive CROWN lower bound minimizing triangle area
    slope_l = 1.0 if u > -l else 0.0
    return slope_l, 0.0, slope_u, bias_u


def _crown_backsubstitute(
    layers: Sequence[LinearLayer],
    pre_bounds: Sequence[Tuple[List[float], List[float]]],
    target_layer: int,
    x0: Sequence[float],
    eps: float,
) -> Tuple[List[float], List[float]]:
    """Backward CROWN linear relaxation from `target_layer` back to input x in [x0-eps, x0+eps]."""
    out_dim = len(layers[target_layer].bias)
    # Start with identity linear spec for lower and upper bounds at target_layer
    a_lo = [[1.0 if i == j else 0.0 for j in range(out_dim)] for i in range(out_dim)]
    a_hi = [[1.0 if i == j else 0.0 for j in range(out_dim)] for i in range(out_dim)]
    b_lo = [0.0] * out_dim
    b_hi = [0.0] * out_dim

    for k in range(target_layer, -1, -1):
        layer = layers[k]
        in_dim = len(layer.weights[0])
        mid_dim = len(layer.bias)

        # Fold affine layer k: y = W_k * z + bias_k
        new_a_lo = [[0.0] * in_dim for _ in range(out_dim)]
        new_a_hi = [[0.0] * in_dim for _ in range(out_dim)]
        for i in range(out_dim):
            b_lo[i] += sum(a_lo[i][m] * layer.bias[m] for m in range(mid_dim))
            b_hi[i] += sum(a_hi[i][m] * layer.bias[m] for m in range(mid_dim))
            for j in range(in_dim):
                new_a_lo[i][j] = sum(a_lo[i][m] * layer.weights[m][j] for m in range(mid_dim))
                new_a_hi[i][j] = sum(a_hi[i][m] * layer.weights[m][j] for m in range(mid_dim))
        a_lo, a_hi = new_a_lo, new_a_hi

        if k > 0:
            # Propagate backwards through ReLU after layer k-1 using pre_bounds[k-1]
            pre_l, pre_u = pre_bounds[k - 1]
            rel = [_relu_relaxation(l_v, u_v) for l_v, u_v in zip(pre_l, pre_u)]
            for i in range(out_dim):
                for j in range(in_dim):
                    al, bl, au, bu = rel[j]
                    # For lower bound: positive coeff uses lower line, negative coeff uses upper line
                    c_lo = a_lo[i][j]
                    if c_lo >= 0.0:
                        a_lo[i][j] = c_lo * al
                        b_lo[i] += c_lo * bl
                    else:
                        a_lo[i][j] = c_lo * au
                        b_lo[i] += c_lo * bu
                    # For upper bound: positive coeff uses upper line, negative coeff uses lower line
                    c_hi = a_hi[i][j]
                    if c_hi >= 0.0:
                        a_hi[i][j] = c_hi * au
                        b_hi[i] += c_hi * bu
                    else:
                        a_hi[i][j] = c_hi * al
                        b_hi[i] += c_hi * bl

    # Concretize over l_inf ball: min/max (a . x + b) = a . x0 +/- eps * ||a||_1 + b
    final_lo = [
        sum(a_lo[i][j] * x0[j] for j in range(len(x0))) - eps * sum(abs(v) for v in a_lo[i]) + b_lo[i]
        for i in range(out_dim)
    ]
    final_hi = [
        sum(a_hi[i][j] * x0[j] for j in range(len(x0))) + eps * sum(abs(v) for v in a_hi[i]) + b_hi[i]
        for i in range(out_dim)
    ]
    return final_lo, final_hi


def crown_full_bounds(
    layers: Sequence[LinearLayer],
    x0: Sequence[float],
    eps: float,
) -> Tuple[List[float], List[float]]:
    """Full CROWN: uses CROWN back-substitution at every intermediate layer as well as output."""
    pre_bounds: List[Tuple[List[float], List[float]]] = []
    for k in range(len(layers)):
        lk, uk = _crown_backsubstitute(layers, pre_bounds, k, x0, eps)
        pre_bounds.append((lk, uk))
    return pre_bounds[-1]


def crown_ibp_bounds(
    layers: Sequence[LinearLayer],
    x0: Sequence[float],
    eps: float,
) -> Tuple[List[float], List[float]]:
    """CROWN-IBP: fast IBP for intermediate ReLU bounds + CROWN back-substitution for final logits."""
    pre_bounds, _, _ = ibp_bounds(layers, x0, eps)
    return _crown_backsubstitute(layers, pre_bounds, len(layers) - 1, x0, eps)


def make_mlp(dims: Sequence[int], seed: int = 2026) -> List[LinearLayer]:
    rng = random.Random(seed)
    layers: List[LinearLayer] = []
    for d_in, d_out in zip(dims[:-1], dims[1:]):
        scale = 1.0 / math.sqrt(d_in)
        w = [[rng.gauss(0.0, scale) for _ in range(d_in)] for _ in range(d_out)]
        b = [rng.uniform(-0.1, 0.1) for _ in range(d_out)]
        layers.append(LinearLayer(w, b))
    return layers


def is_certified(lo: Sequence[float], hi: Sequence[float], true_cls: int) -> bool:
    """Certified robust iff lower bound of true class strictly exceeds upper bound of all other classes."""
    return all(lo[true_cls] > hi[c] for c in range(len(lo)) if c != true_cls)


def run_benchmarks() -> Dict[str, object]:
    """Compare IBP, CROWN-IBP, and Full CROWN bound tightness and certified accuracy."""
    layers = make_mlp([6, 12, 12, 3], seed=2026)
    rng = random.Random(77)
    # Generate 24 test inputs with clear margin at eps=0
    samples: List[Tuple[List[float], int]] = []
    while len(samples) < 24:
        x = [rng.uniform(-1.0, 1.0) for _ in range(6)]
        logits = forward_mlp(layers, x)
        pred = max(range(len(logits)), key=lambda i: logits[i])
        sorted_l = sorted(logits, reverse=True)
        if sorted_l[0] - sorted_l[1] > 0.15:
            samples.append((x, pred))

    eps_list = [0.02, 0.05, 0.10, 0.15, 0.20]
    rows = []
    for eps in eps_list:
        ibp_cert = crown_ibp_cert = crown_cert = 0
        ibp_w = crown_ibp_w = crown_w = 0.0
        t0 = time.perf_counter()
        for x, cls in samples:
            _, ilo, ihi = ibp_bounds(layers, x, eps)
            cilo, cihi = crown_ibp_bounds(layers, x, eps)
            clo, chi = crown_full_bounds(layers, x, eps)
            ibp_cert += int(is_certified(ilo, ihi, cls))
            crown_ibp_cert += int(is_certified(cilo, cihi, cls))
            crown_cert += int(is_certified(clo, chi, cls))
            ibp_w += sum(u - l for l, u in zip(ilo, ihi)) / len(ilo)
            crown_ibp_w += sum(u - l for l, u in zip(cilo, cihi)) / len(cilo)
            crown_w += sum(u - l for l, u in zip(clo, chi)) / len(clo)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        n = len(samples)
        rows.append(
            {
                "eps": eps,
                "ibp_cert_pct": round(100.0 * ibp_cert / n, 1),
                "crown_ibp_cert_pct": round(100.0 * crown_ibp_cert / n, 1),
                "crown_cert_pct": round(100.0 * crown_cert / n, 1),
                "ibp_avg_width": round(ibp_w / n, 3),
                "crown_ibp_avg_width": round(crown_ibp_w / n, 3),
                "crown_avg_width": round(crown_w / n, 3),
                "batch_ms": round(dt_ms, 2),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Neural Network Certified Robustness: IBP vs CROWN-IBP vs Full CROWN",
        subtitle="Percentage of 24 inputs certified robust on 4-layer ReLU MLP [6->12->12->3]",
        categories=[f"eps={r['eps']:.2f}" for r in rows],
        series=[
            ("IBP", [r["ibp_cert_pct"] for r in rows]),
            ("CROWN-IBP", [r["crown_ibp_cert_pct"] for r in rows]),
            ("Full CROWN", [r["crown_cert_pct"] for r in rows]),
        ],
        y_label="Certified Robust (%)",
        out_path=charts_dir / "certified_robustness.svg",
    )
    line_chart(
        title="Output Logit Bound Width vs l_inf Perturbation Radius",
        subtitle="Lower width indicates tighter formal over-approximation",
        x_labels=[f"{r['eps']:.2f}" for r in rows],
        series=[
            ("IBP Width", [r["ibp_avg_width"] for r in rows]),
            ("CROWN-IBP Width", [r["crown_ibp_avg_width"] for r in rows]),
            ("Full CROWN Width", [r["crown_avg_width"] for r in rows]),
        ],
        y_label="Avg Output Interval Width",
        out_path=charts_dir / "bound_width_tightness.svg",
    )

    return {"samples": len(samples), "rows": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
