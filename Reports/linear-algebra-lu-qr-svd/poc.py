#!/usr/bin/env python3
"""Numerical Linear Algebra: Partial-Pivoting LU, Modified Gram-Schmidt QR & Jacobi SVD.

Implements from scratch (pure Python):
1. LU Decomposition with Partial Pivoting (PA = LU) and forward/backward triangular solve.
2. Classical vs. Modified Gram-Schmidt QR factorization, measuring orthogonality loss ||Q^T Q - I||_F
   on ill-conditioned Hilbert matrices.
3. One-Sided Jacobi Singular Value Decomposition (A = U Sigma V^T) with Eckart-Young rank-k
   low-rank matrix approximation error curve.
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

Matrix = List[List[float]]


def matmul(a: Matrix, b: Matrix) -> Matrix:
    m, k, n = len(a), len(a[0]), len(b[0])
    return [[sum(a[i][p] * b[p][j] for p in range(k)) for j in range(n)] for i in range(m)]


def transpose(a: Matrix) -> Matrix:
    return [[a[i][j] for i in range(len(a))] for j in range(len(a[0]))]


def frob_norm(a: Matrix) -> float:
    return math.sqrt(sum(v * v for row in a for v in row))


def mat_sub(a: Matrix, b: Matrix) -> Matrix:
    return [[a[i][j] - b[i][j] for j in range(len(a[0]))] for i in range(len(a))]


# ---------------------------------------------------------------------------
# 1. LU Decomposition with Partial Pivoting
# ---------------------------------------------------------------------------

def lu_solve(a: Matrix, b: List[float]) -> List[float]:
    n = len(a)
    u = [list(row) for row in a]
    l = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    p = list(range(n))

    # Relative to the size of A, so that scaling the system does not change the verdict
    tol = n * sys.float_info.epsilon * max(abs(v) for row in a for v in row)

    for k in range(n):
        piv = max(range(k, n), key=lambda r: abs(u[r][k]))
        if abs(u[piv][k]) <= tol:
            raise ValueError("Singular matrix")
        if piv != k:
            u[k], u[piv] = u[piv], u[k]
            p[k], p[piv] = p[piv], p[k]
            for j in range(k):
                l[k][j], l[piv][j] = l[piv][j], l[k][j]
        for i in range(k + 1, n):
            factor = u[i][k] / u[k][k]
            l[i][k] = factor
            for j in range(k, n):
                u[i][j] -= factor * u[k][j]

    # Forward substitution Ly = Pb
    y = [0.0] * n
    for i in range(n):
        y[i] = b[p[i]] - sum(l[i][j] * y[j] for j in range(i))
    # Back substitution Ux = y
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (y[i] - sum(u[i][j] * x[j] for j in range(i + 1, n))) / u[i][i]
    return x


# ---------------------------------------------------------------------------
# 2. Classical vs. Modified Gram-Schmidt QR
# ---------------------------------------------------------------------------

def qr_gram_schmidt(a: Matrix, modified: bool = True) -> Tuple[Matrix, Matrix]:
    m, n = len(a), len(a[0])
    cols = [[a[i][j] for i in range(m)] for j in range(n)]
    q_cols: List[List[float]] = []
    r = [[0.0] * n for _ in range(n)]

    for j in range(n):
        v = list(cols[j])
        if modified:
            for i in range(j):
                dot = sum(q_cols[i][k] * v[k] for k in range(m))
                r[i][j] = dot
                v = [v[k] - dot * q_cols[i][k] for k in range(m)]
        else:
            orig = list(cols[j])
            for i in range(j):
                dot = sum(q_cols[i][k] * orig[k] for k in range(m))
                r[i][j] = dot
                v = [v[k] - dot * q_cols[i][k] for k in range(m)]
        norm = math.sqrt(sum(x * x for x in v))
        r[j][j] = norm
        q_cols.append([x / norm for x in v])
    q = transpose(q_cols)
    return q, r


def orthogonality_error(q: Matrix) -> float:
    qtq = matmul(transpose(q), q)
    n = len(qtq)
    ident = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    return frob_norm(mat_sub(qtq, ident))


# ---------------------------------------------------------------------------
# 3. One-Sided Jacobi SVD (A = U Sigma V^T)
# ---------------------------------------------------------------------------

def jacobi_svd(a: Matrix, sweeps: int = 12) -> Tuple[Matrix, List[float], Matrix]:
    m, n = len(a), len(a[0])
    b = [list(row) for row in a]
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]

    for _ in range(sweeps):
        converged = True
        for p in range(n):
            for q in range(p + 1, n):
                app = sum(b[i][p] * b[i][p] for i in range(m))
                aqq = sum(b[i][q] * b[i][q] for i in range(m))
                apq = sum(b[i][p] * b[i][q] for i in range(m))
                if abs(apq) <= 1e-13 * math.sqrt(app * aqq + 1e-30):
                    continue
                converged = False
                tau = (aqq - app) / (2.0 * apq)
                t = (1.0 if tau >= 0 else -1.0) / (abs(tau) + math.sqrt(1.0 + tau * tau))
                c = 1.0 / math.sqrt(1.0 + t * t)
                s = t * c
                for i in range(m):
                    bp, bq = b[i][p], b[i][q]
                    b[i][p] = c * bp - s * bq
                    b[i][q] = s * bp + c * bq
                for i in range(n):
                    vp, vq = v[i][p], v[i][q]
                    v[i][p] = c * vp - s * vq
                    v[i][q] = s * vp + c * vq
        if converged:
            break

    sigmas = [math.sqrt(sum(b[i][j] * b[i][j] for i in range(m))) for j in range(n)]
    order = sorted(range(n), key=lambda j: sigmas[j], reverse=True)
    sigmas = [sigmas[j] for j in order]
    u = [[b[i][j] / sigmas[pos] if sigmas[pos] > 1e-15 else 0.0 for pos, j in enumerate(order)] for i in range(m)]
    v_sorted = [[v[i][j] for j in order] for i in range(n)]
    return u, sigmas, v_sorted


def low_rank_approx(u: Matrix, s: List[float], v: Matrix, k: int) -> Matrix:
    m, n = len(u), len(v)
    return [[sum(u[i][r] * s[r] * v[j][r] for r in range(k)) for j in range(n)] for i in range(m)]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    # 1. LU solve residual on a 10x10 random system
    n = 10
    a_lu = [[rng.uniform(-5, 5) for _ in range(n)] for _ in range(n)]
    x_true = [float(i + 1) for i in range(n)]
    b_lu = [sum(a_lu[i][j] * x_true[j] for j in range(n)) for i in range(n)]
    x_sol = lu_solve(a_lu, b_lu)
    lu_err = math.sqrt(sum((a - b) ** 2 for a, b in zip(x_sol, x_true)))

    # 2. CGS vs MGS orthogonality loss on ill-conditioned Hilbert matrices
    hilb_sizes = [4, 6, 8, 10]
    cgs_log_err: List[float] = []
    mgs_log_err: List[float] = []
    for hs in hilb_sizes:
        h_mat = [[1.0 / (i + j + 1) for j in range(hs)] for i in range(hs)]
        q_cgs, _ = qr_gram_schmidt(h_mat, modified=False)
        q_mgs, _ = qr_gram_schmidt(h_mat, modified=True)
        e_cgs = max(orthogonality_error(q_cgs), 1e-16)
        e_mgs = max(orthogonality_error(q_mgs), 1e-16)
        # Plot -log10(error) = digits of orthogonality preserved
        cgs_log_err.append(round(-math.log10(e_cgs), 2))
        mgs_log_err.append(round(-math.log10(e_mgs), 2))

    # 3. Jacobi SVD low-rank approximation error on 12x8 structured + noise matrix
    u_raw = [[rng.gauss(0, 1) for _ in range(3)] for _ in range(12)]
    v_raw = [[rng.gauss(0, 1) for _ in range(8)] for _ in range(3)]
    base = matmul(u_raw, v_raw)
    noisy = [[base[i][j] + rng.gauss(0, 0.15) for j in range(8)] for i in range(12)]
    u, sigmas, v = jacobi_svd(noisy, sweeps=15)
    total_norm = frob_norm(noisy)
    rel_errs = [round(frob_norm(mat_sub(noisy, low_rank_approx(u, sigmas, v, k))) / total_norm * 100.0, 2) for k in range(1, 9)]

    line_chart(
        title="QR Stability on Hilbert Matrices: Digits of Orthogonality (-log10 ||Q^T Q - I||)",
        subtitle="Modified Gram-Schmidt preserves far more numerical precision than Classical Gram-Schmidt",
        x_labels=[f"H({s})" for s in hilb_sizes],
        series=[("Modified Gram-Schmidt", mgs_log_err), ("Classical Gram-Schmidt", cgs_log_err)],
        y_label="Digits Preserved (higher is better)",
        out_path=out_dir / "qr_orthogonality_stability.svg",
    )

    bar_chart(
        title="Jacobi SVD Low-Rank Approximation Error (% Frobenius Norm)",
        subtitle="Rank-3 reconstruction captures >96% of matrix energy on a rank-3 + Gaussian noise matrix",
        labels=[f"Rank-{k}" for k in range(1, 9)],
        values=rel_errs,
        y_label="Relative Residual Error (%)",
        out_path=out_dir / "svd_low_rank_error.svg",
    )

    return {
        "lu_solve_l2_error": round(lu_err, 14),
        "qr_digits_preserved": {"sizes": hilb_sizes, "mgs": mgs_log_err, "cgs": cgs_log_err},
        "svd_singular_values": [round(x, 3) for x in sigmas],
        "svd_rank_k_rel_error_pct": rel_errs,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
