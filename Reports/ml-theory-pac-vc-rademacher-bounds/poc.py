#!/usr/bin/env python3
"""ML Theory: PAC Learning, VC-Dimension vs. Empirical Rademacher Complexity Bounds.

Implements:
1. Linear halfspace classifier (Perceptron / margin ERM) on unit-sphere data in R^d.
2. Empirical Generalization Gap |err_test(h) - err_train(h)| across sample sizes
   m in {100, 250, 500, 1000, 2000} and dimensions d in {2, 8, 16, 32}.
3. Analytic VC-Dimension bound:
     eps_VC = sqrt( (8*(d+1)*ln(2*e*m/(d+1)) + 8*ln(4/delta)) / m )
4. Monte-Carlo Empirical Rademacher Complexity for norm-bounded linear predictors
   ||w||_2 <= B on ||x_i||_2 <= R:
     R_hat(S) = (B / m) * E_sigma[ || sum_i sigma_i * x_i ||_2 ]
   yielding generalization bound 2 * R_hat(S) + 3 * sqrt(ln(2/delta) / (2*m)) for the
   1-Lipschitz ramp loss min(1, max(0, 1 - y<w,x>)), which upper-bounds the 0-1 loss.
   The bound is dimension-independent on unit-norm data, but it does not cover the gap of
   the 0-1 error itself: a case with d > m shows that gap above the bound. The VC bound
   covers the 0-1 gap.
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

from scripts.svg_charts import grouped_bar_chart, line_chart


def _dot(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _norm2(v: List[float]) -> float:
    return math.sqrt(sum(x * x for x in v))


def _sample_unit_sphere(d: int, rng: random.Random) -> List[float]:
    v = [rng.gauss(0.0, 1.0) for _ in range(d)]
    nrm = _norm2(v) or 1.0
    return [x / nrm for x in v]


def generate_dataset(m: int, d: int, true_w: List[float], noise_p: float, rng: random.Random) -> List[Tuple[List[float], int]]:
    data: List[Tuple[List[float], int]] = []
    for _ in range(m):
        x = _sample_unit_sphere(d, rng)
        y = 1 if _dot(true_w, x) >= 0.0 else -1
        if rng.random() < noise_p:
            y = -y
        data.append((x, y))
    return data


def train_linear_erm(data: List[Tuple[List[float], int]], d: int, epochs: int = 8) -> List[float]:
    """Averaged Perceptron returning a unit-norm linear predictor ||w||_2 = 1."""
    w = [0.0] * d
    w_sum = [0.0] * d
    steps = 0
    for _ in range(epochs):
        for x, y in data:
            if y * _dot(w, x) <= 0.0:
                for j in range(d):
                    w[j] += y * x[j]
            for j in range(d):
                w_sum[j] += w[j]
            steps += 1
    avg = [v / max(1, steps) for v in w_sum]
    nrm = _norm2(avg) or 1.0
    return [v / nrm for v in avg]


def zero_one_error(w: List[float], data: List[Tuple[List[float], int]]) -> float:
    wrong = sum(1 for x, y in data if (1 if _dot(w, x) >= 0.0 else -1) != y)
    return wrong / len(data)


def ramp_loss(w: List[float], data: List[Tuple[List[float], int]]) -> float:
    """Mean of min(1, max(0, 1 - y<w,x>)): 1-Lipschitz in <w,x> and never below the 0-1 loss."""
    return sum(min(1.0, max(0.0, 1.0 - y * _dot(w, x))) for x, y in data) / len(data)


def vc_generalization_bound(vc_dim: int, m: int, delta: float = 0.05) -> float:
    """Classical Vapnik-Chervonenkis PAC generalization bound."""
    sauer = max(1.0, (2.0 * math.e * m) / vc_dim)
    return math.sqrt((8.0 * vc_dim * math.log(sauer) + 8.0 * math.log(4.0 / delta)) / m)


def empirical_rademacher_bound(
    xs: List[List[float]],
    weight_norm_b: float = 1.0,
    delta: float = 0.05,
    mc_draws: int = 40,
    rng: random.Random | None = None,
) -> float:
    """Bound 2*R_hat(S) + 3*sqrt(ln(2/delta)/(2m)) on the ramp-loss gap of ||w||_2 <= weight_norm_b."""
    r = rng if rng is not None else random.Random(2026)
    m = len(xs)
    d = len(xs[0])
    acc = 0.0
    for _ in range(mc_draws):
        s_vec = [0.0] * d
        for x in xs:
            sig = 1.0 if r.random() < 0.5 else -1.0
            for j in range(d):
                s_vec[j] += sig * x[j]
        acc += _norm2(s_vec)
    r_hat = (weight_norm_b / m) * (acc / mc_draws)
    return 2.0 * r_hat + 3.0 * math.sqrt(math.log(2.0 / delta) / (2.0 * m))


def zero_one_gap_when_dimension_exceeds_samples(m: int = 200, d: int = 400, seed: int = 1) -> Dict[str, float]:
    """Random labels with d > m: a halfspace fits the sample, so its 0-1 gap is about 1/2."""
    rng = random.Random(seed)
    true_w = _sample_unit_sphere(d, rng)
    train_set = generate_dataset(m, d, true_w, noise_p=0.5, rng=rng)
    test_set = generate_dataset(500, d, true_w, noise_p=0.5, rng=rng)
    w_hat = train_linear_erm(train_set, d)
    return {
        "zero_one_gap": round(zero_one_error(w_hat, test_set) - zero_one_error(w_hat, train_set), 4),
        "ramp_gap": round(ramp_loss(w_hat, test_set) - ramp_loss(w_hat, train_set), 4),
        "rademacher_bound": round(empirical_rademacher_bound([x for x, _ in train_set], rng=rng), 4),
        "vc_bound": round(vc_generalization_bound(d + 1, m), 4),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)

    # 1. Sample size sweep at d = 8 (VC dim = d + 1 = 9)
    d_fixed = 8
    true_w = _sample_unit_sphere(d_fixed, rng)
    test_set = generate_dataset(2000, d_fixed, true_w, noise_p=0.05, rng=rng)
    ms = [100, 250, 500, 1000, 2000]
    gaps: List[float] = []
    ramp_gaps: List[float] = []
    rad_bounds: List[float] = []
    vc_bounds: List[float] = []
    m_bench: Dict[str, Dict[str, float]] = {}

    for m in ms:
        train_set = generate_dataset(m, d_fixed, true_w, noise_p=0.05, rng=rng)
        w_hat = train_linear_erm(train_set, d_fixed)
        gap = abs(zero_one_error(w_hat, test_set) - zero_one_error(w_hat, train_set))
        ramp_gap = abs(ramp_loss(w_hat, test_set) - ramp_loss(w_hat, train_set))
        rad = empirical_rademacher_bound([x for x, _ in train_set], rng=rng)
        vc = vc_generalization_bound(d_fixed + 1, m)
        gaps.append(round(gap, 4))
        ramp_gaps.append(round(ramp_gap, 4))
        rad_bounds.append(round(rad, 4))
        vc_bounds.append(round(vc, 4))
        m_bench[f"m={m}"] = {
            "empirical_gap": round(gap, 4),
            "ramp_loss_gap": round(ramp_gap, 4),
            "rademacher_bound": round(rad, 4),
            "vc_bound": round(vc, 4),
        }

    # 2. Dimension sweep at m = 500: VC grows as sqrt(d), Rademacher stays dimension-independent!
    dims = [2, 8, 16, 32]
    vc_by_d: List[float] = []
    rad_by_d: List[float] = []
    d_bench: Dict[str, Dict[str, float]] = {}
    for d in dims:
        xs = [_sample_unit_sphere(d, rng) for _ in range(500)]
        rad = round(empirical_rademacher_bound(xs, rng=rng), 3)
        vc = round(vc_generalization_bound(d + 1, 500), 3)
        rad_by_d.append(rad)
        vc_by_d.append(vc)
        d_bench[f"d={d}"] = {"rademacher_bound": rad, "vc_bound": vc}

    line_chart(
        title="Generalization Gap vs. PAC Bounds (d=8, delta=0.05)",
        subtitle="The VC bound covers the 0-1 error gap; the Rademacher bound covers the ramp-loss gap",
        x_labels=[f"m={m}" for m in ms],
        series=[
            ("VC-Dimension Bound (0-1 loss)", vc_bounds),
            ("Rademacher Bound (ramp loss)", rad_bounds),
            ("0-1 Error |test - train|", gaps),
            ("Ramp Loss |test - train|", ramp_gaps),
        ],
        y_label="Generalization Gap / Upper Bound",
        out_path=out_dir / "pac_vc_vs_rademacher_m.svg",
    )

    grouped_bar_chart(
        title="Dimension Dependence at m=500: VC Bound O(sqrt(d)) vs. Rademacher O(1)",
        subtitle="On unit-norm data ||x||_2=1, ||w||_2=1, Rademacher complexity is dimension-free",
        categories=[f"d={d}" for d in dims],
        series=[("VC-Dimension Bound", vc_by_d), ("Rademacher Bound", rad_by_d)],
        y_label="Upper Bound on Generalization Gap",
        out_path=out_dir / "vc_vs_rademacher_dim.svg",
    )

    return {
        "sample_size_sweep_d8": m_bench,
        "dimension_sweep_m500": d_bench,
        "random_labels_m200_d400": zero_one_gap_when_dimension_exceeds_samples(),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
