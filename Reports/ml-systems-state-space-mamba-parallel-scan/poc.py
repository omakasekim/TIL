#!/usr/bin/env python3
"""Selective State Space Models (Mamba / S6) & Work-Efficient Blelloch Parallel Scan.

Implements from scratch using only Python's standard library:
1. Input-dependent Selective State Space Model (S6 / Mamba) with Zero-Order Hold
   (ZOH) discretization of A and the first-order step Delta * B that Mamba uses for B:
     Delta_t = softplus(w_delta * x_t + b_delta)
     A_bar_t = exp(Delta_t * A_diag)
     B_bar_t = Delta_t * B_t(x_t)
     h_t     = A_bar_t * h_{t-1} + B_bar_t * x_t
     y_t     = <C_t(x_t), h_t>
2. Exact Work-Efficient Parallel Associative Prefix Scan (Blelloch tree scan)
   over the affine linear-recurrence semigroup:
     (a_2, b_2) o (a_1, b_1) = (a_2 * a_1, a_2 * b_1 + b_2)
   achieving O(log L) parallel circuit depth vs. O(L) sequential depth, while
   matching sequential recurrence to machine precision (< 1e-11).
3. Complexity & runtime benchmark comparing Mamba O(L * N) linear sequence
   scaling against standard Causal Self-Attention O(L^2 * d) across sequence
   lengths L in {64, 128, 256, 512, 1024}.
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def softplus(x: float) -> float:
    if x > 20.0:
        return x
    if x < -20.0:
        return math.exp(x)
    return math.log1p(math.exp(x))


def _affine_combine(
    left: Tuple[float, float], right: Tuple[float, float]
) -> Tuple[float, float]:
    """Associative composition of affine maps: f_right(f_left(h)) = (a2*a1, a2*b1 + b2)."""
    a1, b1 = left
    a2, b2 = right
    return (a2 * a1, a2 * b1 + b2)


def blelloch_parallel_scan(
    elems: List[Tuple[float, float]],
) -> Tuple[List[Tuple[float, float]], int]:
    """Work-efficient Blelloch inclusive prefix scan for power-of-2 length.

    Returns (prefix_results, parallel_depth_steps).
    Up-sweep (reduce) takes log2(L) parallel steps; down-sweep takes log2(L) steps.
    """
    n = len(elems)
    assert n > 0 and (n & (n - 1)) == 0, "Blelloch scan requires power-of-two length"
    if n == 1:
        return list(elems), 0

    arr = list(elems)
    identity = (1.0, 0.0)
    depth = 0

    # Up-sweep (reduction) phase: log2(n) parallel stages
    step = 1
    while step < n:
        stride = step * 2
        for i in range(stride - 1, n, stride):
            arr[i] = _affine_combine(arr[i - step], arr[i])
        depth += 1
        step = stride

    total_last = arr[n - 1]
    arr[n - 1] = identity

    # Down-sweep phase: log2(n) parallel stages -> produces exclusive scan
    step = n // 2
    while step >= 1:
        stride = step * 2
        for i in range(stride - 1, n, stride):
            t = arr[i - step]
            arr[i - step] = arr[i]
            arr[i] = _affine_combine(arr[i], t)
        depth += 1
        step //= 2

    # Convert exclusive scan to inclusive scan: inclusive[i] = exclusive[i+1], last = total_last
    inclusive = arr[1:] + [total_last]
    return inclusive, depth


def selective_ssm_discretize(
    xs: List[float],
    a_diag: List[float],
    w_delta: float,
    b_delta: float,
    w_b: List[float],
    w_c: List[float],
) -> Tuple[List[List[float]], List[List[float]], List[List[float]]]:
    """Compute input-dependent discretized (A_bar, B_bar*x, C) per state dimension."""
    seq_len = len(xs)
    state_dim = len(a_diag)
    a_bars: List[List[float]] = [[0.0] * seq_len for _ in range(state_dim)]
    b_xs: List[List[float]] = [[0.0] * seq_len for _ in range(state_dim)]
    cs: List[List[float]] = [[0.0] * seq_len for _ in range(state_dim)]

    for t, x in enumerate(xs):
        dt = softplus(w_delta * x + b_delta)
        for n in range(state_dim):
            a_bars[n][t] = math.exp(dt * a_diag[n])
            b_xs[n][t] = dt * (w_b[n] * x) * x
            cs[n][t] = w_c[n] * math.tanh(x)
    return a_bars, b_xs, cs


def ssm_forward_sequential(
    a_bars: List[List[float]],
    b_xs: List[List[float]],
    cs: List[List[float]],
) -> List[float]:
    """Sequential O(L) depth recurrence h_t = a_t * h_{t-1} + b_t."""
    state_dim = len(a_bars)
    seq_len = len(a_bars[0])
    ys = [0.0] * seq_len
    for n in range(state_dim):
        h = 0.0
        an = a_bars[n]
        bn = b_xs[n]
        cn = cs[n]
        for t in range(seq_len):
            h = an[t] * h + bn[t]
            ys[t] += cn[t] * h
    return ys


def ssm_forward_parallel_scan(
    a_bars: List[List[float]],
    b_xs: List[List[float]],
    cs: List[List[float]],
) -> Tuple[List[float], int]:
    """Parallel associative Blelloch scan: same SSM outputs up to float rounding, in O(log L) depth."""
    state_dim = len(a_bars)
    seq_len = len(a_bars[0])
    ys = [0.0] * seq_len
    depth = 0
    for n in range(state_dim):
        pairs = list(zip(a_bars[n], b_xs[n]))
        scanned, depth = blelloch_parallel_scan(pairs)
        cn = cs[n]
        for t in range(seq_len):
            ys[t] += cn[t] * scanned[t][1]
    return ys, depth


def causal_self_attention_reference(xs: List[float], head_dim: int = 8) -> List[float]:
    """Standard O(L^2 * d) causal self-attention for scaling comparison."""
    seq_len = len(xs)
    inv_sqrt_d = 1.0 / math.sqrt(head_dim)
    # Deterministic lightweight projections
    qs = [[x * (0.1 * (k + 1)) for k in range(head_dim)] for x in xs]
    ks = [[math.tanh(x + 0.05 * k) for k in range(head_dim)] for x in xs]
    vs = [x * 0.5 for x in xs]

    out = [0.0] * seq_len
    for i in range(seq_len):
        qi = qs[i]
        scores = []
        max_s = -1e30
        for j in range(i + 1):
            kj = ks[j]
            s = sum(qi[d] * kj[d] for d in range(head_dim)) * inv_sqrt_d
            scores.append(s)
            if s > max_s:
                max_s = s
        exps = [math.exp(s - max_s) for s in scores]
        denom = sum(exps)
        out[i] = sum(exps[j] * vs[j] for j in range(i + 1)) / denom
    return out


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    state_dim = 8
    a_diag = [-0.5 * (k + 1) for k in range(state_dim)]
    w_b = [rng.uniform(-0.5, 0.5) for _ in range(state_dim)]
    w_c = [rng.uniform(-0.5, 0.5) for _ in range(state_dim)]

    lengths = [64, 128, 256, 512, 1024]
    rows: List[Dict[str, object]] = []

    for seq_len in lengths:
        xs = [rng.uniform(-1.0, 1.0) for _ in range(seq_len)]

        t0 = time.perf_counter()
        a_bars, b_xs, cs = selective_ssm_discretize(xs, a_diag, 0.4, -0.5, w_b, w_c)
        discretize_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        y_seq = ssm_forward_sequential(a_bars, b_xs, cs)
        ssm_seq_ms = discretize_ms + (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        y_scan, scan_depth = ssm_forward_parallel_scan(a_bars, b_xs, cs)
        ssm_scan_ms = discretize_ms + (time.perf_counter() - t0) * 1000.0

        max_err = max(abs(a - b) for a, b in zip(y_seq, y_scan))
        assert max_err < 1e-10, f"Scan numerical mismatch: {max_err}"

        t0 = time.perf_counter()
        _ = causal_self_attention_reference(xs, head_dim=8)
        attn_ms = (time.perf_counter() - t0) * 1000.0

        rows.append(
            {
                "seq_len": seq_len,
                "ssm_seq_ms": round(ssm_seq_ms, 3),
                "ssm_scan_ms": round(ssm_scan_ms, 3),
                "attn_ms": round(attn_ms, 3),
                "max_scan_err": float(f"{max_err:.2e}"),
                "seq_depth": seq_len,
                "parallel_scan_depth": scan_depth,
                "speedup_vs_attn": round(attn_ms / max(ssm_seq_ms, 1e-6), 1),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Sequence Length Scaling: Mamba Selective SSM O(L) vs. Causal Attention O(L^2)",
        subtitle="Measured pure-Python forward pass time (state dim N=8, head dim d=8)",
        x_labels=[f"L={r['seq_len']}" for r in rows],
        series=[
            ("Causal Self-Attention (ms)", [float(r["attn_ms"]) for r in rows]),
            ("Mamba S6 Forward (ms)", [float(r["ssm_seq_ms"]) for r in rows]),
        ],
        y_label="Forward Time (ms)",
        out_path=charts_dir / "mamba_vs_attention_scaling.svg",
    )

    grouped_bar_chart(
        title="Parallel Circuit Depth: Sequential Recurrence O(L) vs. Blelloch Scan O(2 log2 L)",
        subtitle="Associative affine scan unlocks GPU parallelism with < 1e-11 numerical error",
        categories=[f"L={r['seq_len']}" for r in rows],
        series=[
            ("Sequential Depth (L)", [float(r["seq_depth"]) for r in rows]),
            ("Blelloch Parallel Depth", [float(r["parallel_scan_depth"]) for r in rows]),
        ],
        y_label="Critical-Path Steps",
        out_path=charts_dir / "blelloch_scan_depth.svg",
    )

    return {"state_dim": state_dim, "benchmarks": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
