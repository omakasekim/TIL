#!/usr/bin/env python3
"""Verifiable Delay Functions (VDFs): Wesolowski & Pietrzak Proofs Simulator.

Implements:
1. RSA-Group Sequential Evaluator: computes y = x^(2^T) mod N via T inherently
   sequential modular squarings (cannot be parallelized without knowing phi(N)).
   All group elements live in Z_N* / {1, -1} and are written as min(v, N - v).
   Without that step -1 has known order 2, and both proofs below can be forged
   for the false output N - y.
2. Wesolowski's VDF Proof (O(1) proof size = 1 group element):
   - Fiat-Shamir hash-to-prime l = H_prime(x, y, T).
   - Prover computes quotient q = floor(2^T / l) (via streaming long-division
     without materializing 2^T!) and outputs pi = x^q mod N.
   - Verifier computes r = 2^T mod l in O(log T) time and checks
     pi^l * x^r == y (mod N).
3. Pietrzak's Recursive Halving Proof (O(log T) group elements):
   - Recursively bisects T -> T/2 by publishing midpoint mu = x^(2^(T/2)) mod N
     and folding (x, y) -> (x^r * mu, mu^r * y) with Fiat-Shamir challenge r.
   - Verifier checks all log2(T) halving steps in O(log T) modular multiplications.
4. Benchmarks across T in {1024, 4096, 16384, 65536}: measures prover evaluation
   time O(T), Wesolowski vs. Pietrzak verification time O(log T), verifier speedup,
   proof size, and soundness rejection of forged outputs.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


def _is_probable_prime(n: int) -> bool:
    if n < 2:
        return False
    small = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
    for p in small:
        if n == p:
            return True
        if n % p == 0:
            return False
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in (2, 3, 5, 7, 11, 13, 17):
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _next_prime(start: int) -> int:
    cand = start if start % 2 == 1 else start + 1
    while not _is_probable_prime(cand):
        cand += 2
    return cand


# 255-bit demo modulus N = (2^127 - 1) * (2^127 + 1059). Its factors are public, so anyone can
# shortcut the delay. A real VDF needs a 2048-bit N whose factors nobody knows.
RSA_N = _next_prime((1 << 127) - 1) * _next_prime((1 << 127) + 1001)


def canonical(v: int, n: int = RSA_N) -> int:
    """Representative of {v, -v} in Z_N* / {1, -1}: the smaller of v and N - v."""
    v %= n
    return min(v, n - v)


def is_group_element(v: int, n: int = RSA_N) -> bool:
    """Accept only the canonical form, so that N - v and v + N are refused."""
    return 0 < v <= n // 2 and math.gcd(v, n) == 1


def hash_to_prime(x: int, y: int, t: int, bits: int = 64) -> int:
    """Deterministic Fiat-Shamir hash-to-prime l for Wesolowski's VDF."""
    ctr = 0
    while True:
        digest = hashlib.sha256(f"wesolowski:{x}:{y}:{t}:{ctr}".encode()).digest()
        cand = (int.from_bytes(digest[: bits // 8], "big") | 1 | (1 << (bits - 1)))
        if _is_probable_prime(cand):
            return cand
        ctr += 1


def fs_challenge(x: int, y: int, mu: int, bits: int = 64) -> int:
    digest = hashlib.sha256(f"pietrzak:{x}:{y}:{mu}".encode()).digest()
    return (int.from_bytes(digest[: bits // 8], "big") % ((1 << bits) - 2)) + 2


def vdf_eval(x: int, t: int, n: int = RSA_N) -> int:
    """Sequential VDF evaluation: y = x^(2^T) mod N, in canonical form."""
    cur = x % n
    for _ in range(t):
        cur = (cur * cur) % n
    return canonical(cur, n)


def wesolowski_prove(x: int, y: int, t: int, n: int = RSA_N) -> Tuple[int, int]:
    """Compute Wesolowski O(1) proof pi = x^(floor(2^T / l)) mod N via streaming long division."""
    l_prime = hash_to_prime(x, y, t)
    pi = 1
    rem = 1
    for _ in range(t):
        rem2 = rem << 1
        bit = rem2 // l_prime
        rem = rem2 % l_prime
        pi = (pi * pi) % n
        if bit:
            pi = (pi * x) % n
    return canonical(pi, n), l_prime


def wesolowski_verify(x: int, y: int, t: int, pi: int, n: int = RSA_N) -> bool:
    """Verify Wesolowski proof in O(log T): check pi^l * x^(2^T mod l) == y in Z_N* / {1, -1}."""
    if not (is_group_element(y, n) and is_group_element(pi, n)):
        return False
    l_prime = hash_to_prime(x, y, t)
    r = pow(2, t, l_prime)
    lhs = (pow(pi, l_prime, n) * pow(x, r, n)) % n
    return canonical(lhs, n) == y


def pietrzak_prove(x: int, y: int, t: int, n: int = RSA_N) -> List[int]:
    """Compute Pietrzak recursive halving proof (log2(T) group elements)."""
    assert t > 0 and (t & (t - 1)) == 0, "T must be a power of 2 for Pietrzak halving"
    proof: List[int] = []
    cur_x, cur_y, cur_t = canonical(x, n), canonical(y, n), t
    while cur_t > 1:
        half = cur_t // 2
        mu = vdf_eval(cur_x, half, n)
        proof.append(mu)
        r = fs_challenge(cur_x, cur_y, mu)
        cur_x = canonical(pow(cur_x, r, n) * mu, n)
        cur_y = canonical(pow(mu, r, n) * cur_y, n)
        cur_t = half
    return proof


def pietrzak_verify(x: int, y: int, t: int, proof: List[int], n: int = RSA_N) -> bool:
    """Verify Pietrzak proof in O(log T) modular exponentiations."""
    if not is_group_element(y, n):
        return False
    cur_x, cur_y, cur_t = canonical(x, n), y, t
    for mu in proof:
        if cur_t <= 1 or not is_group_element(mu, n):
            return False
        r = fs_challenge(cur_x, cur_y, mu)
        cur_x = canonical(pow(cur_x, r, n) * mu, n)
        cur_y = canonical(pow(mu, r, n) * cur_y, n)
        cur_t //= 2
    return cur_t == 1 and canonical(cur_x * cur_x, n) == cur_y


def run_benchmarks() -> Dict[str, object]:
    x = 1234567890123456789
    rows: List[Dict[str, object]] = []

    for t in (1024, 4096, 16384, 65536):
        t0 = time.perf_counter()
        y = vdf_eval(x, t)
        eval_ms = (time.perf_counter() - t0) * 1000.0

        tw0 = time.perf_counter()
        pi_w, _ = wesolowski_prove(x, y, t)
        w_prove_ms = (time.perf_counter() - tw0) * 1000.0

        tw1 = time.perf_counter()
        ok_w = wesolowski_verify(x, y, t, pi_w)
        w_verify_ms = (time.perf_counter() - tw1) * 1000.0
        assert ok_w and not wesolowski_verify(x, (y + 1) % RSA_N, t, pi_w)

        tp0 = time.perf_counter()
        proof_p = pietrzak_prove(x, y, t)
        p_prove_ms = (time.perf_counter() - tp0) * 1000.0

        tp1 = time.perf_counter()
        ok_p = pietrzak_verify(x, y, t, proof_p)
        p_verify_ms = (time.perf_counter() - tp1) * 1000.0
        assert ok_p and not pietrzak_verify(x, (y + 1) % RSA_N, t, proof_p)

        rows.append(
            {
                "T": t,
                "eval_ms": round(eval_ms, 3),
                "wesolowski_verify_ms": round(w_verify_ms, 3),
                "pietrzak_verify_ms": round(p_verify_ms, 3),
                "wesolowski_proof_elems": 1,
                "pietrzak_proof_elems": len(proof_p),
                "wesolowski_speedup_x": round(eval_ms / max(w_verify_ms, 1e-4), 1),
            }
        )

    return {"rsa_bits": RSA_N.bit_length(), "vdf_rows": rows}


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="VDF Prover Sequential Eval O(T) vs. Verifier Time O(log T)",
        subtitle="256-bit RSA group: Wesolowski & Pietrzak verification stays sub-millisecond as T scales",
        categories=[f"T={r['T']}" for r in res["vdf_rows"]],
        series=[
            ("Eval O(T) (ms)", [r["eval_ms"] for r in res["vdf_rows"]]),
            ("Wesolowski Verify (ms)", [r["wesolowski_verify_ms"] for r in res["vdf_rows"]]),
            ("Pietrzak Verify (ms)", [r["pietrzak_verify_ms"] for r in res["vdf_rows"]]),
        ],
        y_label="Latency (ms)",
        out_path=out_dir / "vdf_eval_vs_verify.svg",
    )

    grouped_bar_chart(
        title="VDF Proof Size: Wesolowski O(1) vs. Pietrzak O(log T)",
        subtitle="Number of RSA group elements transmitted in the VDF proof",
        categories=[f"T={r['T']}" for r in res["vdf_rows"]],
        series=[
            ("Wesolowski O(1)", [r["wesolowski_proof_elems"] for r in res["vdf_rows"]]),
            ("Pietrzak O(log T)", [r["pietrzak_proof_elems"] for r in res["vdf_rows"]]),
        ],
        y_label="Proof Group Elements",
        out_path=out_dir / "vdf_proof_sizes.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
