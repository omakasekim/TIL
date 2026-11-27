#!/usr/bin/env python3
"""Randomized Algorithms: Karger / Karger-Stein Min-Cut & Johnson-Lindenstrauss Projection.

Implements:
1. Karger's Randomized Edge-Contraction Algorithm (single-trial probability >= 2/(n(n-1)))
   and Karger-Stein Recursive Contraction (branching at n/sqrt(2) boosting success to Omega(1/log n))
   on a barbell graph of two K_8 cliques joined by a unique min-cut of size 3.
2. Johnson-Lindenstrauss (JL) Random Projection using i.i.d. +/- 1/sqrt(k) Rademacher
   matrices projecting 50 vectors in R^160 down to k in {10, 20, 40, 80, 120}, measuring
   mean and max pairwise Euclidean distance distortion vs. projection dimension k.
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

from scripts.svg_charts import bar_chart, line_chart

Edge = Tuple[int, int]


# ---------------------------------------------------------------------------
# 1. Karger & Karger-Stein Randomized Global Minimum Cut
# ---------------------------------------------------------------------------

def build_barbell_graph(clique_size: int = 8, bridge_edges: int = 3) -> Tuple[int, List[Edge]]:
    """Two K_m cliques connected by `bridge_edges` cross-edges (exact global min-cut = bridge_edges)."""
    n = 2 * clique_size
    edges: List[Edge] = []
    for offset in (0, clique_size):
        for i in range(clique_size):
            for j in range(i + 1, clique_size):
                edges.append((offset + i, offset + j))
    for b in range(bridge_edges):
        edges.append((b, clique_size + b))
    return n, edges


def _contract_to(n_vertices: int, edges: List[Edge], target_vertices: int, rng: random.Random) -> Tuple[int, List[Edge]]:
    """Contract random edges until `target_vertices` super-nodes remain."""
    cur_edges = list(edges)
    cur_n = n_vertices
    while cur_n > target_vertices and cur_edges:
        u, v = rng.choice(cur_edges)
        new_edges: List[Edge] = []
        for a, b in cur_edges:
            na = u if a == v else a
            nb = u if b == v else b
            if na != nb:
                new_edges.append((na, nb))
        cur_edges = new_edges
        cur_n -= 1
    return cur_n, cur_edges


def karger_single_trial(n: int, edges: List[Edge], rng: random.Random) -> int:
    _, rem = _contract_to(n, edges, 2, rng)
    return len(rem)


def karger_stein_trial(n: int, edges: List[Edge], rng: random.Random) -> int:
    """Recursive Karger-Stein fast min-cut: branch twice at ceil(1 + n/sqrt(2))."""
    if n <= 6:
        best = karger_single_trial(n, edges, rng)
        for _ in range(3):
            best = min(best, karger_single_trial(n, edges, rng))
        return best
    t = math.ceil(1.0 + n / math.sqrt(2.0))
    n1, e1 = _contract_to(n, edges, t, rng)
    n2, e2 = _contract_to(n, edges, t, rng)
    return min(karger_stein_trial(n1, e1, rng), karger_stein_trial(n2, e2, rng))


# ---------------------------------------------------------------------------
# 2. Johnson-Lindenstrauss (JL) Rademacher Random Projection
# ---------------------------------------------------------------------------

def _sq_dist(a: List[float], b: List[float]) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b))


def jl_distortion_experiment(
    n_points: int,
    orig_dim: int,
    target_dims: List[int],
    rng: random.Random,
) -> Dict[int, Dict[str, float]]:
    pts = [[rng.gauss(0.0, 1.0) for _ in range(orig_dim)] for _ in range(n_points)]
    orig_sq: List[float] = []
    for i in range(n_points):
        for j in range(i + 1, n_points):
            orig_sq.append(_sq_dist(pts[i], pts[j]))

    results: Dict[int, Dict[str, float]] = {}
    for k in target_dims:
        scale = 1.0 / math.sqrt(k)
        proj_mat = [[scale if rng.random() < 0.5 else -scale for _ in range(orig_dim)] for _ in range(k)]
        proj_pts = [[sum(row[c] * p[c] for c in range(orig_dim)) for row in proj_mat] for p in pts]

        max_eps = 0.0
        sum_eps = 0.0
        idx = 0
        for i in range(n_points):
            for j in range(i + 1, n_points):
                d_proj = _sq_dist(proj_pts[i], proj_pts[j])
                eps = abs(d_proj / orig_sq[idx] - 1.0)
                if eps > max_eps:
                    max_eps = eps
                sum_eps += eps
                idx += 1
        results[k] = {
            "mean_distortion": round(sum_eps / len(orig_sq), 4),
            "max_distortion": round(max_eps, 4),
        }
    return results


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)

    # 1. Karger vs. Karger-Stein single-trial min-cut success rate (barbell: 2x K_8 + 3 bridges)
    n_v, edges = build_barbell_graph(clique_size=8, bridge_edges=3)
    trials = 60
    karger_hits = sum(1 for _ in range(trials) if karger_single_trial(n_v, edges, rng) == 3)
    ks_hits = sum(1 for _ in range(trials) if karger_stein_trial(n_v, edges, rng) == 3)
    karger_pct = round(100.0 * karger_hits / trials, 1)
    ks_pct = round(100.0 * ks_hits / trials, 1)

    # 2. JL Random Projection distortion across k = 10..120 (from R^160, 40 points = 780 pairs)
    ks = [10, 20, 40, 80, 120]
    jl_res = jl_distortion_experiment(n_points=40, orig_dim=160, target_dims=ks, rng=rng)
    mean_d = [jl_res[k]["mean_distortion"] for k in ks]
    max_d = [jl_res[k]["max_distortion"] for k in ks]

    bar_chart(
        title="Global Min-Cut Single-Trial Success Rate (Two K_8 Cliques, Min-Cut = 3)",
        subtitle="Karger-Stein recursive branching dramatically boosts success probability over plain Karger",
        labels=["Karger Single Trial", "Karger-Stein Recursive"],
        values=[karger_pct, ks_pct],
        y_label="Exact Min-Cut Recovery (%)",
        out_path=out_dir / "karger_vs_karger_stein.svg",
        colors=["#f59e0b", "#34d399"],
    )

    line_chart(
        title="Johnson-Lindenstrauss Random Projection Distortion (R^160 -> R^k)",
        subtitle="Pairwise squared Euclidean distance distortion across 780 pairs decays as O(1/sqrt(k))",
        x_labels=[f"k={k}" for k in ks],
        series=[("Max Pairwise Distortion", max_d), ("Mean Pairwise Distortion", mean_d)],
        y_label="Relative Squared-Distance Error |d'/d - 1|",
        out_path=out_dir / "jl_projection_distortion.svg",
    )

    return {
        "mincut_benchmark": {
            "vertices": n_v,
            "true_min_cut": 3,
            "karger_success_pct": karger_pct,
            "karger_stein_success_pct": ks_pct,
        },
        "jl_distortion_r160": {f"k={k}": v for k, v in jl_res.items()},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
