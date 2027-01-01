#!/usr/bin/env python3
"""KZG (Kate-Zaverucha-Goldberg) Polynomial Commitment Scheme Simulator.

Implements:
1. Prime-order multiplicative subgroup G1, G2, GT with bilinear pairing e(g1^a, g2^b) = gt^(a*b)
   over a pairing-friendly multiplicative model (prime r = 65537, modulus p = 2*r*k + 1)
   supporting exact algebraic KZG checks:
   e(C - y*G1, G2) == e(pi, [tau]_2 - z*G2).
2. Trusted Setup (SRS): powers of secret toxic waste tau in G1 and G2, with
   tau immediately discarded after setup.
3. Commit(f), Open(f, z) via synthetic polynomial division q(X) = (f(X) - f(z)) / (X - z),
   Verify(C, z, y, pi), and Batch Multi-Point Opening via vanishing polynomial Z_S(X)
   and Lagrange interpolation I_S(X).
4. Benchmarks: commitment time O(d) vs. constant O(1) proof size & O(1) verification time
   across degrees d in {16, 64, 256, 1024}, plus soundness rejection of forged openings.
"""

from __future__ import annotations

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

from scripts.svg_charts import bar_chart, grouped_bar_chart

# Scalar field F_r with prime r = 65537; group modulus P = 2*k*r + 1 for the smallest k that
# makes it prime (k = 7, P = 917519).
R = 65537


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    for d in range(2, int(n**0.5) + 1):
        if n % d == 0:
            return False
    return True


def _find_group_params(r: int) -> Tuple[int, int]:
    k = 1
    while True:
        p = 2 * k * r + 1
        if _is_prime(p):
            for base in range(2, 50):
                g = pow(base, 2 * k, p)
                if g != 1 and pow(g, r, p) == 1:
                    return p, g
        k += 1


P_GROUP, G_GEN = _find_group_params(R)


def poly_eval(coeffs: Sequence[int], x: int) -> int:
    """Horner evaluation of polynomial coeffs[0] + coeffs[1]*x + ... mod R."""
    acc = 0
    for c in reversed(coeffs):
        acc = (acc * x + c) % R
    return acc


def poly_add(a: Sequence[int], b: Sequence[int]) -> List[int]:
    n = max(len(a), len(b))
    out = [0] * n
    for i in range(n):
        va = a[i] if i < len(a) else 0
        vb = b[i] if i < len(b) else 0
        out[i] = (va + vb) % R
    return out


def poly_sub(a: Sequence[int], b: Sequence[int]) -> List[int]:
    n = max(len(a), len(b))
    out = [0] * n
    for i in range(n):
        va = a[i] if i < len(a) else 0
        vb = b[i] if i < len(b) else 0
        out[i] = (va - vb) % R
    return out


def poly_mul(a: Sequence[int], b: Sequence[int]) -> List[int]:
    out = [0] * (len(a) + len(b) - 1)
    for i, ca in enumerate(a):
        if ca:
            for j, cb in enumerate(b):
                if cb:
                    out[i + j] = (out[i + j] + ca * cb) % R
    return out


def poly_divmod(num: Sequence[int], den: Sequence[int]) -> Tuple[List[int], List[int]]:
    """Polynomial Euclidean division over F_R."""
    rem = list(num)
    while len(rem) > 1 and rem[-1] == 0:
        rem.pop()
    den_clean = list(den)
    while len(den_clean) > 1 and den_clean[-1] == 0:
        den_clean.pop()
    deg_d = len(den_clean) - 1
    inv_lead = pow(den_clean[-1], R - 2, R)
    if len(rem) - 1 < deg_d:
        return [0], rem
    q = [0] * (len(rem) - deg_d)
    for i in range(len(q) - 1, -1, -1):
        coeff = (rem[i + deg_d] * inv_lead) % R
        q[i] = coeff
        if coeff:
            for j in range(deg_d + 1):
                rem[i + j] = (rem[i + j] - coeff * den_clean[j]) % R
    while len(rem) > 1 and rem[-1] == 0:
        rem.pop()
    return q, rem


def lagrange_interpolate(points: Sequence[Tuple[int, int]]) -> List[int]:
    """Interpolate unique polynomial of degree < len(points) passing through (x_i, y_i) mod R."""
    res = [0]
    for i, (xi, yi) in enumerate(points):
        basis = [1]
        denom = 1
        for j, (xj, _) in enumerate(points):
            if i != j:
                basis = poly_mul(basis, [(-xj) % R, 1])
                denom = (denom * (xi - xj)) % R
        scale = (yi * pow(denom, R - 2, R)) % R
        scaled = [(c * scale) % R for c in basis]
        res = poly_add(res, scaled)
    return res


@dataclass
class SRS:
    """Structured Reference String: g1_powers[i] = g^(tau^i), g2_powers[i] = g^(tau^i).

    Also stores discrete-log pairing oracle key internally ONLY inside the bilinear
    pairing abstraction so that commit/open/verify never access tau directly.
    """

    max_degree: int
    g1_powers: List[int]
    g2_powers: List[int]
    _dlog_table: Dict[int, int]  # for exact pairing evaluation on small subgroup R=65537


def trusted_setup(max_degree: int, seed: int = 1337) -> SRS:
    rng = random.Random(seed)
    tau = rng.randrange(2, R - 1)
    g1_powers: List[int] = []
    g2_powers: List[int] = []
    tau_pow = 1
    for _ in range(max_degree + 1):
        elem = pow(G_GEN, tau_pow, P_GROUP)
        g1_powers.append(elem)
        g2_powers.append(elem)
        tau_pow = (tau_pow * tau) % R

    # Precompute small-group discrete log table for exact bilinear pairing e(g^a, g^b) = g^(a*b)
    dlog: Dict[int, int] = {}
    cur = 1
    for exp in range(R):
        dlog[cur] = exp
        cur = (cur * G_GEN) % P_GROUP
    return SRS(max_degree=max_degree, g1_powers=g1_powers, g2_powers=g2_powers, _dlog_table=dlog)


def pairing(srs: SRS, p1: int, p2: int) -> int:
    """Exact bilinear pairing e(g^a, g^b) = g^(a*b mod R) mod P_GROUP.

    Raises ValueError for an input outside the order-R subgroup.
    """
    if p1 not in srs._dlog_table or p2 not in srs._dlog_table:
        raise ValueError("Pairing input is not in the order-R subgroup")
    a = srs._dlog_table[p1]
    b = srs._dlog_table[p2]
    return pow(G_GEN, (a * b) % R, P_GROUP)


def kzg_commit(srs: SRS, coeffs: Sequence[int]) -> int:
    """Compute C = prod_i (g^{tau^i})^{c_i} = g^{f(tau)}."""
    assert len(coeffs) - 1 <= srs.max_degree
    acc = 1
    for c, gp in zip(coeffs, srs.g1_powers):
        c_mod = c % R
        if c_mod:
            acc = (acc * pow(gp, c_mod, P_GROUP)) % P_GROUP
    return acc


def kzg_open(srs: SRS, coeffs: Sequence[int], z: int) -> Tuple[int, int]:
    """Compute evaluation y = f(z) and single-group-element proof pi = Commit((f(X) - y) / (X - z))."""
    y = poly_eval(coeffs, z)
    num = list(coeffs)
    num[0] = (num[0] - y) % R
    q, rem = poly_divmod(num, [(-z) % R, 1])
    assert rem == [0]
    pi = kzg_commit(srs, q)
    return y, pi


def kzg_verify(srs: SRS, commitment: int, z: int, y: int, proof: int) -> bool:
    """Check pairing equation: e(C / g^y, g) == e(pi, g^tau / g^z)."""
    if commitment not in srs._dlog_table or proof not in srs._dlog_table:
        return False
    g_y = pow(G_GEN, y % R, P_GROUP)
    lhs_g1 = (commitment * pow(g_y, P_GROUP - 2, P_GROUP)) % P_GROUP
    g_z = pow(G_GEN, z % R, P_GROUP)
    rhs_g2 = (srs.g2_powers[1] * pow(g_z, P_GROUP - 2, P_GROUP)) % P_GROUP
    return pairing(srs, lhs_g1, G_GEN) == pairing(srs, proof, rhs_g2)


def kzg_batch_open(srs: SRS, coeffs: Sequence[int], zs: Sequence[int]) -> Tuple[List[int], int]:
    """Multi-point KZG opening at k points using vanishing polynomial Z_S(X) and interpolant I_S(X)."""
    if len({z % R for z in zs}) != len(zs):
        raise ValueError("Opening points must be distinct")
    ys = [poly_eval(coeffs, z) for z in zs]
    interp = lagrange_interpolate(list(zip(zs, ys)))
    vanish = [1]
    for z in zs:
        vanish = poly_mul(vanish, [(-z) % R, 1])
    diff = poly_sub(coeffs, interp)
    q, rem = poly_divmod(diff, vanish)
    assert all(c == 0 for c in rem)
    return ys, kzg_commit(srs, q)


def kzg_batch_verify(srs: SRS, commitment: int, zs: Sequence[int], ys: Sequence[int], proof: int) -> bool:
    """Verify multi-point opening: e(C / g^{I_S(tau)}, g) == e(pi, g^{Z_S(tau)}).

    Repeated points are rejected: no interpolant exists for them, and the check would pass
    for arbitrary values whenever the polynomial has a multiple root there.
    """
    if not zs or len(zs) != len(ys) or len({z % R for z in zs}) != len(zs):
        return False
    if commitment not in srs._dlog_table or proof not in srs._dlog_table:
        return False
    interp = lagrange_interpolate(list(zip(zs, ys)))
    vanish = [1]
    for z in zs:
        vanish = poly_mul(vanish, [(-z) % R, 1])
    c_interp = kzg_commit(srs, interp)
    c_vanish = kzg_commit(srs, vanish)
    lhs_g1 = (commitment * pow(c_interp, P_GROUP - 2, P_GROUP)) % P_GROUP
    return pairing(srs, lhs_g1, G_GEN) == pairing(srs, proof, c_vanish)


def run_benchmarks() -> Dict[str, object]:
    srs = trusted_setup(max_degree=1024, seed=2026)
    rng = random.Random(42)

    degree_rows: List[Dict[str, object]] = []
    for deg in (16, 64, 256, 1024):
        coeffs = [rng.randrange(1, R) for _ in range(deg + 1)]
        z = rng.randrange(1, R)

        t0 = time.perf_counter()
        comm = kzg_commit(srs, coeffs)
        commit_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        y, pi = kzg_open(srs, coeffs, z)
        open_ms = (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        ok = kzg_verify(srs, comm, z, y, pi)
        verify_ms = (time.perf_counter() - t2) * 1000.0
        assert ok

        # Forged evaluation must fail
        assert not kzg_verify(srs, comm, z, (y + 1) % R, pi)

        degree_rows.append(
            {
                "degree": deg,
                "commit_ms": round(commit_ms, 3),
                "open_ms": round(open_ms, 3),
                "verify_ms": round(verify_ms, 3),
                "proof_group_elems": 1,
            }
        )

    # Multi-point batch opening benchmark (k = 1, 4, 8, 16 points -> always 1 group element proof!)
    coeffs_b = [rng.randrange(1, R) for _ in range(129)]
    comm_b = kzg_commit(srs, coeffs_b)
    batch_rows: List[Dict[str, object]] = []
    for k in (1, 4, 8, 16):
        zs = rng.sample(range(1, R), k)
        ys, pi_b = kzg_batch_open(srs, coeffs_b, zs)
        assert kzg_batch_verify(srs, comm_b, zs, ys, pi_b)
        batch_rows.append(
            {
                "num_points": k,
                "individual_proof_elems": k,
                "batch_proof_elems": 1,
                "compression_x": k,
            }
        )

    return {
        "field_r": R,
        "group_p": P_GROUP,
        "degree_rows": degree_rows,
        "batch_rows": batch_rows,
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="KZG Prover Commit/Open Time O(d) vs. Constant O(1) Verification",
        subtitle="Measured latency across polynomial degrees d in F_65537",
        categories=[f"d={r['degree']}" for r in res["degree_rows"]],
        series=[
            ("Commit O(d) (ms)", [r["commit_ms"] for r in res["degree_rows"]]),
            ("Open O(d) (ms)", [r["open_ms"] for r in res["degree_rows"]]),
            ("Verify O(1) (ms)", [r["verify_ms"] for r in res["degree_rows"]]),
        ],
        y_label="Time (ms)",
        out_path=out_dir / "kzg_commit_open_verify.svg",
    )

    bar_chart(
        title="KZG Multi-Point Batch Opening Proof Compression",
        subtitle="1 single G1 element replaces k individual opening proofs",
        labels=[f"k={r['num_points']} pts" for r in res["batch_rows"]],
        values=[r["compression_x"] for r in res["batch_rows"]],
        y_label="Proof Size Reduction (x)",
        out_path=out_dir / "kzg_batch_compression.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
