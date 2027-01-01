#!/usr/bin/env python3
"""TFHE Functional Bootstrapping & Blind Rotation Simulator.

Implements:
1. LWE encryption/decryption over Z_q (q = 2*N = 64) with binary secret key s.
2. RLWE and RGSW ciphertexts over R_Q = Z_Q[X]/(X^N + 1) (N = 32, Q = 65536)
   with base-B_g gadget decomposition and exact external product (RLWE x RGSW).
3. CMux gate + Blind Rotation accumulator computing X^{-b + sum a_i s_i} * T(X)
   homomorphically using RGSW bootstrapping keys BK_i = RGSW(s_i).
4. SampleExtract, key switching back to the LWE key and modulus switching to Z_64.
   The result is a refreshed LWE ciphertext whose noise is small regardless of the
   input noise, which allows unbounded homomorphic NAND depth. Without bootstrapping
   the sum -c1 - c2 doubles the noise and also leaves the +-8 encoding.
The evaluator never sees a secret key. The parameters are toy sizes (LWE dimension 6)
and give no security.
"""

from __future__ import annotations

import json
import math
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

N_RING = 32  # RLWE polynomial degree (X^32 + 1)
Q_LWE = 2 * N_RING  # 64 (maps LWE phase directly to monomial X^phase mod X^N+1)
Q_RLWE = 1 << 16  # 65536
BG_BITS = 4  # Gadget base B_g = 16, l = 4 levels
BG = 1 << BG_BITS
L_GADGET = 4
N_LWE = 6  # LWE dimension


def center_mod(x: int, q: int) -> int:
    v = x % q
    return v - q if v >= q // 2 else v


def poly_add(a: Sequence[int], b: Sequence[int], q: int) -> List[int]:
    return [(x + y) % q for x, y in zip(a, b)]


def poly_sub(a: Sequence[int], b: Sequence[int], q: int) -> List[int]:
    return [(x - y) % q for x, y in zip(a, b)]


def poly_mul_negacyclic(a: Sequence[int], b: Sequence[int], q: int) -> List[int]:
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


def poly_mul_monomial(poly: Sequence[int], k: int, q: int) -> List[int]:
    """Multiply poly(X) by X^k mod (X^N + 1) in Z_q."""
    n = len(poly)
    k = k % (2 * n)
    out = [0] * n
    for i, c in enumerate(poly):
        idx = i + k
        if idx < n:
            out[idx] = c % q
        elif idx < 2 * n:
            out[idx - n] = (-c) % q
        else:
            out[idx - 2 * n] = c % q
    return out


def gadget_decompose(poly: Sequence[int]) -> List[List[int]]:
    """Signed base-B_g decomposition of polynomial in Z_{Q_RLWE} into L_GADGET slices."""
    half_bg = BG // 2
    slices = [[0] * len(poly) for _ in range(L_GADGET)]
    for idx, coeff in enumerate(poly):
        val = coeff % Q_RLWE
        for lvl in range(L_GADGET):
            digit = val & (BG - 1)
            val >>= BG_BITS
            if digit >= half_bg:
                digit -= BG
                val += 1
            slices[lvl][idx] = digit
    return slices


@dataclass
class LWECiphertext:
    a: List[int]
    b: int


@dataclass
class RLWECiphertext:
    a: List[int]
    b: List[int]


@dataclass
class RGSWCiphertext:
    # 2*L_GADGET RLWE encryptions: first L encrypt -s*m*g_j, next L encrypt m*g_j
    rows_a: List[RLWECiphertext]
    rows_b: List[RLWECiphertext]


def lwe_encrypt(s: Sequence[int], bit: int, rng: random.Random, sigma: float = 0.9) -> LWECiphertext:
    """Encrypt bit in {0, 1} as Delta*bit (Delta = Q_LWE/4 = 16 -> 0 or 16; sign-encoded in Z_64)."""
    a = [rng.randrange(Q_LWE) for _ in range(len(s))]
    e = int(round(rng.gauss(0.0, sigma)))
    # Encode 0 -> -Q/8 (-8), 1 -> +Q/8 (+8) so NAND = (5*Q/8) - (c1 + c2) matches standard TFHE!
    msg = (Q_LWE // 8) if bit else (-Q_LWE // 8)
    b = (sum(ai * si for ai, si in zip(a, s)) + msg + e) % Q_LWE
    return LWECiphertext(a=a, b=b)


def lwe_phase(s: Sequence[int], ct: LWECiphertext) -> int:
    return center_mod(ct.b - sum(ai * si for ai, si in zip(ct.a, s)), Q_LWE)


def lwe_decrypt(s: Sequence[int], ct: LWECiphertext) -> int:
    return 1 if lwe_phase(s, ct) >= 0 else 0


def lwe_phase_error(s: Sequence[int], ct: LWECiphertext, bit: int) -> int:
    """Signed distance of the phase from the encoding (-8 or +8) of the correct bit."""
    expected = (Q_LWE // 8) if bit else (-Q_LWE // 8)
    return center_mod(lwe_phase(s, ct) - expected, Q_LWE)


def rlwe_encrypt(s_poly: Sequence[int], m_poly: Sequence[int], rng: random.Random, sigma: float = 1.5) -> RLWECiphertext:
    a = [rng.randrange(Q_RLWE) for _ in range(N_RING)]
    e = [int(round(rng.gauss(0.0, sigma))) for _ in range(N_RING)]
    a_s = poly_mul_negacyclic(a, s_poly, Q_RLWE)
    b = [(a_s[i] + m_poly[i] + e[i]) % Q_RLWE for i in range(N_RING)]
    return RLWECiphertext(a=a, b=b)


def rgsw_encrypt_bit(s_poly: Sequence[int], bit: int, rng: random.Random) -> RGSWCiphertext:
    """Encrypt scalar bit in {0, 1} as RGSW ciphertext with gadget powers B_g^j."""
    rows_a: List[RLWECiphertext] = []
    rows_b: List[RLWECiphertext] = []
    zero = [0] * N_RING
    for j in range(L_GADGET):
        g_j = 1 << (j * BG_BITS)
        # First L rows: RLWE(0) + (bit * g_j, 0)
        z_a = rlwe_encrypt(s_poly, zero, rng)
        z_a.a[0] = (z_a.a[0] + bit * g_j) % Q_RLWE
        rows_a.append(z_a)
        # Next L rows: RLWE(0) + (0, bit * g_j)
        z_b = rlwe_encrypt(s_poly, zero, rng)
        z_b.b[0] = (z_b.b[0] + bit * g_j) % Q_RLWE
        rows_b.append(z_b)
    return RGSWCiphertext(rows_a=rows_a, rows_b=rows_b)


def external_product(rlwe: RLWECiphertext, rgsw: RGSWCiphertext) -> RLWECiphertext:
    """Compute RLWE boxdot RGSW = sum_j (g^{-1}(a)_j * row_a[j] + g^{-1}(b)_j * row_b[j])."""
    dec_a = gadget_decompose(rlwe.a)
    dec_b = gadget_decompose(rlwe.b)
    out_a = [0] * N_RING
    out_b = [0] * N_RING
    for j in range(L_GADGET):
        da_mod = [x % Q_RLWE for x in dec_a[j]]
        db_mod = [x % Q_RLWE for x in dec_b[j]]
        out_a = poly_add(out_a, poly_mul_negacyclic(da_mod, rgsw.rows_a[j].a, Q_RLWE), Q_RLWE)
        out_b = poly_add(out_b, poly_mul_negacyclic(da_mod, rgsw.rows_a[j].b, Q_RLWE), Q_RLWE)
        out_a = poly_add(out_a, poly_mul_negacyclic(db_mod, rgsw.rows_b[j].a, Q_RLWE), Q_RLWE)
        out_b = poly_add(out_b, poly_mul_negacyclic(db_mod, rgsw.rows_b[j].b, Q_RLWE), Q_RLWE)
    return RLWECiphertext(a=out_a, b=out_b)


def cmux(selector: RGSWCiphertext, d0: RLWECiphertext, d1: RLWECiphertext) -> RLWECiphertext:
    """Homomorphic multiplexer: d0 + selector * (d1 - d0)."""
    diff = RLWECiphertext(
        a=poly_sub(d1.a, d0.a, Q_RLWE),
        b=poly_sub(d1.b, d0.b, Q_RLWE),
    )
    prod = external_product(diff, selector)
    return RLWECiphertext(
        a=poly_add(d0.a, prod.a, Q_RLWE),
        b=poly_add(d0.b, prod.b, Q_RLWE),
    )


def key_switch_keygen(
    s_rlwe: Sequence[int], s_lwe: Sequence[int], rng: random.Random, sigma: float = 1.5
) -> List[List[LWECiphertext]]:
    """Encrypt every s_rlwe[i] * B_g^j under s_lwe modulo Q_RLWE."""
    ksk: List[List[LWECiphertext]] = []
    for s_i in s_rlwe:
        row: List[LWECiphertext] = []
        for j in range(L_GADGET):
            a = [rng.randrange(Q_RLWE) for _ in s_lwe]
            e = int(round(rng.gauss(0.0, sigma)))
            b = sum(x * y for x, y in zip(a, s_lwe)) + s_i * (1 << (j * BG_BITS)) + e
            row.append(LWECiphertext(a=a, b=b % Q_RLWE))
        ksk.append(row)
    return ksk


def key_and_modulus_switch(ct: LWECiphertext, ksk: Sequence[Sequence[LWECiphertext]]) -> LWECiphertext:
    """Turn an LWE ciphertext under s_rlwe mod Q_RLWE into one under s_lwe mod Q_LWE."""
    digits = gadget_decompose(ct.a)
    a = [0] * len(ksk[0][0].a)
    b = ct.b
    for i, row in enumerate(ksk):
        for j, key in enumerate(row):
            d = digits[j][i]
            if d:
                a = [x - d * y for x, y in zip(a, key.a)]
                b -= d * key.b
    step = Q_RLWE // Q_LWE
    return LWECiphertext(
        a=[((x + step // 2) // step) % Q_LWE for x in a],
        b=((b + step // 2) // step) % Q_LWE,
    )


def blind_rotate_and_extract(ct: LWECiphertext, bk: Sequence[RGSWCiphertext]) -> LWECiphertext:
    """Perform TFHE blind rotation over test polynomial T(X) and extract an LWE ciphertext.

    Test polynomial T(X) has coefficient +Q_RLWE/8 at all degrees 0..N-1 so that:
      - If phase in [0, N): coeff 0 of X^{-phase} * T(X) is +Q_RLWE/8 (bit 1)
      - If phase in [-N, 0): negacyclic wrap gives -Q_RLWE/8 (bit 0)
    The result is encrypted under s_rlwe modulo Q_RLWE.
    """
    # Trivial RLWE encryption of test polynomial T(X) rotated by -b
    amp = Q_RLWE // 8
    t_poly = [amp] * N_RING
    acc = RLWECiphertext(a=[0] * N_RING, b=poly_mul_monomial(t_poly, -ct.b, Q_RLWE))

    for ai, bk_i in zip(ct.a, bk):
        rot = RLWECiphertext(
            a=poly_mul_monomial(acc.a, ai, Q_RLWE),
            b=poly_mul_monomial(acc.b, ai, Q_RLWE),
        )
        acc = cmux(bk_i, acc, rot)

    # SampleExtract at constant term (coeff 0) -> LWE under s_rlwe over Z_{Q_RLWE}
    a_ext = [acc.a[0]] + [(-acc.a[N_RING - k]) % Q_RLWE for k in range(1, N_RING)]
    b_ext = acc.b[0]
    return LWECiphertext(a=a_ext, b=b_ext)


def bootstrap(
    ct: LWECiphertext, bk: Sequence[RGSWCiphertext], ksk: Sequence[Sequence[LWECiphertext]]
) -> LWECiphertext:
    """Refresh an LWE ciphertext using public evaluation keys only."""
    return key_and_modulus_switch(blind_rotate_and_extract(ct, bk), ksk)


def homomorphic_nand_raw(ct1: LWECiphertext, ct2: LWECiphertext) -> LWECiphertext:
    """Raw TFHE NAND gate: (0, +Q_LWE/8) - ct1 - ct2 (before bootstrapping)."""
    # With 0 -> -8, 1 -> +8:
    # (0,0) -> +8 - (-16) = +24 (>0 -> 1)
    # (0,1) -> +8 - 0     = +8  (>0 -> 1)
    # (1,0) -> +8 - 0     = +8  (>0 -> 1)
    # (1,1) -> +8 - (+16) = -8  (<0 -> 0)
    a = [(-x - y) % Q_LWE for x, y in zip(ct1.a, ct2.a)]
    b = ((Q_LWE // 8) - ct1.b - ct2.b) % Q_LWE
    return LWECiphertext(a=a, b=b)


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    s_lwe = [rng.choice((0, 1)) for _ in range(N_LWE)]
    s_rlwe = [rng.choice((0, 1)) for _ in range(N_RING)]

    t0 = time.perf_counter()
    bk = [rgsw_encrypt_bit(s_rlwe, si, rng) for si in s_lwe]
    ksk = key_switch_keygen(s_rlwe, s_lwe, rng)
    bk_ms = (time.perf_counter() - t0) * 1000.0

    # Verify single bootstrapping accuracy on 16 random noisy LWE ciphertexts
    correct_single = 0
    boot_times: List[float] = []
    boot_errs: List[int] = []
    for _ in range(16):
        bit = rng.choice((0, 1))
        ct = lwe_encrypt(s_lwe, bit, rng, sigma=2.5)
        tb = time.perf_counter()
        fresh = bootstrap(ct, bk, ksk)
        boot_times.append((time.perf_counter() - tb) * 1000.0)
        boot_errs.append(abs(lwe_phase_error(s_lwe, fresh, bit)))
        if lwe_decrypt(s_lwe, fresh) == bit:
            correct_single += 1

    # Chain of homomorphic NOT (= NAND(x, x)) gates: depths 1..8, WITH vs WITHOUT bootstrapping
    boot_trials = 8
    raw_trials = 400
    depth_rows: List[Dict[str, object]] = []
    for depth in (1, 2, 3, 4, 6, 8):
        ok = {"boot": 0, "raw": 0}
        err = {"boot": 0, "raw": 0}
        for mode, trials in (("boot", boot_trials), ("raw", raw_trials)):
            for t in range(trials):
                x_bit = t % 2
                expected = x_bit if depth % 2 == 0 else (1 - x_bit)
                ct = lwe_encrypt(s_lwe, x_bit, rng, sigma=1.1)
                for _ in range(depth):
                    ct = homomorphic_nand_raw(ct, ct)
                    if mode == "boot":
                        ct = bootstrap(ct, bk, ksk)
                ok[mode] += lwe_decrypt(s_lwe, ct) == expected
                err[mode] += abs(lwe_phase_error(s_lwe, ct, expected))

        depth_rows.append(
            {
                "depth": depth,
                "boot_acc_pct": round(100.0 * ok["boot"] / boot_trials, 1),
                "noboot_acc_pct": round(100.0 * ok["raw"] / raw_trials, 1),
                "boot_avg_error": round(err["boot"] / boot_trials, 2),
                "noboot_avg_error": round(err["raw"] / raw_trials, 2),
            }
        )

    return {
        "n_lwe": N_LWE,
        "n_rlwe": N_RING,
        "bk_gen_ms": round(bk_ms, 3),
        "single_bootstrap_acc": f"{correct_single}/16",
        "avg_bootstrap_ms": round(sum(boot_times) / len(boot_times), 3),
        "avg_bootstrap_error": round(sum(boot_errs) / len(boot_errs), 3),
        "depth_rows": depth_rows,
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    line_chart(
        title="TFHE Bootstrapping: Gate Depth vs. Decryption Accuracy (%)",
        subtitle="Sequential homomorphic NAND(x, x) chain: Blind Rotation maintains 100% accuracy",
        x_labels=[f"d={r['depth']}" for r in res["depth_rows"]],
        series=[
            ("With TFHE Bootstrap (%)", [r["boot_acc_pct"] for r in res["depth_rows"]]),
            ("Without Bootstrap (%)", [r["noboot_acc_pct"] for r in res["depth_rows"]]),
        ],
        y_label="Decryption Accuracy (%)",
        out_path=out_dir / "tfhe_bootstrap_accuracy.svg",
    )

    grouped_bar_chart(
        title="LWE Phase Error: Bootstrapped vs. Unbootstrapped",
        subtitle="Average distance from the encoding of the correct bit in Z_64 units (8 or more can decrypt wrongly)",
        categories=[f"d={r['depth']}" for r in res["depth_rows"]],
        series=[
            ("With Bootstrap", [r["boot_avg_error"] for r in res["depth_rows"]]),
            ("Without Bootstrap", [r["noboot_avg_error"] for r in res["depth_rows"]]),
        ],
        y_label="Avg |Phase Error| (Z_64 units)",
        out_path=out_dir / "tfhe_noise_reset.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
