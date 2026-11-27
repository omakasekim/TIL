#!/usr/bin/env python3
"""Circle STARKs over Mersenne-31 (p = 2^31 - 1): Circle Group & Circle FFT.

Implements from scratch using only Python's standard library:
1. Mersenne-31 prime field F_p with p = 2^31 - 1 (no 2-adic roots of unity in F_p^*).
2. The Circle Group C(F_p) = {(x, y) : x^2 + y^2 = 1} of smooth order p + 1 = 2^31,
   with group multiplication, squaring map pi(x, y) = (2x^2 - 1, 2xy), and twin-coset
   domains of size N = 2^k.
3. Genuine O(N log N) Circle FFT (interpolation & evaluation over the Riemann-Roch
   basis {1, y, x, xy, ...} folded via pi(x) = 2x^2 - 1) verified bit-for-bit against
   O(N^2) naive basis evaluation.
4. Throughput benchmark comparing Mersenne-31 arithmetic vs. 256-bit BN254 field
   arithmetic and Circle FFT vs. Naive O(N^2) evaluation across N = 16..512.
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

M31 = (1 << 31) - 1  # 2147483647 (prime, p = 3 mod 4, p + 1 = 2^31)
BN254_P = 21888242871839275222246405745257275088548364400416034343698204186575808495617


def m31_add(a: int, b: int) -> int:
    s = a + b
    return s - M31 if s >= M31 else s


def m31_sub(a: int, b: int) -> int:
    d = a - b
    return d + M31 if d < 0 else d


def m31_mul(a: int, b: int) -> int:
    return (a * b) % M31


def m31_inv(a: int) -> int:
    assert a % M31 != 0
    return pow(a, M31 - 2, M31)


@dataclass(frozen=True)
class CirclePoint:
    x: int
    y: int

    def __mul__(self, other: CirclePoint) -> CirclePoint:
        return CirclePoint(
            (self.x * other.x - self.y * other.y) % M31,
            (self.x * other.y + self.y * other.x) % M31,
        )

    def double(self) -> CirclePoint:
        return CirclePoint(
            (2 * self.x * self.x - 1) % M31,
            (2 * self.x * self.y) % M31,
        )

    def conj(self) -> CirclePoint:
        return CirclePoint(self.x, (-self.y) % M31)

    def pow(self, k: int) -> CirclePoint:
        res = CirclePoint(1, 0)
        base = self
        e = k
        while e > 0:
            if e & 1:
                res = res * base
            base = base.double()
            e >>= 1
        return res

    def is_on_circle(self) -> bool:
        return (self.x * self.x + self.y * self.y) % M31 == 1


# Generator of C(F_{M31}) of full order 2^31: (2, 1268011823)
# Verify: 2^2 + 1268011823^2 = 1 mod (2^31 - 1), and G^(2^30) = (-1, 0).
CIRCLE_GEN = CirclePoint(2, 1268011823)


def subgroup_generator(log_n: int) -> CirclePoint:
    """Return generator of order 2^log_n in C(F_{M31})."""
    assert 1 <= log_n <= 31
    return CIRCLE_GEN.pow(1 << (31 - log_n))


def standard_coset(log_n: int) -> List[CirclePoint]:
    """Generate standard twin-coset domain of size N = 2^log_n:
    shift * <G_n> where shift = G_{n+1} (half-step), ordered in bit-reversed / natural pair layout
    so that points (i, N-1-i) are conjugates (x, y) and (x, -y).
    """
    n = 1 << log_n
    g_n = subgroup_generator(log_n)
    shift = subgroup_generator(log_n + 1)
    # Natural coset: shift * g_n^k for k in 0..n-1
    pts: List[CirclePoint] = []
    cur = shift
    for _ in range(n):
        pts.append(cur)
        cur = cur * g_n
    return pts


def _eval_basis_point(pt: CirclePoint, log_n: int) -> List[int]:
    """Compute the N = 2^log_n Circle FFT basis functions at a point (x, y):
    b_0 = 1, b_1 = y, and doubling powers of x_j where x_0 = x, x_{j+1} = 2*x_j^2 - 1.
    For index k with bits (k_0, k_1, ..., k_{log_n-1}):
      basis_k(x, y) = y^{k_0} * prod_{j=1}^{log_n-1} (x_{j-1})^{k_j}.
    """
    n = 1 << log_n
    xs = [pt.x]
    for _ in range(log_n - 2):
        prev = xs[-1]
        xs.append((2 * prev * prev - 1) % M31)
    vals = [1] * n
    for k in range(n):
        v = pt.y if (k & 1) else 1
        for j in range(1, log_n):
            if (k >> j) & 1:
                v = (v * xs[j - 1]) % M31
        vals[k] = v
    return vals


def naive_circle_eval(coeffs: List[int], domain: List[CirclePoint]) -> List[int]:
    """O(N^2) direct evaluation of Circle-basis polynomial on `domain`."""
    n = len(coeffs)
    log_n = n.bit_length() - 1
    out = [0] * n
    for i, pt in enumerate(domain):
        b = _eval_basis_point(pt, log_n)
        acc = 0
        for c, bv in zip(coeffs, b):
            acc = (acc + c * bv) % M31
        out[i] = acc
    return out


def circle_fft_eval(coeffs: List[int], domain: List[CirclePoint]) -> List[int]:
    """O(N log N) Circle FFT evaluation matching `naive_circle_eval` exactly."""
    n = len(coeffs)
    if n == 1:
        return [coeffs[0] % M31]
    assert n == len(domain) and (n & (n - 1)) == 0
    half = n // 2

    # First fold splits by y (bit 0 of coefficient index):
    # f(x, y) = f_even(x) + y * f_odd(x)
    # In standard_coset, domain[i] and domain[n - 1 - i] are conjugates (x_i, y_i) and (x_i, -y_i)!
    even_c = [coeffs[2 * i] % M31 for i in range(half)]
    odd_c = [coeffs[2 * i + 1] % M31 for i in range(half)]

    x_dom = [domain[i].x for i in range(half)]
    f_even = _x_fft_eval(even_c, x_dom)
    f_odd = _x_fft_eval(odd_c, x_dom)

    out = [0] * n
    for i in range(half):
        y_i = domain[i].y
        term = (y_i * f_odd[i]) % M31
        out[i] = (f_even[i] + term) % M31
        out[n - 1 - i] = (f_even[i] - term) % M31
    return out


def _x_fft_eval(coeffs: List[int], x_dom: List[int]) -> List[int]:
    """Recursive O(M log M) evaluation over the x-projection chain x -> 2x^2 - 1."""
    m = len(coeffs)
    if m == 1:
        return [coeffs[0] % M31]
    half = m // 2
    # In the projected domain, x_dom[i] and x_dom[m - 1 - i] satisfy x_{m-1-i} = -x_i!
    even_c = [coeffs[2 * i] % M31 for i in range(half)]
    odd_c = [coeffs[2 * i + 1] % M31 for i in range(half)]
    next_x = [(2 * x_dom[i] * x_dom[i] - 1) % M31 for i in range(half)]

    fe = _x_fft_eval(even_c, next_x)
    fo = _x_fft_eval(odd_c, next_x)
    out = [0] * m
    for i in range(half):
        term = (x_dom[i] * fo[i]) % M31
        out[i] = (fe[i] + term) % M31
        out[m - 1 - i] = (fe[i] - term) % M31
    return out


def circle_fft_interp(evals: List[int], domain: List[CirclePoint]) -> List[int]:
    """O(N log N) Inverse Circle FFT (interpolation from evaluations on `domain`)."""
    n = len(evals)
    if n == 1:
        return [evals[0] % M31]
    half = n // 2
    inv2 = (M31 + 1) // 2

    fe = [0] * half
    fo = [0] * half
    x_dom = [domain[i].x for i in range(half)]
    for i in range(half):
        v_pos = evals[i]
        v_neg = evals[n - 1 - i]
        fe[i] = ((v_pos + v_neg) * inv2) % M31
        fo[i] = (((v_pos - v_neg) * inv2) % M31 * m31_inv(domain[i].y)) % M31

    even_c = _x_fft_interp(fe, x_dom)
    odd_c = _x_fft_interp(fo, x_dom)
    coeffs = [0] * n
    for i in range(half):
        coeffs[2 * i] = even_c[i]
        coeffs[2 * i + 1] = odd_c[i]
    return coeffs


def _x_fft_interp(evals: List[int], x_dom: List[int]) -> List[int]:
    m = len(evals)
    if m == 1:
        return [evals[0] % M31]
    half = m // 2
    inv2 = (M31 + 1) // 2
    fe = [0] * half
    fo = [0] * half
    next_x = [(2 * x_dom[i] * x_dom[i] - 1) % M31 for i in range(half)]
    for i in range(half):
        v_pos = evals[i]
        v_neg = evals[m - 1 - i]
        fe[i] = ((v_pos + v_neg) * inv2) % M31
        fo[i] = (((v_pos - v_neg) * inv2) % M31 * m31_inv(x_dom[i])) % M31

    even_c = _x_fft_interp(fe, next_x)
    odd_c = _x_fft_interp(fo, next_x)
    coeffs = [0] * m
    for i in range(half):
        coeffs[2 * i] = even_c[i]
        coeffs[2 * i + 1] = odd_c[i]
    return coeffs


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    sizes = [16, 32, 64, 128, 256, 512]
    fft_rows: List[Dict[str, object]] = []

    for n in sizes:
        log_n = n.bit_length() - 1
        dom = standard_coset(log_n)
        coeffs = [rng.randrange(M31) for _ in range(n)]

        t0 = time.perf_counter()
        fast_eval = circle_fft_eval(coeffs, dom)
        t_cfft_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        recovered = circle_fft_interp(fast_eval, dom)
        t_icfft_ms = (time.perf_counter() - t0) * 1000.0
        assert recovered == coeffs

        t0 = time.perf_counter()
        slow_eval = naive_circle_eval(coeffs, dom)
        t_naive_ms = (time.perf_counter() - t0) * 1000.0
        assert fast_eval == slow_eval

        fft_rows.append(
            {
                "n": n,
                "cfft_ms": round(t_cfft_ms, 3),
                "icfft_ms": round(t_icfft_ms, 3),
                "naive_ms": round(t_naive_ms, 3),
                "speedup": round(t_naive_ms / max(t_cfft_ms, 1e-6), 2),
            }
        )

    # Field arithmetic throughput benchmark: M31 vs BN254 (50,000 muls)
    iters = 50_000
    a_m31, b_m31 = 123456789, 987654321
    t0 = time.perf_counter()
    acc1 = a_m31
    for _ in range(iters):
        acc1 = (acc1 * b_m31 + 7) % M31
    m31_ms = (time.perf_counter() - t0) * 1000.0

    a_bn = 12345678901234567890123456789012345678901234567890
    b_bn = 98765432109876543210987654321098765432109876543211
    t0 = time.perf_counter()
    acc2 = a_bn
    for _ in range(iters):
        acc2 = (acc2 * b_bn + 7) % BN254_P
    bn_ms = (time.perf_counter() - t0) * 1000.0

    m31_mops = round((iters / (m31_ms / 1000.0)) / 1e6, 2)
    bn_mops = round((iters / (bn_ms / 1000.0)) / 1e6, 2)

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Circle FFT O(N log N) vs. Naive Evaluation O(N^2) over Mersenne-31",
        subtitle="Twin-coset domains on C(F_{2^31 - 1}); exact bit-for-bit equivalence verified",
        x_labels=[str(r["n"]) for r in fft_rows],
        series=[
            ("Circle FFT (ms)", [float(r["cfft_ms"]) for r in fft_rows]),
            ("Naive Eval (ms)", [float(r["naive_ms"]) for r in fft_rows]),
        ],
        y_label="Time (ms)",
        out_path=charts_dir / "circle_fft_scaling.svg",
    )

    bar_chart(
        title="Field Multiply-Add Throughput: Mersenne-31 vs. 256-bit BN254",
        subtitle="50,000 sequential field multiply-add operations in CPython",
        labels=["Mersenne-31 (31-bit)", "BN254 Scalar (254-bit)"],
        values=[m31_mops, bn_mops],
        y_label="Throughput (M ops/s)",
        out_path=charts_dir / "m31_vs_bn254_throughput.svg",
    )

    return {
        "m31_prime": M31,
        "checksum": (acc1 + acc2) % 1000,
        "field_throughput_mops": {"m31": m31_mops, "bn254": bn_mops, "ratio": round(m31_mops / max(bn_mops, 1e-6), 2)},
        "fft_benchmarks": fft_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
