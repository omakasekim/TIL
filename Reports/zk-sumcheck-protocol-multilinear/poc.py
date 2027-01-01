#!/usr/bin/env python3
"""PhD Year 2: Multilinear Sumcheck Protocol (Interactive & Fiat-Shamir).

Implements the Lund-Fortnow-Karloff-Nisan Sumcheck Protocol for products of
d multilinear polynomials over a prime field F_P:
    H = sum_{x in {0, 1}^v} prod_{j=1}^d P_j(x)

Features:
- Bookkeeping table representation of multilinear extensions (MLEs) over {0,1}^v
- O(d^2 * 2^v) prover, linear in the hypercube size, computing degree-d univariate round polynomials g_i(X)
  via evaluations at X = 0, 1, ..., d and Lagrange interpolation
- O(d * v) verifier checking g_i(0) + g_i(1) == C_{i-1} and final oracle evaluation
- Non-interactive Fiat-Shamir transcript that binds the polynomials and the claimed sum
"""

from __future__ import annotations

import hashlib
import json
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

P = 2_147_483_647  # Mersenne prime 2^31 - 1


def inv_mod(x: int) -> int:
    return pow(x % P, P - 2, P)


def eval_poly_horner(coeffs: Sequence[int], x: int) -> int:
    """Evaluate polynomial c_0 + c_1*x + ... + c_d*x^d at x mod P."""
    acc = 0
    for c in reversed(coeffs):
        acc = (acc * x + c) % P
    return acc


def lagrange_interpolate(points: Sequence[Tuple[int, int]]) -> List[int]:
    """Interpolate polynomial coefficients [c_0, ..., c_d] through (x_i, y_i) over F_P."""
    n = len(points)
    coeffs = [0] * n
    for i, (xi, yi) in enumerate(points):
        # Build numerator poly prod_{j != i} (X - x_j)
        basis = [1]
        denom = 1
        for j, (xj, _) in enumerate(points):
            if i == j:
                continue
            denom = (denom * (xi - xj)) % P
            new_basis = [0] * (len(basis) + 1)
            for k, bk in enumerate(basis):
                new_basis[k] = (new_basis[k] - bk * xj) % P
                new_basis[k + 1] = (new_basis[k + 1] + bk) % P
            basis = new_basis
        scale = (yi * inv_mod(denom)) % P
        for k, bk in enumerate(basis):
            coeffs[k] = (coeffs[k] + bk * scale) % P
    return coeffs


def eval_mle(evals: Sequence[int], point: Sequence[int]) -> int:
    """Evaluate multilinear extension given hypercube evaluations at point r in F_P^v."""
    cur = [v % P for v in evals]
    for r in point:
        half = len(cur) // 2
        nxt = [0] * half
        one_minus_r = (1 - r) % P
        for i in range(half):
            nxt[i] = (one_minus_r * cur[2 * i] + r * cur[2 * i + 1]) % P
        cur = nxt
    assert len(cur) == 1
    return cur[0]


@dataclass
class SumcheckProof:
    claimed_sum: int
    round_polys: List[List[int]]  # v univariate polynomials, each degree <= d
    challenges: List[int]
    prover_ops: int
    verifier_ops: int


def _fs_challenge(transcript: bytes, poly: Sequence[int]) -> Tuple[int, bytes]:
    h = hashlib.sha256(transcript)
    for c in poly:
        h.update(str(c % P).encode() + b"|")
    digest = h.digest()
    r = (int.from_bytes(digest, "big") % (P - 2)) + 2
    return r, digest


def _start_transcript(tables: Sequence[Sequence[int]], num_vars: int, claimed: int) -> bytes:
    """Hash the whole statement.

    If the polynomials were left out, a prover could pick the round polynomials for a false
    sum first and then choose polynomials that fit the final evaluation.
    """
    h = hashlib.sha256(f"sumcheck-v{num_vars}-d{len(tables)}-{claimed}".encode())
    for tbl in tables:
        h.update(b"#")
        for v in tbl:
            h.update((v % P).to_bytes(4, "big"))
    return h.digest()


def sumcheck_prove(
    polys: Sequence[Sequence[int]],
    num_vars: int,
    tamper_sum: int | None = None,
) -> SumcheckProof:
    """Run the non-interactive Sumcheck prover for sum_{x in {0,1}^v} prod_j P_j(x)."""
    d = len(polys)
    size = 1 << num_vars
    tables = [[v % P for v in poly] for poly in polys]
    for tbl in tables:
        if len(tbl) != size:
            raise ValueError(f"Expected {size} evaluations, got {len(tbl)}")

    # Compute true claimed sum
    claimed = 0
    for idx in range(size):
        prod = 1
        for tbl in tables:
            prod = (prod * tbl[idx]) % P
        claimed = (claimed + prod) % P
    if tamper_sum is not None:
        claimed = tamper_sum % P

    transcript = _start_transcript(tables, num_vars, claimed)
    round_polys: List[List[int]] = []
    challenges: List[int] = []
    prover_ops = 0

    for _round_idx in range(num_vars):
        half = len(tables[0]) // 2
        # Evaluate g_i(t) for t = 0, 1, ..., d
        eval_pts: List[Tuple[int, int]] = []
        for t in range(d + 1):
            acc = 0
            for i in range(half):
                prod = 1
                for tbl in tables:
                    v0 = tbl[2 * i]
                    v1 = tbl[2 * i + 1]
                    # Linear interpolation at t: v0 + t * (v1 - v0)
                    vt = (v0 + t * (v1 - v0)) % P
                    prod = (prod * vt) % P
                    prover_ops += 2
                acc = (acc + prod) % P
            eval_pts.append((t, acc))

        g_coeffs = lagrange_interpolate(eval_pts)
        round_polys.append(g_coeffs)
        r, transcript = _fs_challenge(transcript, g_coeffs)
        challenges.append(r)

        # Fold bookkeeping tables by binding first remaining variable to r
        new_tables: List[List[int]] = []
        for tbl in tables:
            nxt = [0] * half
            for i in range(half):
                v0, v1 = tbl[2 * i], tbl[2 * i + 1]
                nxt[i] = (v0 + r * (v1 - v0)) % P
                prover_ops += 1
            new_tables.append(nxt)
        tables = new_tables

    return SumcheckProof(
        claimed_sum=claimed,
        round_polys=round_polys,
        challenges=challenges,
        prover_ops=prover_ops,
        verifier_ops=0,
    )


def sumcheck_verify(
    polys: Sequence[Sequence[int]],
    num_vars: int,
    proof: SumcheckProof,
) -> Tuple[bool, int]:
    """Verify Sumcheck proof in O(d * v) round checks + final oracle evaluation."""
    d = len(polys)
    if len(proof.round_polys) != num_vars:
        return False, 0

    transcript = _start_transcript(polys, num_vars, proof.claimed_sum)
    expected = proof.claimed_sum % P
    v_ops = 0
    challenges: List[int] = []

    for g_coeffs in proof.round_polys:
        if len(g_coeffs) > d + 1:
            return False, v_ops
        g0 = eval_poly_horner(g_coeffs, 0)
        g1 = eval_poly_horner(g_coeffs, 1)
        v_ops += 2 * len(g_coeffs)
        if (g0 + g1) % P != expected:
            return False, v_ops
        r, transcript = _fs_challenge(transcript, g_coeffs)
        challenges.append(r)
        expected = eval_poly_horner(g_coeffs, r)
        v_ops += len(g_coeffs)

    # Final oracle check: expected == prod_j P_j(r_1, ..., r_v)
    oracle_prod = 1
    for poly in polys:
        oracle_prod = (oracle_prod * eval_mle(poly, challenges)) % P
    v_ops += d

    return expected == oracle_prod, v_ops


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    var_counts = [4, 6, 8, 10, 12]
    scaling_rows: List[Dict[str, object]] = []

    for v in var_counts:
        size = 1 << v
        p1 = [rng.randrange(1, P) for _ in range(size)]
        p2 = [rng.randrange(1, P) for _ in range(size)]
        t0 = time.perf_counter()
        proof = sumcheck_prove([p1, p2], num_vars=v)
        p_ms = (time.perf_counter() - t0) * 1000.0
        ok, v_ops = sumcheck_verify([p1, p2], num_vars=v, proof=proof)
        assert ok
        scaling_rows.append(
            {
                "num_vars": v,
                "hypercube_size": size,
                "prover_ops": proof.prover_ops,
                "verifier_round_ops": v_ops,
                "proof_field_elems": sum(len(g) for g in proof.round_polys),
                "prover_ms": round(p_ms, 3),
            }
        )

    # Degree sweep at v = 8
    degree_rows: List[Dict[str, object]] = []
    size_8 = 1 << 8
    base_polys = [[rng.randrange(1, P) for _ in range(size_8)] for _ in range(4)]
    for d in [1, 2, 3, 4]:
        proof = sumcheck_prove(base_polys[:d], num_vars=8)
        ok, v_ops = sumcheck_verify(base_polys[:d], num_vars=8, proof=proof)
        assert ok
        degree_rows.append(
            {
                "degree": d,
                "prover_ops": proof.prover_ops,
                "verifier_ops": v_ops,
                "proof_field_elems": sum(len(g) for g in proof.round_polys),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Sumcheck Prover O(2^v) vs Verifier O(v) Work (Degree d=2)",
        subtitle="Field operations for product of 2 multilinear polynomials over {0,1}^v",
        x_labels=[f"v={r['num_vars']}" for r in scaling_rows],
        series=[
            ("Prover Field Ops", [float(r["prover_ops"]) for r in scaling_rows]),
            ("Verifier Round Ops", [float(r["verifier_round_ops"]) for r in scaling_rows]),
        ],
        y_label="Field Operations",
        out_path=charts_dir / "sumcheck_prover_vs_verifier.svg",
    )

    grouped_bar_chart(
        title="Sumcheck Proof Size & Verifier Ops vs Product Degree (v=8)",
        subtitle="Proof contains (d+1)*v field elements; verifier checks grow linearly in d",
        categories=[f"deg={r['degree']}" for r in degree_rows],
        series=[
            ("Proof Elements", [float(r["proof_field_elems"]) for r in degree_rows]),
            ("Verifier Ops", [float(r["verifier_ops"]) for r in degree_rows]),
        ],
        y_label="Count",
        out_path=charts_dir / "sumcheck_proof_size_by_degree.svg",
    )

    return {
        "field_prime": P,
        "scaling_d2": scaling_rows,
        "degree_sweep_v8": degree_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
