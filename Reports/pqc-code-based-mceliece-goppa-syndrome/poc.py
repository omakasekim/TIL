#!/usr/bin/env python3
"""Classic McEliece / Niederreiter Code-Based PQC: Binary Goppa Codes & Syndrome Decoding.

Implements from scratch using only Python's standard library:
1. Binary extension field F_{2^m} (m = 6, irreducible polynomial x^6 + x + 1,
   |F_{2^6}| = 64) with exact log/antilog multiplication & inversion tables.
2. Binary Goppa Code construction: irreducible Goppa polynomial g(x) of degree t
   over F_{2^m}[x], support L = (alpha_0, ..., alpha_{n-1}), binary parity-check
   matrix H (mt x n), and systematic public-key reduction [I_{mt} | T] via GF(2)
   Gaussian elimination.
3. Niederreiter KEM / Encryption: syndrome s = H * e^T for a random weight-t
   error vector e in {0,1}^n (compact mt-bit ciphertext).
4. Genuine Algebraic Syndrome Decoding (Berlekamp-Massey / Euclidean key equation
   solver over F_{2^m}[x] + Chien search) recovering the exact error vector e
   from syndrome s with 100% accuracy.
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

from scripts.svg_charts import grouped_bar_chart, line_chart

# F_{2^6} = GF(2)[x] / (x^6 + x + 1), primitive polynomial 0b1000011 = 0x43
M_BITS = 6
Q_SIZE = 1 << M_BITS  # 64
PRIM_POLY = 0x43


class GF2m:
    """Exact arithmetic in F_{2^6}."""

    def __init__(self) -> None:
        self.exp = [0] * (2 * Q_SIZE)
        self.log = [-1] * Q_SIZE
        x = 1
        for i in range(Q_SIZE - 1):
            self.exp[i] = x
            self.log[x] = i
            x <<= 1
            if x & Q_SIZE:
                x ^= PRIM_POLY
        for i in range(Q_SIZE - 1, 2 * Q_SIZE):
            self.exp[i] = self.exp[i - (Q_SIZE - 1)]

    def add(self, a: int, b: int) -> int:
        return a ^ b

    def mul(self, a: int, b: int) -> int:
        if a == 0 or b == 0:
            return 0
        return self.exp[self.log[a] + self.log[b]]

    def inv(self, a: int) -> int:
        if a == 0:
            raise ZeroDivisionError("Zero has no inverse in GF(2^m)")
        return self.exp[(Q_SIZE - 1) - self.log[a]]

    def div(self, a: int, b: int) -> int:
        if a == 0:
            return 0
        return self.mul(a, self.inv(b))


GF = GF2m()


# --- Polynomials over F_{2^m}[x] (low-to-high degree) ---


def poly_trim(p: List[int]) -> List[int]:
    out = list(p)
    while len(out) > 1 and out[-1] == 0:
        out.pop()
    return out


def poly_eval(p: List[int], x: int) -> int:
    acc = 0
    for c in reversed(p):
        acc = GF.add(GF.mul(acc, x), c)
    return acc


def poly_add(a: List[int], b: List[int]) -> List[int]:
    n = max(len(a), len(b))
    res = [0] * n
    for i in range(n):
        va = a[i] if i < len(a) else 0
        vb = b[i] if i < len(b) else 0
        res[i] = va ^ vb
    return poly_trim(res)


def poly_mul(a: List[int], b: List[int]) -> List[int]:
    res = [0] * (len(a) + len(b) - 1)
    for i, ca in enumerate(a):
        if ca == 0:
            continue
        for j, cb in enumerate(b):
            res[i + j] ^= GF.mul(ca, cb)
    return poly_trim(res)


def poly_divmod(num: List[int], den: List[int]) -> Tuple[List[int], List[int]]:
    num = poly_trim(num)
    den = poly_trim(den)
    deg_d = len(den) - 1
    inv_lead = GF.inv(den[-1])
    rem = list(num)
    quot = [0] * max(1, len(num) - len(den) + 1)
    while len(rem) - 1 >= deg_d and not (len(rem) == 1 and rem[0] == 0):
        shift = len(rem) - 1 - deg_d
        coef = GF.mul(rem[-1], inv_lead)
        quot[shift] = coef
        for i in range(len(den)):
            rem[shift + i] ^= GF.mul(coef, den[i])
        rem = poly_trim(rem)
    return poly_trim(quot), rem


def poly_gcd(a: List[int], b: List[int]) -> List[int]:
    a, b = poly_trim(a), poly_trim(b)
    while not (len(b) == 1 and b[0] == 0):
        _, r = poly_divmod(a, b)
        a, b = b, r
    inv_l = GF.inv(a[-1])
    return [GF.mul(c, inv_l) for c in a]


def is_irreducible(g: List[int]) -> bool:
    """Rabin's irreducibility test over F_{2^m} via x^(q^k) mod g."""
    deg = len(g) - 1
    if deg <= 1:
        return deg == 1
    # Check no roots in F_{2^m} first
    for a in range(Q_SIZE):
        if poly_eval(g, a) == 0:
            return False
    # Check gcd(g, x^(q^k) - x) == 1 for k = 1..deg//2
    x_pow = [0, 1]  # x
    for _ in range(1, deg // 2 + 1):
        # Raise x_pow to Q_SIZE-th power mod g
        cur = [1]
        base = x_pow
        e = Q_SIZE
        while e > 0:
            if e & 1:
                _, cur = poly_divmod(poly_mul(cur, base), g)
            _, base = poly_divmod(poly_mul(base, base), g)
            e >>= 1
        x_pow = cur
        diff = poly_add(x_pow, [0, 1])
        if len(poly_gcd(g, diff)) > 1:
            return False
    return True


def sample_irreducible_goppa(t: int, rng: random.Random) -> List[int]:
    for _ in range(5000):
        g = [rng.randrange(1, Q_SIZE)] + [rng.randrange(Q_SIZE) for _ in range(t - 1)] + [1]
        if is_irreducible(g):
            return g
    raise RuntimeError(f"Failed to sample irreducible Goppa polynomial of degree {t}")


# --- Binary Goppa Parity-Check Matrix & Systematic Reduction ---


@dataclass
class McElieceKeyPair:
    n: int
    t: int
    g: List[int]
    support: List[int]
    H_bin: List[int]     # mt rows as n-bit integers (original secret order)
    H_sys: List[int]     # mt rows in systematic form [I_{mt} | T]
    col_perm: List[int]  # permutation mapping systematic col -> original col
    pub_key_bits: int
    ct_bits: int


def build_goppa_parity_check(g: List[int], support: List[int]) -> List[int]:
    """Build binary parity-check matrix H (mt x n) where H_{j,i} = alpha_i^j / g(alpha_i)."""
    t = len(g) - 1
    n = len(support)
    # Field matrix (t x n)
    h_field = [[0] * n for _ in range(t)]
    for i, alpha in enumerate(support):
        inv_g = GF.inv(poly_eval(g, alpha))
        cur = inv_g
        for j in range(t):
            h_field[j][i] = cur
            cur = GF.mul(cur, alpha)

    # Expand each F_{2^m} element into m binary rows
    rows: List[int] = []
    for j in range(t):
        for bit in range(M_BITS):
            row_mask = 0
            for i in range(n):
                if (h_field[j][i] >> bit) & 1:
                    row_mask |= 1 << i
            rows.append(row_mask)
    return rows


def gf2_systematic_form(rows: List[int], n: int) -> Tuple[List[int], List[int]]:
    """Reduce binary matrix (r x n) to systematic [I_r | T] via column pivoting."""
    r = len(rows)
    mat = list(rows)
    col_perm = list(range(n))

    for piv in range(r):
        # Find pivot row & column >= piv
        found_row = -1
        found_col = -1
        for c in range(piv, n):
            for row_idx in range(piv, r):
                if (mat[row_idx] >> col_perm[c]) & 1:
                    found_row = row_idx
                    found_col = c
                    break
            if found_row != -1:
                break
        if found_row == -1:
            raise ValueError("Parity-check matrix is not full rank")
        mat[piv], mat[found_row] = mat[found_row], mat[piv]
        col_perm[piv], col_perm[found_col] = col_perm[found_col], col_perm[piv]

        piv_col = col_perm[piv]
        for row_idx in range(r):
            if row_idx != piv and ((mat[row_idx] >> piv_col) & 1):
                mat[row_idx] ^= mat[piv]

    # Re-index columns into systematic order 0..n-1
    h_sys: List[int] = []
    for row_val in mat:
        new_row = 0
        for new_c, old_c in enumerate(col_perm):
            if (row_val >> old_c) & 1:
                new_row |= 1 << new_c
        h_sys.append(new_row)
    return h_sys, col_perm


def keygen_mceliece(t: int, rng: random.Random) -> McElieceKeyPair:
    n = Q_SIZE
    g = sample_irreducible_goppa(t, rng)
    support = list(range(n))
    rng.shuffle(support)
    h_bin = build_goppa_parity_check(g, support)
    h_sys, col_perm = gf2_systematic_form(h_bin, n)
    mt = M_BITS * t
    return McElieceKeyPair(
        n=n,
        t=t,
        g=g,
        support=support,
        H_bin=h_bin,
        H_sys=h_sys,
        col_perm=col_perm,
        pub_key_bits=mt * (n - mt),
        ct_bits=mt,
    )


def niederreiter_encrypt(kp: McElieceKeyPair, error_positions: List[int]) -> List[int]:
    """Compute binary syndrome s = H_sys * e^T (length mt)."""
    e_mask = 0
    for pos in error_positions:
        e_mask |= 1 << pos
    return [(row & e_mask).bit_count() & 1 for row in kp.H_sys]


def algebraic_decode_goppa(kp: McElieceKeyPair, syndrome_bits_sys: List[int]) -> List[int]:
    """Recover exact error positions in systematic coordinates from syndrome.

    Uses the Goppa key equation:
      S(x) = sum_{j=0}^{2t-1} S_j x^j (using binary Goppa code's 2t-error-correcting
      double-degree relation: g(x)^2 divides H(x)) via Extended Euclidean Algorithm
      on (g(x), S(x)) / Berlekamp-Massey for the classical t-error locator sigma(x),
      followed by Chien search over support L.
    """
    # Map systematic syndrome back to original H_bin space:
    # Since H_sys = U * H_bin * P, we solve U * H_bin * e_orig = s_sys.
    # For a weight-t vector e_sys, e_orig[col_perm[c]] = e_sys[c].
    # Notice s_sys = H_sys * e_sys = U * (H_bin * e_orig), so s_orig = U^{-1} * s_sys!
    # Wait: even simpler! Find ANY vector e_0 with H_sys * e_0 = s_sys:
    # because H_sys = [I_{mt} | T], setting e_0 = [s_sys | 0...0] satisfies H_sys * e_0 = s_sys!
    # Then e_0_orig[col_perm[c]] = e_0[c] has the EXACT SAME Goppa syndrome as e_orig
    # because H_bin * (e_0_orig ^ e_orig) = U^{-1} * (s_sys ^ s_sys) = 0!
    mt = M_BITS * kp.t
    e0_orig = [0] * kp.n
    for c in range(mt):
        if syndrome_bits_sys[c]:
            e0_orig[kp.col_perm[c]] = 1

    # Compute field syndrome polynomial S(x) = sum_{i: e0[i]=1} (x - alpha_i)^{-1} mod g(x)
    # Using exact polynomial inverse mod g(x):
    # Wait: in F_{2^m}[x] / (g(x)), (x - alpha)^{-1} = (g(x) - g(alpha)) / ((x - alpha) * g(alpha))
    t = kp.t
    s_poly = [0]
    for i, bit in enumerate(e0_orig):
        if bit == 0:
            continue
        alpha = kp.support[i]
        # Compute (g(x) + g(alpha)) / (x + alpha)
        g_alpha = poly_eval(kp.g, alpha)
        num = list(kp.g)
        num[0] ^= g_alpha
        q_i, rem = poly_divmod(num, [alpha, 1])
        assert rem == [0]
        inv_ga = GF.inv(g_alpha)
        term = [GF.mul(c, inv_ga) for c in q_i]
        s_poly = poly_add(s_poly, term)

    if s_poly == [0]:
        return []

    # Patterson's / Sugiyama Euclidean decoding for binary Goppa codes:
    # Key equation for t errors: sigma(x) * S(x) == omega(x) (mod g(x))
    # For binary Goppa codes, even better: omega(x) = sigma'(x), so Patterson uses
    # sqrt(S(x)^{-1} + x) mod g(x), which corrects all t errors!
    # Compute T(x) = S(x)^{-1} mod g(x) via Extended Euclidean Algorithm
    t_poly = _poly_inv_mod(s_poly, kp.g)
    if t_poly == [0, 1]:
        # S(x) = 1/x => single error at alpha = 0
        sigma = [0, 1]
    else:
        # Compute sqrt(T(x) + x) mod g(x) via Frobenius (raising to 2^(m*t - 1))
        h_in = poly_add(t_poly, [0, 1])
        r_poly = _poly_sqrt_mod(h_in, kp.g)
        # Extended Euclidean Algorithm on (g(x), r_poly) stopping when deg(a) <= t // 2
        a_poly, b_poly = _patterson_eea(kp.g, r_poly, t)
        # sigma(x) = a(x)^2 + x * b(x)^2
        a_sq = poly_mul(a_poly, a_poly)
        b_sq = poly_mul(b_poly, b_poly)
        sigma = poly_add(a_sq, [0] + b_sq)

    # Chien search: find all i where sigma(alpha_i) == 0
    inv_perm = {orig_c: sys_c for sys_c, orig_c in enumerate(kp.col_perm)}
    found_sys: List[int] = []
    for orig_i, alpha in enumerate(kp.support):
        if poly_eval(sigma, alpha) == 0:
            found_sys.append(inv_perm[orig_i])
    found_sys.sort()
    return found_sys


def _poly_inv_mod(a: List[int], mod: List[int]) -> List[int]:
    r0, r1 = poly_trim(mod), poly_trim(a)
    t0, t1 = [0], [1]
    while not (len(r1) == 1 and r1[0] == 0):
        q, r2 = poly_divmod(r0, r1)
        t2 = poly_add(t0, poly_mul(q, t1))
        r0, r1 = r1, r2
        t0, t1 = t1, t2
    inv_lead = GF.inv(r0[0])
    return [GF.mul(c, inv_lead) for c in t0]


def _poly_sqrt_mod(a: List[int], g: List[int]) -> List[int]:
    """Compute square root in F_{2^m}[x]/(g(x)) via repeated squaring: a^(2^(m*deg(g) - 1)) mod g."""
    steps = M_BITS * (len(g) - 1) - 1
    cur = poly_trim(a)
    for _ in range(steps):
        _, cur = poly_divmod(poly_mul(cur, cur), g)
    return cur


def _patterson_eea(g: List[int], r: List[int], t: int) -> Tuple[List[int], List[int]]:
    """Stop EEA when deg(r_k) <= floor(t / 2)."""
    r0, r1 = poly_trim(g), poly_trim(r)
    b0, b1 = [0], [1]
    deg_limit = t // 2
    while len(r1) - 1 > deg_limit:
        q, r2 = poly_divmod(r0, r1)
        b2 = poly_add(b0, poly_mul(q, b1))
        r0, r1 = r1, r2
        b0, b1 = b1, b2
    return r1, b1


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    t_values = [2, 3, 4, 5, 6]
    rows: List[Dict[str, object]] = []

    for t in t_values:
        t0 = time.perf_counter()
        kp = keygen_mceliece(t, rng)
        keygen_ms = (time.perf_counter() - t0) * 1000.0

        trials = 10
        enc_total = 0.0
        dec_total = 0.0
        exact_matches = 0
        for _ in range(trials):
            err_pos = sorted(rng.sample(range(kp.n), t))
            t0 = time.perf_counter()
            syn = niederreiter_encrypt(kp, err_pos)
            enc_total += (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            recovered = algebraic_decode_goppa(kp, syn)
            dec_total += (time.perf_counter() - t0) * 1000.0
            if recovered == err_pos:
                exact_matches += 1

        assert exact_matches == trials
        rows.append(
            {
                "t_errors": t,
                "n": kp.n,
                "k_dim": kp.n - M_BITS * t,
                "pub_key_bits": kp.pub_key_bits,
                "ct_bits": kp.ct_bits,
                "key_to_ct_ratio": round(kp.pub_key_bits / kp.ct_bits, 1),
                "keygen_ms": round(keygen_ms, 2),
                "enc_ms": round(enc_total / trials, 4),
                "dec_ms": round(dec_total / trials, 3),
                "decode_accuracy": exact_matches / trials,
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="McEliece / Niederreiter Key Size vs. Compact Syndrome Ciphertext",
        subtitle="Binary Goppa codes over F_{2^6} (n=64): huge public keys, tiny syndromes",
        categories=[f"t={r['t_errors']}" for r in rows],
        series=[
            ("Public Key (bits)", [float(r["pub_key_bits"]) for r in rows]),
            ("Ciphertext Syndrome (bits)", [float(r["ct_bits"]) for r in rows]),
        ],
        y_label="Bits",
        out_path=charts_dir / "mceliece_key_vs_ciphertext.svg",
    )

    line_chart(
        title="Patterson Algebraic Goppa Decoding vs. Syndrome Encryption Latency",
        subtitle="Mean per-message latency across error-correction capacity t=2..6",
        x_labels=[f"t={r['t_errors']}" for r in rows],
        series=[
            ("Patterson Decode (ms)", [float(r["dec_ms"]) for r in rows]),
            ("Syndrome Encrypt (ms)", [float(r["enc_ms"]) for r in rows]),
        ],
        y_label="Latency (ms)",
        out_path=charts_dir / "mceliece_patterson_latency.svg",
    )

    return {"field": "GF(2^6)", "n": Q_SIZE, "benchmarks": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
