#!/usr/bin/env python3
"""Binius: Binary Tower Fields & Small-Field Multilinear Packing Simulator.

Implements:
1. Exact Fan-Paar / Wiedemann binary tower field arithmetic T_0 = F_2 subset T_1
   subset T_2 subset T_3 subset T_4 (GF(2^16)) using irreducible tower
   polynomials X_k^2 + X_k * X_{k-1} + 1 = 0 with recursive Karatsuba
   multiplication and multiplicative inversion.
2. Small-field witness packing: packing 1-bit (T_0), 2-bit (T_1), 4-bit (T_2),
   and 8-bit (T_3) witness elements into 16-bit T_4 extension elements with
   zero embedding overhead vs 256-bit prime-field embedding.
3. Multilinear Extension (MLE) evaluation over binary tower fields and a
   Fiat-Shamir sumcheck protocol verifying a quadratic packed witness relation
   sum_{x in {0,1}^s} (A(x) * B(x) + C(x)) = 0 in T_4.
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

from scripts.svg_charts import bar_chart, grouped_bar_chart

# Precomputed multiplication tables for small levels k <= 2 accelerate recursion
_MUL_CACHE: Dict[Tuple[int, int, int], int] = {}


def tower_add(a: int, b: int) -> int:
    """Addition in characteristic-2 binary tower fields is bitwise XOR."""
    return a ^ b


def tower_mul(a: int, b: int, level: int) -> int:
    """Exact recursive Karatsuba multiplication in binary tower field T_level.

    T_0 = GF(2)
    T_k = T_{k-1}[X_k] / (X_k^2 + X_{k-1} * X_k + 1) for k >= 1,
    where X_0 = 1 and X_k is represented by bit (1 << (2^(k-1))).
    """
    if a == 0 or b == 0:
        return 0
    if level == 0:
        return a & b & 1

    key = (level, a, b) if a <= b else (level, b, a)
    if level <= 3 and key in _MUL_CACHE:
        return _MUL_CACHE[key]

    half_bits = 1 << (level - 1)
    mask = (1 << half_bits) - 1
    a0, a1 = a & mask, a >> half_bits
    b0, b1 = b & mask, b >> half_bits

    # Karatsuba: (a0 + a1 X)(b0 + b1 X) = a0*b0 + ((a0+a1)(b0+b1) + a0*b0 + a1*b1) X + a1*b1 X^2
    # With X^2 = alpha * X + 1, where alpha = X_{level-1}
    p0 = tower_mul(a0, b0, level - 1)
    p1 = tower_mul(a1, b1, level - 1)
    pm = tower_mul(a0 ^ a1, b0 ^ b1, level - 1)

    alpha_p1 = tower_mul_by_alpha(p1, level - 1)
    lo = p0 ^ p1
    hi = pm ^ p0 ^ p1 ^ alpha_p1
    res = lo | (hi << half_bits)
    if level <= 3:
        _MUL_CACHE[key] = res
    return res


def tower_mul_by_alpha(a: int, level: int) -> int:
    """Multiply element a in T_level by the tower generator X_level."""
    if a == 0:
        return 0
    if level == 0:
        return a & 1
    half_bits = 1 << (level - 1)
    mask = (1 << half_bits) - 1
    a0, a1 = a & mask, a >> half_bits
    # (a0 + a1 * X_level) * X_level = a1 + (a0 + a1 * X_{level-1}) * X_level
    hi = a0 ^ tower_mul_by_alpha(a1, level - 1)
    lo = a1
    return lo | (hi << half_bits)


def tower_sq(a: int, level: int) -> int:
    """Squaring in T_level (Frobenius endomorphism is linear in char 2)."""
    return tower_mul(a, a, level)


def tower_inv(a: int, level: int) -> int:
    """Recursive multiplicative inverse in T_level via norm-conjugate descent."""
    if a == 0:
        raise ZeroDivisionError("Zero has no multiplicative inverse in T_k")
    if level == 0:
        return 1
    half_bits = 1 << (level - 1)
    mask = (1 << half_bits) - 1
    a0, a1 = a & mask, a >> half_bits
    if a1 == 0:
        return tower_inv(a0, level - 1)
    # Conjugate of (a0 + a1 X) is (a0 + a1 * alpha) + a1 * X
    # Norm N(a) = a0*(a0 + a1*alpha) + a1^2 in T_{level-1}
    a1_alpha = tower_mul_by_alpha(a1, level - 1)
    c0 = a0 ^ a1_alpha
    norm = tower_mul(a0, c0, level - 1) ^ tower_sq(a1, level - 1)
    norm_inv = tower_inv(norm, level - 1)
    inv_lo = tower_mul(c0, norm_inv, level - 1)
    inv_hi = tower_mul(a1, norm_inv, level - 1)
    return inv_lo | (inv_hi << half_bits)


def pack_subfield_vector(values: Sequence[int], sub_level: int, ext_level: int) -> List[int]:
    """Pack 2^(ext_level - sub_level) elements of T_{sub_level} into each T_{ext_level} word."""
    assert 0 <= sub_level <= ext_level
    sub_bits = 1 << sub_level
    packing_factor = 1 << (ext_level - sub_level)
    mask = (1 << sub_bits) - 1
    packed: List[int] = []
    for i in range(0, len(values), packing_factor):
        word = 0
        chunk = values[i : i + packing_factor]
        for j, v in enumerate(chunk):
            word |= (v & mask) << (j * sub_bits)
        packed.append(word)
    return packed


def unpack_subfield_vector(packed: Sequence[int], sub_level: int, ext_level: int, count: int) -> List[int]:
    """Unpack T_{sub_level} elements from T_{ext_level} words."""
    sub_bits = 1 << sub_level
    packing_factor = 1 << (ext_level - sub_level)
    mask = (1 << sub_bits) - 1
    out: List[int] = []
    for word in packed:
        for j in range(packing_factor):
            if len(out) == count:
                return out
            out.append((word >> (j * sub_bits)) & mask)
    return out


def mle_eval_tower(evals: Sequence[int], point: Sequence[int], level: int) -> int:
    """Evaluate multilinear extension over T_level at point in T_level^s.

    In characteristic 2, (1 - r) = (1 ^ r), so fold is:
    cur[i] ^ r * (cur[i] ^ cur[i+1]).
    """
    n = len(evals)
    assert n == (1 << len(point))
    cur = list(evals)
    for r in point:
        nxt = []
        for i in range(0, len(cur), 2):
            diff = cur[i] ^ cur[i + 1]
            nxt.append(cur[i] ^ tower_mul(r, diff, level))
        cur = nxt
    return cur[0]


def fiat_shamir_tower(transcript: Sequence[str], level: int) -> int:
    """Derive a deterministic challenge element in T_level."""
    bits = 1 << level
    mask = (1 << bits) - 1
    digest = hashlib.sha256("|".join(transcript).encode()).digest()
    val = int.from_bytes(digest[:4], "big") & mask
    return val if val != 0 else 1


@dataclass
class BiniusSumcheckProof:
    """Sumcheck proof for sum_{x in {0,1}^s} (A(x)*B(x) + C(x)) = claimed_sum over T_4."""

    round_polys: List[Tuple[int, int, int]]  # (p(0), p(1), p(alpha)) per round
    final_a: int
    final_b: int
    final_c: int
    challenges: List[int]


def _eval_deg2_from_3pts(y0: int, y1: int, ya: int, alpha: int, r: int, level: int) -> int:
    """Lagrange interpolation of degree <= 2 polynomial from (0, y0), (1, y1), (alpha, ya) in T_level."""
    # p(x) = y0 + c1*x + c2*x^2
    # y1 = y0 ^ c1 ^ c2  => c1 ^ c2 = y0 ^ y1
    # ya = y0 ^ c1*a ^ c2*a^2 = y0 ^ (y0^y1)*a ^ c2*(a^2 ^ a)
    a2_plus_a = tower_sq(alpha, level) ^ alpha
    rhs = ya ^ y0 ^ tower_mul(y0 ^ y1, alpha, level)
    c2 = tower_mul(rhs, tower_inv(a2_plus_a, level), level)
    c1 = (y0 ^ y1) ^ c2
    return y0 ^ tower_mul(c1, r, level) ^ tower_mul(c2, tower_sq(r, level), level)


def prove_binius_sumcheck(
    a_vec: Sequence[int],
    b_vec: Sequence[int],
    c_vec: Sequence[int],
    level: int = 4,
) -> Tuple[BiniusSumcheckProof, int]:
    """Prove sum_{x in {0,1}^s} (A(x) * B(x) + C(x)) = S over T_level."""
    n = len(a_vec)
    assert len(b_vec) == n and len(c_vec) == n and (n & (n - 1)) == 0
    rounds = n.bit_length() - 1
    alpha = 1 << (1 << (level - 1))  # X_level in T_level

    a_cur = list(a_vec)
    b_cur = list(b_vec)
    c_cur = list(c_vec)
    claimed_sum = 0
    for ai, bi, ci in zip(a_cur, b_cur, c_cur):
        claimed_sum ^= tower_mul(ai, bi, level) ^ ci

    transcript = [f"binius:L{level}:n{n}:S{claimed_sum}"]
    round_polys: List[Tuple[int, int, int]] = []
    challenges: List[int] = []

    for rnd in range(rounds):
        y0 = 0
        y1 = 0
        ya = 0
        for i in range(0, len(a_cur), 2):
            a0, a1 = a_cur[i], a_cur[i + 1]
            b0, b1 = b_cur[i], b_cur[i + 1]
            c0, c1 = c_cur[i], c_cur[i + 1]
            y0 ^= tower_mul(a0, b0, level) ^ c0
            y1 ^= tower_mul(a1, b1, level) ^ c1
            aa = a0 ^ tower_mul(alpha, a0 ^ a1, level)
            ba = b0 ^ tower_mul(alpha, b0 ^ b1, level)
            ca = c0 ^ tower_mul(alpha, c0 ^ c1, level)
            ya ^= tower_mul(aa, ba, level) ^ ca

        round_polys.append((y0, y1, ya))
        transcript.append(f"r{rnd}:{y0}:{y1}:{ya}")
        r = fiat_shamir_tower(transcript, level)
        challenges.append(r)

        a_cur = [a_cur[i] ^ tower_mul(r, a_cur[i] ^ a_cur[i + 1], level) for i in range(0, len(a_cur), 2)]
        b_cur = [b_cur[i] ^ tower_mul(r, b_cur[i] ^ b_cur[i + 1], level) for i in range(0, len(b_cur), 2)]
        c_cur = [c_cur[i] ^ tower_mul(r, c_cur[i] ^ c_cur[i + 1], level) for i in range(0, len(c_cur), 2)]

    return BiniusSumcheckProof(round_polys, a_cur[0], b_cur[0], c_cur[0], challenges), claimed_sum


def verify_binius_sumcheck(
    proof: BiniusSumcheckProof,
    claimed_sum: int,
    a_vec: Sequence[int],
    b_vec: Sequence[int],
    c_vec: Sequence[int],
    level: int = 4,
) -> bool:
    """Verify a Binius binary-tower sumcheck proof against MLE openings."""
    n = len(a_vec)
    rounds = n.bit_length() - 1
    if len(proof.round_polys) != rounds:
        return False
    alpha = 1 << (1 << (level - 1))
    transcript = [f"binius:L{level}:n{n}:S{claimed_sum}"]
    expected = claimed_sum
    challenges: List[int] = []

    for rnd, (y0, y1, ya) in enumerate(proof.round_polys):
        if (y0 ^ y1) != expected:
            return False
        transcript.append(f"r{rnd}:{y0}:{y1}:{ya}")
        r = fiat_shamir_tower(transcript, level)
        challenges.append(r)
        expected = _eval_deg2_from_3pts(y0, y1, ya, alpha, r, level)

    if (tower_mul(proof.final_a, proof.final_b, level) ^ proof.final_c) != expected:
        return False
    if mle_eval_tower(a_vec, challenges, level) != proof.final_a:
        return False
    if mle_eval_tower(b_vec, challenges, level) != proof.final_b:
        return False
    if mle_eval_tower(c_vec, challenges, level) != proof.final_c:
        return False
    return True


def run_benchmarks() -> Dict[str, object]:
    """Benchmark binary tower packing efficiency and sumcheck scaling."""
    rng = random.Random(2026)

    # 1. Witness packing overhead: 1024 witness values across subfield bit-widths
    n_witness = 1024
    packing_rows = []
    for sub_level, label in [(0, "1-bit (T0)"), (1, "2-bit (T1)"), (2, "4-bit (T2)"), (3, "8-bit (T3)")]:
        bits_per_elem = 1 << sub_level
        binius_bytes = (n_witness * bits_per_elem) // 8
        prime256_bytes = n_witness * 32  # 256-bit BN254/BLS12-381 scalar per witness
        goldilocks_bytes = n_witness * 8  # 64-bit prime field
        packing_rows.append(
            {
                "label": label,
                "bits": bits_per_elem,
                "binius_bytes": binius_bytes,
                "goldilocks_bytes": goldilocks_bytes,
                "prime256_bytes": prime256_bytes,
                "savings_vs_256_x": round(prime256_bytes / binius_bytes, 1),
            }
        )

    # 2. Sumcheck prover/verifier scaling over T_4 (GF(2^16)) with 1-bit witness entries
    sumcheck_rows = []
    for log_n in (6, 7, 8, 9):
        n = 1 << log_n
        a_vec = [rng.randint(0, 1) for _ in range(n)]
        b_vec = [rng.randint(0, 1) for _ in range(n)]
        c_vec = [tower_mul(a, b, 4) for a, b in zip(a_vec, b_vec)]  # forces sum = 0

        t0 = time.perf_counter()
        proof, claimed = prove_binius_sumcheck(a_vec, b_vec, c_vec, level=4)
        prove_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        ok = verify_binius_sumcheck(proof, claimed, a_vec, b_vec, c_vec, level=4)
        verify_ms = (time.perf_counter() - t1) * 1000.0
        assert ok and claimed == 0

        proof_bytes = len(proof.round_polys) * 3 * 2 + 3 * 2  # 2 bytes per T_4 elem
        sumcheck_rows.append(
            {
                "n": n,
                "log_n": log_n,
                "prove_ms": round(prove_ms, 3),
                "verify_ms": round(verify_ms, 3),
                "proof_bytes": proof_bytes,
            }
        )

    # Soundness check
    bad_c = list(c_vec)
    bad_c[0] ^= 1
    tampered_rejected = not verify_binius_sumcheck(proof, claimed, a_vec, b_vec, bad_c, level=4)
    assert tampered_rejected

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Binius Tower Packing vs Prime-Field Witness Footprint",
        subtitle="Bytes required to commit 1,024 small-field witness values",
        categories=[r["label"] for r in packing_rows],
        series=[
            ("Binius Tower (Packed)", [r["binius_bytes"] for r in packing_rows]),
            ("64-bit Goldilocks", [r["goldilocks_bytes"] for r in packing_rows]),
            ("256-bit Prime Field", [r["prime256_bytes"] for r in packing_rows]),
        ],
        y_label="Witness Bytes",
        out_path=charts_dir / "tower_packing_footprint.svg",
    )
    bar_chart(
        title="Binius Binary-Tower Sumcheck Prover Latency (T_4 = GF(2^16))",
        subtitle="Quadratic packed gate sumcheck over Boolean hypercube {0,1}^s",
        labels=[f"2^{r['log_n']} ({r['n']})" for r in sumcheck_rows],
        values=[r["prove_ms"] for r in sumcheck_rows],
        y_label="Prover Time (ms)",
        out_path=charts_dir / "binius_sumcheck_latency.svg",
    )

    return {
        "packing_rows": packing_rows,
        "sumcheck_rows": sumcheck_rows,
        "tampered_rejected": tampered_rejected,
    }


if __name__ == "__main__":
    results = run_benchmarks()
    print(json.dumps(results, indent=2))
