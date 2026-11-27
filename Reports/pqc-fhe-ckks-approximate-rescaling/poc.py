#!/usr/bin/env python3
"""CKKS Homomorphic Encryption: Approximate Arithmetic & Rescaling Simulator.

Implements:
1. Canonical embedding (CKKS encode/decode) mapping N/2-dimensional real/complex
   vectors into the cyclotomic ring R = Z[X]/(X^N + 1) via odd 2N-th roots of unity
   with scaling factor Delta.
2. RLWE encryption/decryption over R_{Q_L} with modulus chain Q_L > Q_{L-1} > ... > Q_0.
3. Homomorphic Addition, Homomorphic Multiplication with Relinearization (using
   hybrid P*Q key-switching modulus), and CKKS Rescaling (dividing by Delta and
   dropping one level in the modulus chain).
4. Precision & Depth Benchmark: measures maximum approximation error across
   multiplicative depths d in {1, 2, 3} for rescaled CKKS vs. unrescaled scale
   explosion (which overflows Q_L and corrupts decryption).
"""

from __future__ import annotations

import cmath
import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


def center_mod(x: int, q: int) -> int:
    v = x % q
    return v - q if v > q // 2 else v


def poly_add_mod(a: Sequence[int], b: Sequence[int], q: int) -> List[int]:
    return [(x + y) % q for x, y in zip(a, b)]


def poly_sub_mod(a: Sequence[int], b: Sequence[int], q: int) -> List[int]:
    return [(x - y) % q for x, y in zip(a, b)]


def poly_neg_mod(a: Sequence[int], q: int) -> List[int]:
    return [(-x) % q for x in a]


def poly_mul_negacyclic(a: Sequence[int], b: Sequence[int], q: int) -> List[int]:
    """Multiply two polynomials in Z_q[X]/(X^N + 1)."""
    n = len(a)
    out = [0] * n
    for i, ai in enumerate(a):
        if ai == 0:
            continue
        for j, bj in enumerate(b):
            if bj == 0:
                continue
            idx = i + j
            if idx < n:
                out[idx] += ai * bj
            else:
                out[idx - n] -= ai * bj
    return [v % q for v in out]


def poly_mul_exact(a: Sequence[int], b: Sequence[int]) -> List[int]:
    """Exact integer multiplication in Z[X]/(X^N + 1)."""
    n = len(a)
    out = [0] * n
    for i, ai in enumerate(a):
        if ai == 0:
            continue
        for j, bj in enumerate(b):
            if bj == 0:
                continue
            idx = i + j
            if idx < n:
                out[idx] += ai * bj
            else:
                out[idx - n] -= ai * bj
    return out


def ckks_roots(n: int) -> List[complex]:
    """Return N odd 2N-th primitive roots of unity: exp(i * pi * (2k+1) / N)."""
    return [cmath.exp(1j * math.pi * (2 * k + 1) / n) for k in range(n)]


def ckks_encode(vec: Sequence[float], n: int, scale: int) -> List[int]:
    """Canonical embedding inverse: map N/2 real slots into integer polynomial in Z[X]/(X^N+1)."""
    slots = n // 2
    assert len(vec) == slots
    # Mirror conjugate slots: z_k for k < N/2, conj(z_{N-1-k}) for k >= N/2
    full = [complex(v, 0.0) for v in vec] + [complex(v, 0.0) for v in reversed(vec)]
    roots = ckks_roots(n)
    # Inverse Vandermonde for roots of X^N + 1 is (1/N) * V^H
    coeffs: List[int] = []
    for j in range(n):
        acc = 0j
        for k in range(n):
            acc += full[k] * (roots[k].conjugate() ** j)
        val = (acc / n).real * scale
        coeffs.append(int(round(val)))
    return coeffs


def ckks_decode(poly: Sequence[int], scale: float) -> List[float]:
    """Canonical embedding: evaluate polynomial at first N/2 odd roots and divide by scale."""
    n = len(poly)
    roots = ckks_roots(n)
    out: List[float] = []
    for k in range(n // 2):
        r = roots[k]
        acc = 0j
        r_pow = 1.0 + 0j
        for c in poly:
            acc += c * r_pow
            r_pow *= r
        out.append(acc.real / scale)
    return out


@dataclass
class CKKSKeys:
    n: int
    scale: int
    q_chain: List[int]  # q_chain[level] = q_0 * scale^level
    p_special: int
    sk: List[int]
    pk: Tuple[List[int], List[int]]
    rlk: Tuple[List[int], List[int]]  # relinearization key mod P * Q_L


@dataclass
class CKKSCiphertext:
    c0: List[int]
    c1: List[int]
    level: int
    scale: float


def ckks_keygen(n: int = 16, max_level: int = 4, scale_bits: int = 20, seed: int = 42) -> CKKSKeys:
    rng = random.Random(seed)
    scale = 1 << scale_bits
    q0 = 1 << (scale_bits + 12)  # headroom above Delta for integer part + noise
    q_chain = [q0 * (scale**lvl) for lvl in range(max_level + 1)]
    q_top = q_chain[max_level]
    p_special = 1 << (scale_bits * (max_level + 1) + 16)

    # Ternary secret key s in {-1, 0, 1}^N
    sk = [rng.choice((-1, 0, 1)) for _ in range(n)]

    # Public key: (-a*s + e mod Q_L, a)
    a = [rng.randrange(q_top) for _ in range(n)]
    e = [int(round(rng.gauss(0.0, 2.0))) for _ in range(n)]
    a_s = poly_mul_negacyclic(a, sk, q_top)
    pk0 = [(-a_s[i] + e[i]) % q_top for i in range(n)]

    # Relinearization key for s^2 under modulus P * Q_L
    pq = p_special * q_top
    a_r = [rng.randrange(pq) for _ in range(n)]
    e_r = [int(round(rng.gauss(0.0, 2.0))) for _ in range(n)]
    s2 = poly_mul_exact(sk, sk)
    ar_s = poly_mul_negacyclic(a_r, sk, pq)
    rlk0 = [(-ar_s[i] + e_r[i] + p_special * s2[i]) % pq for i in range(n)]

    return CKKSKeys(n=n, scale=scale, q_chain=q_chain, p_special=p_special, sk=sk, pk=(pk0, a), rlk=(rlk0, a_r))


def ckks_encrypt(keys: CKKSKeys, vec: Sequence[float], rng: random.Random) -> CKKSCiphertext:
    lvl = len(keys.q_chain) - 1
    q = keys.q_chain[lvl]
    m = ckks_encode(vec, keys.n, keys.scale)
    u = [rng.choice((-1, 0, 1)) for _ in range(keys.n)]
    e0 = [int(round(rng.gauss(0.0, 2.0))) for _ in range(keys.n)]
    e1 = [int(round(rng.gauss(0.0, 2.0))) for _ in range(keys.n)]

    c0 = poly_add_mod(poly_mul_negacyclic(keys.pk[0], u, q), [m[i] + e0[i] for i in range(keys.n)], q)
    c1 = poly_add_mod(poly_mul_negacyclic(keys.pk[1], u, q), e1, q)
    return CKKSCiphertext(c0=c0, c1=c1, level=lvl, scale=float(keys.scale))


def ckks_decrypt(keys: CKKSKeys, ct: CKKSCiphertext) -> List[float]:
    q = keys.q_chain[ct.level]
    c1_s = poly_mul_negacyclic(ct.c1, keys.sk, q)
    raw = [center_mod(ct.c0[i] + c1_s[i], q) for i in range(keys.n)]
    return ckks_decode(raw, ct.scale)


def ckks_add(keys: CKKSKeys, ct1: CKKSCiphertext, ct2: CKKSCiphertext) -> CKKSCiphertext:
    assert ct1.level == ct2.level
    q = keys.q_chain[ct1.level]
    return CKKSCiphertext(
        c0=poly_add_mod(ct1.c0, ct2.c0, q),
        c1=poly_add_mod(ct1.c1, ct2.c1, q),
        level=ct1.level,
        scale=ct1.scale,
    )


def ckks_rescale(keys: CKKSKeys, ct: CKKSCiphertext) -> CKKSCiphertext:
    """Divide ciphertext polynomials by Delta and switch modulus Q_l -> Q_{l-1}."""
    assert ct.level > 0, "Modulus chain exhausted; bootstrapping required"
    q_cur = keys.q_chain[ct.level]
    q_next = keys.q_chain[ct.level - 1]
    delta = keys.scale

    def _round_div(poly: Sequence[int]) -> List[int]:
        out: List[int] = []
        for c in poly:
            centered = center_mod(c, q_cur)
            # Round to nearest integer
            q_val = (centered + (delta // 2 if centered >= 0 else -(delta // 2))) // delta
            out.append(q_val % q_next)
        return out

    return CKKSCiphertext(
        c0=_round_div(ct.c0),
        c1=_round_div(ct.c1),
        level=ct.level - 1,
        scale=ct.scale / delta,
    )


def ckks_mul(keys: CKKSKeys, ct1: CKKSCiphertext, ct2: CKKSCiphertext, do_rescale: bool = True) -> CKKSCiphertext:
    """Homomorphic multiplication with relinearization and optional rescaling."""
    assert ct1.level == ct2.level
    q = keys.q_chain[ct1.level]
    d0 = poly_mul_negacyclic(ct1.c0, ct2.c0, q)
    d1 = poly_add_mod(poly_mul_negacyclic(ct1.c0, ct2.c1, q), poly_mul_negacyclic(ct1.c1, ct2.c0, q), q)
    d2 = poly_mul_negacyclic(ct1.c1, ct2.c1, q)

    # Relinearize d2*s^2 using rlk mod P*Q_L, scaled down by P
    pq = keys.p_special * keys.q_chain[-1]
    d2_c = [center_mod(x, q) for x in d2]
    p0 = poly_mul_negacyclic(d2_c, keys.rlk[0], pq)
    p1 = poly_mul_negacyclic(d2_c, keys.rlk[1], pq)
    p_s = keys.p_special

    def _scale_p(poly: Sequence[int]) -> List[int]:
        out: List[int] = []
        for c in poly:
            cent = center_mod(c, pq)
            val = (cent + (p_s // 2 if cent >= 0 else -(p_s // 2))) // p_s
            out.append(val % q)
        return out

    c0 = poly_add_mod(d0, _scale_p(p0), q)
    c1 = poly_add_mod(d1, _scale_p(p1), q)
    prod = CKKSCiphertext(c0=c0, c1=c1, level=ct1.level, scale=ct1.scale * ct2.scale)
    return ckks_rescale(keys, prod) if do_rescale else prod


def run_benchmarks() -> Dict[str, object]:
    keys = ckks_keygen(n=16, max_level=4, scale_bits=20, seed=42)
    rng = random.Random(123)
    vec = [0.25, -0.5, 0.75, 1.1, -0.8, 0.4, 0.9, -0.3]

    ct_rescaled = ckks_encrypt(keys, vec, rng)
    ct_unrescaled = ckks_encrypt(keys, vec, random.Random(123))

    # Measure repeated squaring: depth 1 (x^2), depth 2 (x^4), depth 3 (x^8)
    depth_rows: List[Dict[str, object]] = []
    cur_r = ct_rescaled
    cur_u = ct_unrescaled
    expected = list(vec)

    for depth in (1, 2, 3):
        expected = [x * x for x in expected]
        cur_r = ckks_mul(keys, cur_r, cur_r, do_rescale=True)
        cur_u = ckks_mul(keys, cur_u, cur_u, do_rescale=False)

        dec_r = ckks_decrypt(keys, cur_r)
        dec_u = ckks_decrypt(keys, cur_u)

        err_r = max(abs(a - b) for a, b in zip(dec_r, expected))
        err_u = max(abs(a - b) for a, b in zip(dec_u, expected))
        depth_rows.append(
            {
                "depth": depth,
                "expr": f"x^{1 << depth}",
                "rescaled_max_err": round(err_r, 8),
                "unrescaled_max_err": round(err_u, 8),
                "rescaled_log2_scale": round(math.log2(cur_r.scale), 1),
                "unrescaled_log2_scale": round(math.log2(cur_u.scale), 1),
                "remaining_level": cur_r.level,
            }
        )

    # Also evaluate a degree-3 polynomial P(x) = x^2 + x homomorphically
    ct_x = ckks_encrypt(keys, vec, rng)
    ct_x2 = ckks_mul(keys, ct_x, ct_x, do_rescale=True)
    # Match level for addition by rescaling ct_x (multiply by 1 or drop modulus)
    ct_one = ckks_encrypt(keys, [1.0] * 8, rng)
    ct_x_lvl = ckks_mul(keys, ct_x, ct_one, do_rescale=True)
    ct_poly = ckks_add(keys, ct_x2, ct_x_lvl)
    dec_poly = ckks_decrypt(keys, ct_poly)
    exp_poly = [x * x + x for x in vec]
    poly_err = max(abs(a - b) for a, b in zip(dec_poly, exp_poly))

    return {
        "ring_dim_n": keys.n,
        "slots": keys.n // 2,
        "scale_bits": 20,
        "depth_rows": depth_rows,
        "poly_x2_plus_x_max_err": round(poly_err, 8),
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="CKKS Ciphertext Scale Growth (log2 Delta): Rescaled vs. Unrescaled",
        subtitle="Without rescaling, scale doubles exponentially per multiplication and overflows Q_L",
        categories=[f"Depth {r['depth']} ({r['expr']})" for r in res["depth_rows"]],
        series=[
            ("With CKKS Rescaling", [r["rescaled_log2_scale"] for r in res["depth_rows"]]),
            ("Without Rescaling", [r["unrescaled_log2_scale"] for r in res["depth_rows"]]),
        ],
        y_label="log2(Ciphertext Scale)",
        out_path=out_dir / "ckks_scale_growth.svg",
    )

    bar_chart(
        title="CKKS Rescaled Approximation Error Across Multiplicative Depth",
        subtitle="Max absolute slot error (x1e-6) across 8 SIMD slots (Delta = 2^20)",
        labels=[f"Depth {r['depth']} ({r['expr']})" for r in res["depth_rows"]],
        values=[round(r["rescaled_max_err"] * 1e6, 2) for r in res["depth_rows"]],
        y_label="Max Slot Error (1e-6)",
        out_path=out_dir / "ckks_approximation_error.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
