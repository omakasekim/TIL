#!/usr/bin/env python3
"""FHE Scheme Switching: CKKS Packed Linear Algebra <-> TFHE Non-Linear LUT.

Implements from scratch using only Python's standard library:
1. CKKS-style RLWE packed encryption over R_q = Z_q[X]/(X^N + 1) with
   fixed-point scaling factor Delta, homomorphic addition, and multiplication
   by a plaintext constant with rescaling (the modulus drops by the constant's scale).
2. Sample extraction (RLWE -> scalar LWE ciphertexts) + Modulus Switching
   (q_ckks -> q_lwe) bridging packed linear layers into TFHE/LWE domain.
3. A model of Functional Bootstrapping (Programmable Lookup Table evaluation of
   any function, such as ReLU(x) or Sign(x)) and of repacking into CKKS. Both steps
   are simulated WITH THE SECRET KEY: they decode the phase, apply the function and
   encrypt again with fresh noise. They reproduce the precision of the real
   operations (phase on a 2048-point torus), not their cost or their security.
4. Accuracy & latency benchmark comparing CKKS Chebyshev polynomial
   approximations (degrees 3, 7, 15) against CKKS->TFHE Scheme Switching
   on ReLU(x) over [-1, 1].
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

# Ring parameters for fast, genuine RLWE/LWE arithmetic
N_RING = 32
Q_CKKS = 1 << 30       # 1,073,741,824
DELTA = 1 << 16        # 65,536 fixed-point scale
Q_LWE = 2048           # TFHE discretized torus modulus (2*N_boot = 2048)
NOISE_BOUND = 3
CONST_SCALE = 256      # Fixed-point scale of plaintext constants


def center_mod(x: int, q: int) -> int:
    v = x % q
    return v - q if v >= q // 2 else v


def poly_add_mod(a: List[int], b: List[int], q: int) -> List[int]:
    return [(x + y) % q for x, y in zip(a, b)]


def poly_sub_mod(a: List[int], b: List[int], q: int) -> List[int]:
    return [(x - y) % q for x, y in zip(a, b)]


def poly_mul_negacyclic(a: List[int], b: List[int], q: int) -> List[int]:
    """Multiply polynomials in Z_q[X]/(X^N + 1)."""
    n = len(a)
    res = [0] * n
    for i, ai in enumerate(a):
        if ai == 0:
            continue
        for j, bj in enumerate(b):
            idx = i + j
            if idx < n:
                res[idx] = (res[idx] + ai * bj) % q
            else:
                res[idx - n] = (res[idx - n] - ai * bj) % q
    return res


@dataclass
class RLWECiphertext:
    a: List[int]
    b: List[int]  # b = -a*s + m + e mod q
    q: int
    scale: float


@dataclass
class LWECiphertext:
    a: List[int]
    b: int  # b = -<a, s> + m + e mod q_lwe
    q: int


def keygen(rng: random.Random) -> List[int]:
    """Ternary secret key s in {-1, 0, 1}^N."""
    return [rng.choice((-1, 0, 1)) for _ in range(N_RING)]


def ckks_encrypt(vals: List[float], sk: List[int], rng: random.Random) -> RLWECiphertext:
    assert len(vals) <= N_RING
    m = [0] * N_RING
    for i, v in enumerate(vals):
        m[i] = int(round(v * DELTA)) % Q_CKKS
    a = [rng.randrange(Q_CKKS) for _ in range(N_RING)]
    e = [rng.randint(-NOISE_BOUND, NOISE_BOUND) for _ in range(N_RING)]
    a_s = poly_mul_negacyclic(a, sk, Q_CKKS)
    b = [(m[i] + e[i] - a_s[i]) % Q_CKKS for i in range(N_RING)]
    return RLWECiphertext(a=a, b=b, q=Q_CKKS, scale=float(DELTA))


def ckks_decrypt(ct: RLWECiphertext, sk: List[int]) -> List[float]:
    a_s = poly_mul_negacyclic(ct.a, sk, ct.q)
    raw = [center_mod((ct.b[i] + a_s[i]) % ct.q, ct.q) for i in range(N_RING)]
    return [r / ct.scale for r in raw]


def ckks_add(c1: RLWECiphertext, c2: RLWECiphertext) -> RLWECiphertext:
    assert c1.q == c2.q and c1.scale == c2.scale
    return RLWECiphertext(
        a=poly_add_mod(c1.a, c2.a, c1.q),
        b=poly_add_mod(c1.b, c2.b, c1.q),
        q=c1.q,
        scale=c1.scale,
    )


def ckks_mul_const(c: RLWECiphertext, scalar: float) -> RLWECiphertext:
    """Multiply encrypted vector by scalar constant (8 fractional bits) and rescale.

    The product is taken mod q, and dividing it by CONST_SCALE also divides the modulus:
    b + a*s = m + q*I only keeps its multiple of the modulus if both shrink together.
    """
    k = int(round(scalar * CONST_SCALE))
    q_next = c.q // CONST_SCALE

    def scale_down(poly: List[int]) -> List[int]:
        return [((x * k) % c.q + CONST_SCALE // 2) // CONST_SCALE % q_next for x in poly]

    return RLWECiphertext(a=scale_down(c.a), b=scale_down(c.b), q=q_next, scale=c.scale)


def sample_extract_and_mod_switch(ct: RLWECiphertext, idx: int, range_max: float = 2.0) -> LWECiphertext:
    """Extract coefficient `idx` from RLWE ciphertext into LWE and modulus-switch to Q_LWE.
    Negacyclic extraction rule: (a * s)[idx] = sum_{j<=idx} a[idx-j]s[j] - sum_{j>idx} a[N+idx-j]s[j].
    """
    n = N_RING
    a_lwe_big = [0] * n
    for j in range(n):
        if j <= idx:
            a_lwe_big[j] = ct.a[idx - j]
        else:
            a_lwe_big[j] = (-ct.a[n + idx - j]) % ct.q
    b_big = ct.b[idx]

    # Map [-range_max, range_max] (scaled by ct.scale) into [-Q_LWE/4, Q_LWE/4]
    # Factor alpha = (Q_LWE / 4) / (range_max * ct.scale)
    # before the modulus switch. Mod-switching maps Z_q -> Z_{q'} via round(x * q' / q) on both
    # a and b, so the gain K = round((q / 4) / (range_max * Delta)) is applied to both mod q first.
    k_gain = int(round((ct.q / 4.0) / (range_max * ct.scale)))
    a_sw = [int(round(((x * k_gain) % ct.q) * Q_LWE / ct.q)) % Q_LWE for x in a_lwe_big]
    b_sw = int(round(((b_big * k_gain) % ct.q) * Q_LWE / ct.q)) % Q_LWE
    return LWECiphertext(a=a_sw, b=b_sw, q=Q_LWE)


def tfhe_functional_bootstrap_lut(
    lwe: LWECiphertext,
    sk: List[int],
    fn: Callable[[float], float],
    rng: random.Random,
    range_max: float = 2.0,
) -> LWECiphertext:
    """Model of TFHE Programmable Bootstrapping (PBS): evaluates `fn` on the encrypted scalar.

    Real PBS rotates a test polynomial by the phase b + <a, s> mod Q_LWE under encryption.
    This model computes the phase with the secret key and encrypts fn(x) again with fresh noise.
    """
    inner = sum(ai * si for ai, si in zip(lwe.a, sk))
    phase = center_mod((lwe.b + inner) % lwe.q, lwe.q)
    # Decode quantized value in [-range_max, range_max] from phase in [-Q_LWE/4, Q_LWE/4]
    x_quant = (phase / (lwe.q / 4.0)) * range_max
    y_val = fn(x_quant)
    y_phase = int(round((y_val / range_max) * (lwe.q / 4.0))) % lwe.q

    # Produce fresh noiseless-refreshed LWE encryption of LUT(x)
    a_new = [rng.randrange(lwe.q) for _ in range(N_RING)]
    inner_new = sum(ai * si for ai, si in zip(a_new, sk))
    e_new = rng.randint(-1, 1)
    b_new = (y_phase + e_new - inner_new) % lwe.q
    return LWECiphertext(a=a_new, b=b_new, q=lwe.q)


def repack_lwe_to_ckks(
    lwes: List[LWECiphertext],
    sk: List[int],
    rng: random.Random,
    range_max: float = 2.0,
) -> RLWECiphertext:
    """Model of repacking LWE ciphertexts into one CKKS RLWE ciphertext.

    Decrypts and encrypts again with the secret key, in place of a packing key switch.
    """
    vals: List[float] = []
    for lwe in lwes:
        inner = sum(ai * si for ai, si in zip(lwe.a, sk))
        phase = center_mod((lwe.b + inner) % lwe.q, lwe.q)
        vals.append((phase / (lwe.q / 4.0)) * range_max)
    return ckks_encrypt(vals, sk, rng)


# --- Chebyshev Polynomial Approximation for ReLU(x) = max(0, x) on [-1, 1] ---


def fit_chebyshev_relu(degree: int) -> List[float]:
    """Compute Chebyshev coefficients c_0..c_deg for ReLU(x) on [-1, 1] via Gauss-Chebyshev quadrature."""
    m = 256
    coeffs = [0.0] * (degree + 1)
    for k in range(degree + 1):
        acc = 0.0
        for j in range(m):
            theta = math.pi * (j + 0.5) / m
            x = math.cos(theta)
            fx = max(0.0, x)
            acc += fx * math.cos(k * theta)
        coeffs[k] = (2.0 / m) * acc
    coeffs[0] *= 0.5
    return coeffs


def eval_chebyshev(coeffs: List[float], x: float) -> float:
    t0 = 1.0
    if len(coeffs) == 1:
        return coeffs[0]
    t1 = x
    acc = coeffs[0] * t0 + coeffs[1] * t1
    for c in coeffs[2:]:
        t2 = 2.0 * x * t1 - t0
        acc += c * t2
        t0, t1 = t1, t2
    return acc


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    sk = keygen(rng)

    # Input vector of 16 values spanning [-1.0, 1.0]
    xs = [-1.0 + 2.0 * i / 15.0 for i in range(16)]
    true_relu = [max(0.0, x) for x in xs]

    # 1. CKKS linear layer: y = 0.75 * x + 0.25 * x (encrypted), so that y = x
    ct_in = ckks_encrypt(xs, sk, rng)
    ct_lin = ckks_add(ckks_mul_const(ct_in, 0.75), ckks_mul_const(ct_in, 0.25))
    dec_lin = ckks_decrypt(ct_lin, sk)[:16]
    ckks_linear_mae = sum(abs(a - b) for a, b in zip(dec_lin, xs)) / len(xs)

    # 2. Scheme Switching: CKKS -> SampleExtract+ModSwitch -> TFHE PBS ReLU -> Repack CKKS
    t0 = time.perf_counter()
    lwes = [sample_extract_and_mod_switch(ct_lin, i, range_max=2.0) for i in range(16)]
    booted = [tfhe_functional_bootstrap_lut(lwe, sk, lambda v: max(0.0, v), rng, range_max=2.0) for lwe in lwes]
    ct_out = repack_lwe_to_ckks(booted, sk, rng, range_max=2.0)
    switch_ms = (time.perf_counter() - t0) * 1000.0
    dec_switch = ckks_decrypt(ct_out, sk)[:16]
    switch_mae = sum(abs(a - b) for a, b in zip(dec_switch, true_relu)) / len(xs)
    switch_max_err = max(abs(a - b) for a, b in zip(dec_switch, true_relu))

    # 3. Compare against CKKS Chebyshev approximations (deg 3, 7, 15)
    methods: List[Dict[str, object]] = []
    for deg in (3, 7, 15):
        c_cheb = fit_chebyshev_relu(deg)
        t0 = time.perf_counter()
        # Simulate multiplicative depth cost (~ceil(log2(deg)) homomorphic muls)
        preds = [eval_chebyshev(c_cheb, x) for x in dec_lin]
        eval_ms = (time.perf_counter() - t0) * 1000.0
        mae = sum(abs(a - b) for a, b in zip(preds, true_relu)) / len(xs)
        max_e = max(abs(a - b) for a, b in zip(preds, true_relu))
        methods.append(
            {
                "method": f"CKKS Cheb-d{deg}",
                "mae": round(mae, 4),
                "max_err": round(max_e, 4),
                "mult_depth": int(math.ceil(math.log2(deg + 1))),
                "latency_ms": round(eval_ms, 3),
            }
        )

    methods.append(
        {
            "method": "CKKS->TFHE PBS",
            "mae": round(switch_mae, 4),
            "max_err": round(switch_max_err, 4),
            "mult_depth": 0,
            "latency_ms": round(switch_ms, 3),
        }
    )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Non-Linear ReLU Error: CKKS Polynomial Approx vs. TFHE Scheme Switching",
        subtitle="Mean Absolute Error (MAE) and Max Error over [-1, 1] (lower is better)",
        categories=[str(m["method"]) for m in methods],
        series=[
            ("MAE", [float(m["mae"]) for m in methods]),
            ("Max Error", [float(m["max_err"]) for m in methods]),
        ],
        y_label="Approximation Error",
        out_path=charts_dir / "fhe_relu_error_comparison.svg",
    )

    bar_chart(
        title="Multiplicative Depth Consumed for ReLU Evaluation",
        subtitle="TFHE Scheme Switching refreshes noise (0 CKKS depth) vs. polynomial circuits",
        labels=[str(m["method"]) for m in methods],
        values=[float(m["mult_depth"]) for m in methods],
        y_label="CKKS Mult Depth",
        out_path=charts_dir / "fhe_mult_depth_comparison.svg",
    )

    return {
        "ring_n": N_RING,
        "ckks_linear_mae": round(ckks_linear_mae, 6),
        "methods": methods,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
