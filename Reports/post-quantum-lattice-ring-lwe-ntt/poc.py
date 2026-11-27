#!/usr/bin/env python3
"""Post-Quantum Lattice Cryptography: Ring-LWE Encryption & Negacyclic NTT.

Implements:
1. Negacyclic Number Theoretic Transform (NTT) and inverse NTT in R_q = Z_q[x]/(x^n + 1)
   with q = 12289 (supports primitive 2n-th roots of unity up to n = 2048).
2. Exact Schoolbook O(n^2) negacyclic polynomial multiplication vs. O(n log n) NTT
   multiplication with exact coefficient-wise verification and operation counting.
3. Ring-LWE Public-Key Encryption (KeyGen, Encrypt, Decrypt) with centered-binomial
   noise distribution, benchmarking decryption success rate vs. noise bound.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

Q = 12289  # Prime q = 3 * 2^12 + 1 (NewHope / Falcon NTT prime)
PRIM_ROOT = 11  # Primitive root modulo 12289


def _bit_reverse(x: int, bits: int) -> int:
    res = 0
    for _ in range(bits):
        res = (res << 1) | (x & 1)
        x >>= 1
    return res


def poly_mul_schoolbook(a: List[int], b: List[int], q: int = Q) -> Tuple[List[int], int]:
    """Exact O(n^2) negacyclic multiplication in Z_q[x]/(x^n + 1). Returns (product, mul_ops)."""
    n = len(a)
    res = [0] * n
    ops = 0
    for i in range(n):
        ai = a[i]
        for j in range(n):
            prod = ai * b[j]
            ops += 1
            if i + j < n:
                res[i + j] = (res[i + j] + prod) % q
            else:
                res[i + j - n] = (res[i + j - n] - prod) % q
    return res, ops


def _ntt_radix2(vec: List[int], root: int, q: int = Q) -> Tuple[List[int], int]:
    """In-place iterative Cooley-Tukey radix-2 NTT. Returns (transformed, mul_ops)."""
    n = len(vec)
    bits = n.bit_length() - 1
    a = [vec[_bit_reverse(i, bits)] % q for i in range(n)]
    ops = 0
    length = 2
    while length <= n:
        wlen = pow(root, n // length, q)
        half = length // 2
        for start in range(0, n, length):
            w = 1
            for j in range(half):
                u = a[start + j]
                v = (a[start + j + half] * w) % q
                ops += 1
                a[start + j] = (u + v) % q
                a[start + j + half] = (u - v) % q
                w = (w * wlen) % q
                ops += 1
        length <<= 1
    return a, ops


def poly_mul_ntt(a: List[int], b: List[int], q: int = Q) -> Tuple[List[int], int]:
    """Exact O(n log n) negacyclic multiplication in Z_q[x]/(x^n + 1) using 2n-th root twist."""
    n = len(a)
    assert (n & (n - 1)) == 0 and (q - 1) % (2 * n) == 0
    psi = pow(PRIM_ROOT, (q - 1) // (2 * n), q)
    psi_inv = pow(psi, q - 2, q)
    omega = (psi * psi) % q
    omega_inv = pow(omega, q - 2, q)

    ops = 0
    a_twisted = [0] * n
    b_twisted = [0] * n
    p_pow = 1
    for i in range(n):
        a_twisted[i] = (a[i] * p_pow) % q
        b_twisted[i] = (b[i] * p_pow) % q
        p_pow = (p_pow * psi) % q
        ops += 3

    fa, ops_fa = _ntt_radix2(a_twisted, omega, q)
    fb, ops_fb = _ntt_radix2(b_twisted, omega, q)
    fc = [(fa[i] * fb[i]) % q for i in range(n)]
    ops += ops_fa + ops_fb + n

    c_twisted, ops_inv = _ntt_radix2(fc, omega_inv, q)
    n_inv = pow(n, q - 2, q)
    res = [0] * n
    pinv_pow = 1
    for i in range(n):
        res[i] = (c_twisted[i] * n_inv % q) * pinv_pow % q
        pinv_pow = (pinv_pow * psi_inv) % q
        ops += 3
    ops += ops_inv
    return res, ops


def _sample_cbd(n: int, eta: int, rng: random.Random) -> List[int]:
    """Sample polynomial with centered binomial noise in [-eta, eta] mod Q."""
    out: List[int] = []
    for _ in range(n):
        val = sum(rng.randint(0, 1) for _ in range(eta)) - sum(rng.randint(0, 1) for _ in range(eta))
        out.append(val % Q)
    return out


def _poly_add(a: List[int], b: List[int], q: int = Q) -> List[int]:
    return [(x + y) % q for x, y in zip(a, b)]


def _poly_sub(a: List[int], b: List[int], q: int = Q) -> List[int]:
    return [(x - y) % q for x, y in zip(a, b)]


@dataclass(frozen=True)
class RlweKeyPair:
    n: int
    a: List[int]
    b: List[int]
    s: List[int]


def rlwe_keygen(n: int, eta: int, rng: random.Random) -> RlweKeyPair:
    a = [rng.randrange(Q) for _ in range(n)]
    s = _sample_cbd(n, eta, rng)
    e = _sample_cbd(n, eta, rng)
    a_s, _ = poly_mul_ntt(a, s)
    b = _poly_add(a_s, e)
    return RlweKeyPair(n=n, a=a, b=b, s=s)


def rlwe_encrypt(pk: RlweKeyPair, msg_bits: List[int], eta: int, rng: random.Random) -> Tuple[List[int], List[int]]:
    n = pk.n
    r = _sample_cbd(n, eta, rng)
    e1 = _sample_cbd(n, eta, rng)
    e2 = _sample_cbd(n, eta, rng)
    a_r, _ = poly_mul_ntt(pk.a, r)
    b_r, _ = poly_mul_ntt(pk.b, r)
    u = _poly_add(a_r, e1)
    half_q = Q // 2
    encoded = [(bit & 1) * half_q for bit in msg_bits]
    v = _poly_add(_poly_add(b_r, e2), encoded)
    return u, v


def rlwe_decrypt(sk: RlweKeyPair, ct: Tuple[List[int], List[int]]) -> List[int]:
    u, v = ct
    u_s, _ = poly_mul_ntt(u, sk.s)
    diff = _poly_sub(v, u_s)
    quarter = Q // 4
    three_quarter = (3 * Q) // 4
    return [1 if quarter <= c <= three_quarter else 0 for c in diff]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)

    dims = [32, 64, 128, 256]
    sb_ops_list: List[float] = []
    ntt_ops_list: List[float] = []
    mul_bench: Dict[str, Dict[str, object]] = {}

    for n in dims:
        a = [rng.randrange(Q) for _ in range(n)]
        b = [rng.randrange(Q) for _ in range(n)]
        p_sb, ops_sb = poly_mul_schoolbook(a, b)
        p_ntt, ops_ntt = poly_mul_ntt(a, b)
        assert p_sb == p_ntt, f"NTT mismatch at n={n}"
        sb_ops_list.append(float(ops_sb))
        ntt_ops_list.append(float(ops_ntt))
        mul_bench[f"n={n}"] = {
            "schoolbook_muls": ops_sb,
            "ntt_muls": ops_ntt,
            "speedup_x": round(ops_sb / ops_ntt, 2),
        }

    # Decryption reliability sweep across noise width eta at n=128
    etas = [4, 32, 96, 160, 240]
    trials = 25
    success_rates: List[float] = []
    rlwe_bench: Dict[str, float] = {}
    for eta in etas:
        ok = 0
        for _ in range(trials):
            kp = rlwe_keygen(128, eta, rng)
            msg = [rng.randint(0, 1) for _ in range(128)]
            ct = rlwe_encrypt(kp, msg, eta, rng)
            dec = rlwe_decrypt(kp, ct)
            if dec == msg:
                ok += 1
        rate = round(100.0 * ok / trials, 1)
        success_rates.append(rate)
        rlwe_bench[f"eta={eta}"] = rate

    grouped_bar_chart(
        title="Negacyclic Polynomial Multiplication Cost: Schoolbook vs. NTT",
        subtitle="Ring Z_12289[x]/(x^n + 1): O(n^2) schoolbook vs. O(n log n) twisted radix-2 NTT",
        categories=[f"n={n}" for n in dims],
        series=[("Schoolbook O(n^2)", sb_ops_list), ("Negacyclic NTT O(n log n)", ntt_ops_list)],
        y_label="Modular Multiplications",
        out_path=out_dir / "ntt_vs_schoolbook_ops.svg",
    )

    bar_chart(
        title="Ring-LWE Decryption Success Rate vs. Centered-Binomial Noise Width",
        subtitle="n=128, q=12289 (25 random 128-bit messages per noise parameter eta)",
        labels=[f"eta={e}" for e in etas],
        values=success_rates,
        y_label="Exact Message Recovery (%)",
        out_path=out_dir / "rlwe_decryption_success.svg",
        colors=["#34d399", "#34d399", "#38bdf8", "#f59e0b", "#f43f5e"],
    )

    return {
        "q": Q,
        "ntt_benchmarks": mul_bench,
        "rlwe_decryption_success_pct": rlwe_bench,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
