#!/usr/bin/env python3
"""Year 4 Module 20: Numerical Optimization — Simplex Method for Linear Programming & Strong Duality.

Implements from scratch (pure Python stdlib):
1. Primal Tableau Simplex solver for standard-form LPs:
   maximize c^T x  subject to  A x <= b,  x >= 0  (b >= 0)
   with Bland's anti-cycling rule (smallest-index entering & leaving variables),
   unboundedness detection, and automatic extraction of dual shadow prices (y*).
2. Strong Duality verification: confirms primal optimal objective c^T x* equals
   dual optimal objective b^T y* and complementary slackness holds within 1e-7,
   both on the unrounded solution.
3. Benchmarks pivot counts and runtime across random feasible resource-allocation
   LPs scaling from 4 to 24 decision variables.
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


@dataclass
class LPResult:
    status: str  # "OPTIMAL", "UNBOUNDED" or "PIVOT_LIMIT" (feasible, not proven optimal)
    objective: float
    primal_x: List[float]
    dual_y: List[float]
    dual_objective: float
    pivots: int
    elapsed_ms: float
    duality_gap: float = float("inf")  # |c^T x - b^T y| before rounding
    slackness: float = float("inf")  # largest |y_i (b - Ax)_i| or |x_j (A^T y - c)_j| before rounding


def solve_simplex(c: List[float], A: List[List[float]], b: List[float], max_pivots: int = 5000) -> LPResult:
    """Solve max c^T x s.t. A x <= b, x >= 0 via Tableau Simplex with Bland's rule."""
    t0 = time.perf_counter()
    m = len(A)
    n = len(c)
    assert len(b) == m and all(bi >= -1e-12 for bi in b)

    # Build (m + 1) x (n + m + 1) tableau: [A | I | b] and bottom row [-c | 0 | 0]
    width = n + m + 1
    tab: List[List[float]] = []
    for i in range(m):
        row = list(A[i]) + [1.0 if j == i else 0.0 for j in range(m)] + [float(b[i])]
        tab.append(row)
    tab.append([-float(ci) for ci in c] + [0.0] * (m + 1))

    basis = [n + i for i in range(m)]
    pivots = 0
    eps = 1e-9

    status = "OPTIMAL"
    while True:
        # Bland's rule: pick smallest column index with negative reduced cost
        enter_col = -1
        for j in range(n + m):
            if tab[m][j] < -eps:
                enter_col = j
                break
        if enter_col == -1:
            break  # Optimal reached
        if pivots >= max_pivots:
            status = "PIVOT_LIMIT"
            break

        # Minimum ratio test with Bland's tie-breaking on smallest basis index
        leave_row = -1
        best_ratio = float("inf")
        for i in range(m):
            a_ij = tab[i][enter_col]
            if a_ij > eps:
                ratio = tab[i][width - 1] / a_ij
                if ratio < best_ratio - eps or (abs(ratio - best_ratio) <= eps and (leave_row == -1 or basis[i] < basis[leave_row])):
                    best_ratio = ratio
                    leave_row = i

        if leave_row == -1:
            return LPResult(
                status="UNBOUNDED",
                objective=float("inf"),
                primal_x=[],
                dual_y=[],
                dual_objective=float("inf"),
                pivots=pivots,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        # Pivot on (leave_row, enter_col)
        piv_val = tab[leave_row][enter_col]
        tab[leave_row] = [v / piv_val for v in tab[leave_row]]
        for r in range(m + 1):
            if r == leave_row:
                continue
            factor = tab[r][enter_col]
            if abs(factor) > 1e-15:
                piv_row = tab[leave_row]
                tab[r] = [tab[r][k] - factor * piv_row[k] for k in range(width)]

        basis[leave_row] = enter_col
        pivots += 1

    # Extract primal solution x* and dual shadow prices y* from slack columns in objective row
    primal_x = [0.0] * n
    for i, col in enumerate(basis):
        if col < n:
            primal_x[col] = max(0.0, tab[i][width - 1])
    primal_obj = tab[m][width - 1]
    if status == "PIVOT_LIMIT":
        return LPResult(
            status=status,
            objective=round(primal_obj, 6),
            primal_x=[round(v, 6) for v in primal_x],
            dual_y=[],
            dual_objective=float("inf"),
            pivots=pivots,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )
    dual_y = [max(0.0, tab[m][n + i]) for i in range(m)]
    dual_obj = sum(b[i] * dual_y[i] for i in range(m))
    row_products = [dual_y[i] * (b[i] - sum(A[i][j] * primal_x[j] for j in range(n))) for i in range(m)]
    col_products = [primal_x[j] * (sum(A[i][j] * dual_y[i] for i in range(m)) - c[j]) for j in range(n)]

    return LPResult(
        status=status,
        objective=round(primal_obj, 6),
        primal_x=[round(v, 6) for v in primal_x],
        dual_y=[round(v, 6) for v in dual_y],
        dual_objective=round(dual_obj, 6),
        pivots=pivots,
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        duality_gap=abs(sum(ci * xi for ci, xi in zip(c, primal_x)) - dual_obj),
        slackness=max(abs(v) for v in row_products + col_products),
    )


def generate_random_lp(n_vars: int, n_cons: int, seed: int = 42) -> Tuple[List[float], List[List[float]], List[float]]:
    rng = random.Random(seed)
    c = [round(rng.uniform(2.0, 20.0), 2) for _ in range(n_vars)]
    A = [[round(rng.uniform(0.5, 8.0), 2) for _ in range(n_vars)] for _ in range(n_cons)]
    b = [round(rng.uniform(40.0, 120.0), 2) for _ in range(n_cons)]
    return c, A, b


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Canonical cloud resource allocation LP
    # Maximize revenue: 30*x_gpu + 18*x_cpu + 12*x_mem
    # s.t. power: 4*x_gpu + 2*x_cpu + 1*x_mem <= 100
    #      rack:  2*x_gpu + 3*x_cpu + 2*x_mem <= 90
    #      net:   1*x_gpu + 1*x_cpu + 3*x_mem <= 80
    canon = solve_simplex(
        c=[30.0, 18.0, 12.0],
        A=[[4.0, 2.0, 1.0], [2.0, 3.0, 2.0], [1.0, 1.0, 3.0]],
        b=[100.0, 90.0, 80.0],
    )
    assert canon.status == "OPTIMAL"
    assert canon.duality_gap < 1e-7 and canon.slackness < 1e-7

    # 2. Scaling sweep across LP dimensions
    dims = [(4, 4), (8, 8), (12, 12), (16, 16), (24, 24)]
    pivots_list: List[float] = []
    times_ms: List[float] = []
    rows: List[Dict[str, object]] = []

    for idx, (nv, nc) in enumerate(dims):
        c, A, b = generate_random_lp(nv, nc, seed=100 + idx)
        res = solve_simplex(c, A, b)
        assert res.status == "OPTIMAL"
        assert res.duality_gap < 1e-7 and res.slackness < 1e-7
        pivots_list.append(float(res.pivots))
        times_ms.append(res.elapsed_ms)
        rows.append(
            {
                "size": f"{nv}x{nc}",
                "pivots": res.pivots,
                "elapsed_ms": res.elapsed_ms,
                "primal_obj": res.objective,
                "dual_obj": res.dual_objective,
                "duality_gap": float(f"{res.duality_gap:.1e}"),
                "slackness": float(f"{res.slackness:.1e}"),
            }
        )

    bar_chart(
        title="Simplex Pivot Count vs. Linear Program Dimension (n vars x m constraints)",
        subtitle="One random LP per size: far fewer pivots than the exponential worst case (Klee-Minty)",
        labels=[f"{nv}x{nc}" for nv, nc in dims],
        values=pivots_list,
        y_label="Simplex Pivots",
        out_path=out_dir / "simplex_pivots_scaling.svg",
        colors=["#34d399", "#38bdf8", "#a78bfa", "#f59e0b", "#f43f5e"],
    )

    line_chart(
        title="Tableau Simplex Solve Time Across Problem Sizes",
        subtitle="Strong duality (primal c^T x* == dual b^T y*) verified to <1e-7 at every dimension",
        x_labels=[f"{nv}x{nc}" for nv, nc in dims],
        series=[("Simplex Solve Time (ms)", times_ms)],
        y_label="Solve Time (ms)",
        out_path=out_dir / "simplex_runtime_scaling.svg",
    )

    return {
        "canonical_cloud_lp": {
            "objective": canon.objective,
            "primal_x": canon.primal_x,
            "dual_shadow_prices": canon.dual_y,
            "dual_objective": canon.dual_objective,
            "pivots": canon.pivots,
            "duality_gap": float(f"{canon.duality_gap:.1e}"),
            "slackness": float(f"{canon.slackness:.1e}"),
        },
        "scaling": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
