#!/usr/bin/env python3
"""PhD Year 2: Post-Quantum Lattice Basis Reduction (LLL & BKZ-beta).

Implements full integer lattice basis reduction algorithms from scratch:
- Gram-Schmidt Orthogonalization (GSO) with exact integer basis updates
- LLL (Lenstra-Lenstra-Lovasz) reduction with Babai size-reduction and Lovasz condition
- BKZ-beta (Block Korkine-Zolotarev) with exact Schnorr-Euchner / branch-and-bound
  projected shortest-vector enumeration inside each block of size beta
- Quality metrics: shortest vector norm ||b_0||, root Hermite factor gamma,
  and Hadamard orthogonality defect
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

IntVec = List[int]
FloatVec = List[float]


def dot_f(u: Sequence[float], v: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(u, v))


def norm_sq_i(v: Sequence[int]) -> int:
    return sum(x * x for x in v)


def norm_i(v: Sequence[int]) -> float:
    return math.sqrt(norm_sq_i(v))


def gram_schmidt(basis: Sequence[IntVec]) -> Tuple[List[FloatVec], List[List[float]], List[float]]:
    """Compute Gram-Schmidt orthogonalized basis B*, coefficients mu, and squared norms ||b*_i||^2."""
    n = len(basis)
    dim = len(basis[0])
    b_star: List[FloatVec] = []
    mu: List[List[float]] = [[0.0] * n for _ in range(n)]
    b_sq: List[float] = [0.0] * n

    for i in range(n):
        v = [float(x) for x in basis[i]]
        for j in range(i):
            if b_sq[j] > 1e-18:
                mu[i][j] = dot_f(basis[i], b_star[j]) / b_sq[j]
                for d in range(dim):
                    v[d] -= mu[i][j] * b_star[j][d]
        mu[i][i] = 1.0
        b_star.append(v)
        b_sq[i] = dot_f(v, v)
    return b_star, mu, b_sq


def lattice_determinant(basis: Sequence[IntVec]) -> float:
    _, _, b_sq = gram_schmidt(basis)
    log_det = 0.5 * sum(math.log(max(val, 1e-18)) for val in b_sq)
    return math.exp(log_det)


def root_hermite_factor(basis: Sequence[IntVec]) -> float:
    """Compute root Hermite factor gamma = (||b_0|| / det(L)^{1/n})^{1/n}."""
    n = len(basis)
    det = lattice_determinant(basis)
    if det <= 0:
        return 1.0
    gh_ratio = norm_i(basis[0]) / (det ** (1.0 / n))
    return gh_ratio ** (1.0 / n)


def orthogonality_defect(basis: Sequence[IntVec]) -> float:
    """Compute the Hadamard ratio prod ||b_i|| / det(L): 1 for an orthogonal basis, larger otherwise."""
    _, _, b_sq = gram_schmidt(basis)
    log_defect = sum(math.log(norm_sq_i(v)) - math.log(max(s, 1e-18)) for v, s in zip(basis, b_sq))
    return math.exp(0.5 * log_defect)


def size_reduce(basis: List[IntVec], k: int, mu: List[List[float]]) -> None:
    """Babai size-reduction of vector basis[k] against basis[0..k-1]."""
    dim = len(basis[0])
    for j in range(k - 1, -1, -1):
        if abs(mu[k][j]) > 0.5:
            q = round(mu[k][j])
            for d in range(dim):
                basis[k][d] -= q * basis[j][d]
            for l in range(j + 1):
                mu[k][l] -= q * mu[j][l]


def lll_reduce(basis_in: Sequence[IntVec], delta: float = 0.99) -> Tuple[List[IntVec], int]:
    """Run LLL basis reduction with parameter delta in (0.25, 1). Returns (basis, swaps)."""
    basis = [list(v) for v in basis_in]
    n = len(basis)
    _, mu, b_sq = gram_schmidt(basis)
    swaps = 0
    k = 1
    while k < n:
        size_reduce(basis, k, mu)
        if b_sq[k] >= (delta - mu[k][k - 1] ** 2) * b_sq[k - 1]:
            k += 1
        else:
            basis[k], basis[k - 1] = basis[k - 1], basis[k]
            swaps += 1
            _, mu, b_sq = gram_schmidt(basis)
            k = max(k - 1, 1)
    return basis, swaps


def enumerate_projected_svp(
    mu: List[List[float]],
    b_sq: List[float],
    start: int,
    end: int,
    max_nodes: int = 8000,
) -> Tuple[List[int] | None, int]:
    """Exact depth-first branch-and-bound SVP enumeration on projected block [start..end].

    Finds integer coefficients c[0..m-1] minimizing ||sum c_i pi_{start}(b_{start+i})||^2
    strictly below b_sq[start] (with a deterministic node budget).
    """
    m = end - start + 1
    best_norm = b_sq[start] * (1.0 - 1e-9)
    best_coeffs: List[int] | None = None
    coeffs = [0] * m
    nodes = 0

    def dfs(level: int, partial_norm: float) -> None:
        nonlocal best_norm, best_coeffs, nodes
        if nodes >= max_nodes:
            return
        nodes += 1
        if level < 0:
            if any(c != 0 for c in coeffs) and partial_norm < best_norm:
                best_norm = partial_norm
                best_coeffs = coeffs[:]
            return

        # Compute center = -sum_{j=level+1}^{m-1} mu[start+j][start+level] * coeffs[j]
        center = 0.0
        for j in range(level + 1, m):
            center -= mu[start + j][start + level] * coeffs[j]

        rem = best_norm - partial_norm
        if rem <= 0.0 or b_sq[start + level] <= 1e-18:
            return
        radius = math.sqrt(rem / b_sq[start + level])
        lo = math.ceil(center - radius)
        hi = math.floor(center + radius)

        # Schnorr-Euchner zig-zag ordering around round(center)
        c0 = round(center)
        candidates: List[int] = []
        if lo <= c0 <= hi:
            candidates.append(c0)
        step = 1
        while True:
            added = False
            if lo <= c0 + step <= hi:
                candidates.append(c0 + step)
                added = True
            if lo <= c0 - step <= hi:
                candidates.append(c0 - step)
                added = True
            if not added:
                break
            step += 1

        for val in candidates:
            coeffs[level] = val
            diff = val - center
            new_norm = partial_norm + diff * diff * b_sq[start + level]
            if new_norm < best_norm:
                dfs(level - 1, new_norm)
        coeffs[level] = 0

    dfs(m - 1, 0.0)
    return best_coeffs, nodes


def bkz_reduce(
    basis_in: Sequence[IntVec],
    block_size: int = 6,
    delta: float = 0.99,
    max_tours: int = 12,
) -> Tuple[List[IntVec], int, int]:
    """Run BKZ-beta reduction: LLL + projected block SVP enumeration + re-LLL.

    Returns (reduced_basis, total_enum_nodes, improvements).
    """
    basis, _ = lll_reduce(basis_in, delta=delta)
    n = len(basis)
    dim = len(basis[0])
    total_nodes = 0
    improvements = 0

    for _tour in range(max_tours):
        changed = False
        for k in range(n - 1):
            end = min(k + block_size - 1, n - 1)
            _, mu, b_sq = gram_schmidt(basis)
            coeffs, nodes = enumerate_projected_svp(mu, b_sq, k, end)
            total_nodes += nodes
            if coeffs is not None:
                # Construct the shorter lattice vector v = sum coeffs[i] * basis[k+i]
                v = [0] * dim
                for idx, c in enumerate(coeffs):
                    if c != 0:
                        for d in range(dim):
                            v[d] += c * basis[k + idx][d]
                # Insert v at position k, run LLL on extended (n+1) basis to drop the 0-vector
                extended = basis[:k] + [v] + basis[k:]
                reduced_ext, _ = lll_reduce(extended, delta=delta)
                basis = [row for row in reduced_ext if any(x != 0 for x in row)][:n]
                improvements += 1
                changed = True
        if not changed:
            break
    return basis, total_nodes, improvements


def generate_qary_hard_basis(n: int, q: int = 1009, seed: int = 2026) -> List[IntVec]:
    """Generate a deterministic q-ary / Goldstein-Mayer-style lattice basis (det = q^{n/2})
    scrambled by unimodular shears so initial vectors are very long.
    """
    rng = random.Random(seed + n * 31)
    k = n // 2
    basis: List[IntVec] = []
    # Standard q-ary HNF basis: top k rows are [q*e_i], bottom n-k rows are [A_i | e_j]
    for i in range(k):
        row = [0] * n
        row[i] = q
        basis.append(row)
    for j in range(k, n):
        row = [rng.randrange(1, q) for _ in range(k)] + [0] * (n - k)
        row[j] = 1
        basis.append(row)

    # Apply random unimodular elementary row operations to scramble the basis (preserves det!)
    for _ in range(n * 4):
        i, j = rng.sample(range(n), 2)
        c = rng.choice([-2, -1, 1, 2])
        basis[i] = [basis[i][d] + c * basis[j][d] for d in range(n)]
    return basis


def run_benchmarks() -> Dict[str, object]:
    dims = [6, 8, 10, 12]
    rows: List[Dict[str, object]] = []
    for n in dims:
        raw = generate_qary_hard_basis(n, q=1009, seed=2026)
        raw_norm = norm_i(raw[0])
        det_before = lattice_determinant(raw)

        t0 = time.perf_counter()
        lll_b, lll_swaps = lll_reduce(raw, delta=0.99)
        lll_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        bkz_b, bkz_nodes, bkz_imps = bkz_reduce(raw, block_size=min(n, 6), delta=0.99)
        bkz_ms = (time.perf_counter() - t1) * 1000.0

        det_after = lattice_determinant(bkz_b)
        assert abs(det_before - det_after) / max(det_before, 1.0) < 1e-4

        rows.append(
            {
                "dim": n,
                "raw_b0_norm": round(raw_norm, 2),
                "lll_b0_norm": round(norm_i(lll_b[0]), 2),
                "bkz_b0_norm": round(norm_i(bkz_b[0]), 2),
                "lll_rhf": round(root_hermite_factor(lll_b), 4),
                "bkz_rhf": round(root_hermite_factor(bkz_b), 4),
                "lll_defect": round(orthogonality_defect(lll_b), 2),
                "bkz_defect": round(orthogonality_defect(bkz_b), 2),
                "lll_swaps": lll_swaps,
                "bkz_enum_nodes": bkz_nodes,
                "bkz_improvements": bkz_imps,
                "lll_ms": round(lll_ms, 3),
                "bkz_ms": round(bkz_ms, 3),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Shortest Vector Norm ||b_0||: LLL vs BKZ-6 on q-ary Lattices",
        subtitle="Euclidean norm of shortest reduced basis vector across dimensions (q=1009)",
        categories=[f"dim={r['dim']}" for r in rows],
        series=[
            ("LLL (delta=0.99)", [float(r["lll_b0_norm"]) for r in rows]),
            ("BKZ-6 (Enum)", [float(r["bkz_b0_norm"]) for r in rows]),
        ],
        y_label="||b_0|| (Euclidean Norm)",
        out_path=charts_dir / "lattice_norm_reduction.svg",
    )

    line_chart(
        title="Root Hermite Factor & Reduction Runtime: LLL vs BKZ-6",
        subtitle="Lower root Hermite factor indicates tighter lattice basis reduction",
        x_labels=[f"dim={r['dim']}" for r in rows],
        series=[
            ("LLL Root Hermite Factor", [float(r["lll_rhf"]) for r in rows]),
            ("BKZ-6 Root Hermite Factor", [float(r["bkz_rhf"]) for r in rows]),
        ],
        y_label="Root Hermite Factor",
        out_path=charts_dir / "lattice_hermite_factor.svg",
    )

    return {"q": 1009, "dimensions": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
