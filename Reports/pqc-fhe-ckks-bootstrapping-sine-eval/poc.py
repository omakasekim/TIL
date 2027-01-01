#!/usr/bin/env python3
"""CKKS FHE Bootstrapping: CoeffsToSlots, ModRaise & Chebyshev Sine Eval Simulator.

Implements:
1. CKKS Canonical Embedding (DFT-like CoeffsToSlots / SlotsToCoeffs) over
   cyclotomic slots using complex roots of unity.
2. ModRaise simulation: lifting a ciphertext with small message m from modulus q
   to Q >> q introduces an unknown integer wrap-around q * I (i.e., t = m + q*I).
3. Homomorphic modular reduction via Chebyshev polynomial approximation of
   f(x) = (1 / (2*pi)) * sin(2*pi*x / 2^r) combined with Paterson-Stockmeyer
   baby-step/giant-step evaluation and r double-angle iterations
   (cos(2a) = 2*cos^2(a) - 1, sin(2a) = 2*sin(a)*cos(a)) to reduce degree and
   multiplicative depth.
4. Measures precision (effective bits = -log2(max_err)) and multiplicative depth
   across Chebyshev degrees and double-angle step counts r.
"""

from __future__ import annotations

import cmath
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

from scripts.svg_charts import bar_chart, grouped_bar_chart


def slots_to_coeffs(slots: Sequence[complex]) -> List[float]:
    """Inverse canonical embedding (simplified unitary DFT for N/2 complex slots -> N real coeffs)."""
    half_n = len(slots)
    n = 2 * half_n
    coeffs = [0.0] * n
    for j in range(n):
        acc = 0j
        for k, s in enumerate(slots):
            # Primitive 2N-th root of unity: zeta^( (2k+1)*j )
            angle = -math.pi * (2 * k + 1) * j / n
            w = cmath.exp(1j * angle)
            acc += s * w + s.conjugate() * w.conjugate()
        coeffs[j] = acc.real / n
    return coeffs


def coeffs_to_slots(coeffs: Sequence[float]) -> List[complex]:
    """Forward canonical embedding: evaluate polynomial at odd powers of primitive 2N-th root."""
    n = len(coeffs)
    half_n = n // 2
    slots: List[complex] = []
    for k in range(half_n):
        acc = 0j
        for j, c in enumerate(coeffs):
            angle = math.pi * (2 * k + 1) * j / n
            acc += c * cmath.exp(1j * angle)
        slots.append(acc)
    return slots


def chebyshev_coeffs(func, degree: int, bound_k: float) -> List[float]:
    """Compute Chebyshev expansion coefficients c_0..c_degree of func on [-bound_k, bound_k]."""
    m = max(64, degree * 4)
    coeffs = [0.0] * (degree + 1)
    for j in range(degree + 1):
        total = 0.0
        for k in range(m):
            theta = math.pi * (k + 0.5) / m
            u = math.cos(theta)
            total += func(u * bound_k) * math.cos(j * theta)
        scale = 1.0 / m if j == 0 else 2.0 / m
        coeffs[j] = scale * total
    return coeffs


def _chebyshev_divmod(coeffs: Sequence[float], m: int) -> Tuple[List[float], List[float]]:
    """Split sum c_j T_j (degree < 2m) into q * T_m + r, using T_j = 2 T_m T_{j-m} - T_{2m-j}."""
    rem = list(coeffs[:m])
    quot = [0.0] * (len(coeffs) - m)
    quot[0] = coeffs[m]
    for j in range(m + 1, len(coeffs)):
        quot[j - m] = 2.0 * coeffs[j]
        rem[2 * m - j] -= coeffs[j]
    return quot, rem


def eval_chebyshev_paterson_stockmeyer(
    x: float, coeffs: Sequence[float], bound_k: float
) -> Tuple[float, int, int]:
    """Evaluate sum c_j T_j(x / bound_k) using baby-step giant-step.

    Returns (value, mult_depth, ciphertext_mults). Every product of two values that depend
    on x, and every product with a coefficient, costs one level; the scaling x / bound_k is
    taken as part of the ciphertext scale. Only products of two such values are counted.
    """
    deg = len(coeffs) - 1
    if deg == 0:
        return coeffs[0], 0, 0
    mults = 0

    def mul(a: Tuple[float, int], b: Tuple[float, int]) -> Tuple[float, int]:
        nonlocal mults
        mults += 1
        return a[0] * b[0], max(a[1], b[1]) + 1

    # Baby steps T_1..T_{k-1} and giant steps T_k, T_2k, T_4k, ... below the degree,
    # from T_{a+b} = 2 T_a T_b - T_{|a-b|}
    k = 1 << math.ceil(math.log2(deg + 1) / 2.0)
    steps: Dict[int, Tuple[float, int]] = {1: (x / bound_k, 0)}
    for j in list(range(2, min(k, deg + 1))) + [k << i for i in range(deg.bit_length()) if 1 < k << i <= deg]:
        hi, lo = (j + 1) // 2, j // 2
        prod, level = mul(steps[hi], steps[lo])
        steps[j] = (2.0 * prod - (steps[hi - lo][0] if hi != lo else 1.0), level)

    def combine(c: Sequence[float]) -> Tuple[float, int]:
        if len(c) <= k:
            level = max((steps[j][1] + 1 for j in range(1, len(c))), default=0)
            return c[0] + sum(c[j] * steps[j][0] for j in range(1, len(c))), level
        m = k
        while 2 * m < len(c):
            m *= 2
        quot, rem = _chebyshev_divmod(c, m)
        high = combine(quot)
        low = combine(rem)
        prod = (quot[0] * steps[m][0], steps[m][1] + 1) if len(quot) == 1 else mul(high, steps[m])
        return prod[0] + low[0], max(prod[1], low[1])

    val, depth = combine(coeffs)
    return val, depth, mults


def homomorphic_mod_reduce(
    t_vals: Sequence[float],
    degree: int,
    double_angle_r: int,
    bound_k: float = 4.0,
) -> Tuple[List[float], int, int]:
    """Approximate m = t mod 1 (where t = m + I, |m| << 1, |I| <= bound_k)
    using scaled cosine/sine approximation + r double-angle squarings.

    Identity: sin(2*pi*t) / (2*pi) = m + O(m^3) for small |m|.
    With r double-angle steps:
      approximate cos(2*pi*t / 2^r) and sin(2*pi*t / 2^r) on [-bound_k, bound_k],
      then iterate r times: sin(2a) = 2*sin(a)*cos(a), cos(2a) = 2*cos(a)^2 - 1.
    Returns (reduced values, total depth, ciphertext mults of one polynomial evaluation).
    """
    scale = float(1 << double_angle_r)
    sin_c = chebyshev_coeffs(lambda v: math.sin(2.0 * math.pi * v / scale), degree, bound_k)
    cos_c = chebyshev_coeffs(lambda v: math.cos(2.0 * math.pi * v / scale), degree, bound_k)

    out: List[float] = []
    poly_depth = 0
    poly_mults = 0
    for t in t_vals:
        s_val, poly_depth, poly_mults = eval_chebyshev_paterson_stockmeyer(t, sin_c, bound_k)
        c_val, _, _ = eval_chebyshev_paterson_stockmeyer(t, cos_c, bound_k)
        for _ in range(double_angle_r):
            s_next = 2.0 * s_val * c_val
            c_next = 2.0 * c_val * c_val - 1.0
            s_val, c_val = s_next, c_next
        out.append(s_val / (2.0 * math.pi))

    total_depth = poly_depth + double_angle_r
    return out, total_depth, poly_mults


def ckks_bootstrap_pipeline(
    slots: Sequence[complex],
    wrap_ints: Sequence[int],
    degree: int,
    double_angle_r: int,
    bound_k: float = 4.0,
) -> Tuple[List[complex], float, int, int]:
    """Full CKKS bootstrapping simulation on plain numbers (nothing is encrypted):
    Slots -> Coeffs -> ModRaise (+I) -> EvalMod (Chebyshev+DoubleAngle) -> Slots.
    """
    # 1. SlotsToCoeffs (move message into polynomial coefficients)
    coeffs = slots_to_coeffs(slots)
    # 2. ModRaise introduces integer wrap-around I_j in [-bound_k, bound_k]
    raised = [c + float(w) for c, w in zip(coeffs, wrap_ints)]
    # 3. Homomorphic modular reduction (removes I_j)
    reduced, mult_depth, poly_mults = homomorphic_mod_reduce(raised, degree=degree, double_angle_r=double_angle_r, bound_k=bound_k)
    # 4. CoeffsToSlots (restore packed slots)
    recovered_slots = coeffs_to_slots(reduced)
    max_err = max(abs(a - b) for a, b in zip(slots, recovered_slots))
    return recovered_slots, max_err, mult_depth, poly_mults


def run_benchmarks() -> Dict[str, object]:
    """Benchmark precision bits and multiplicative depth across Chebyshev degree and double-angle r."""
    rng = random.Random(2026)
    half_n = 8
    # Small CKKS message slots (scaled down by q so |coeff| <= 0.002)
    slots = [complex(rng.uniform(-0.001, 0.001), rng.uniform(-0.001, 0.001)) for _ in range(half_n)]
    wrap_ints = [rng.randint(-3, 3) for _ in range(2 * half_n)]

    configs = [
        (11, 0, "deg=11, r=0"),
        (15, 1, "deg=15, r=1"),
        (15, 2, "deg=15, r=2"),
        (21, 2, "deg=21, r=2"),
        (21, 3, "deg=21, r=3"),
    ]
    rows = []
    for deg, r, label in configs:
        t0 = time.perf_counter()
        _, max_err, depth, mults = ckks_bootstrap_pipeline(slots, wrap_ints, degree=deg, double_angle_r=r, bound_k=4.0)
        ms = (time.perf_counter() - t0) * 1000.0
        prec_bits = -math.log2(max(max_err, 1e-16))
        rows.append(
            {
                "label": label,
                "degree": deg,
                "r": r,
                "max_err": round(max_err, 9),
                "precision_bits": round(prec_bits, 2),
                "mult_depth": depth,
                "poly_ct_mults": mults,
                "time_ms": round(ms, 3),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    bar_chart(
        title="CKKS Bootstrapping Precision vs Chebyshev Degree & Double-Angle r",
        subtitle="Effective precision bits (-log2 max slot error) after ModRaise + EvalMod",
        labels=[r["label"] for r in rows],
        values=[r["precision_bits"] for r in rows],
        y_label="Precision (Bits)",
        out_path=charts_dir / "ckks_bootstrap_precision.svg",
    )
    grouped_bar_chart(
        title="CKKS EvalMod Precision vs Multiplicative Depth",
        subtitle="Double-angle steps help at +1 depth each, until the error of the sine itself (about 31 bits here) is reached",
        categories=[r["label"] for r in rows],
        series=[
            ("Precision (Bits)", [r["precision_bits"] for r in rows]),
            ("Mult Depth", [r["mult_depth"] for r in rows]),
        ],
        y_label="Bits / Levels",
        out_path=charts_dir / "ckks_depth_vs_precision.svg",
    )

    return {"slots": half_n, "rows": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
