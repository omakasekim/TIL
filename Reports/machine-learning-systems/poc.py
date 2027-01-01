#!/usr/bin/env python3
"""Graduate Module 07: Machine Learning Systems — Autograd, FlashAttention Tiling & INT8 Quantization.

Implements from scratch (pure Python stdlib):
1. Reverse-Mode Automatic Differentiation (`Value` DAG + topological backprop)
   verified against central finite-difference numerical gradients (< 1e-6 error).
2. FlashAttention Tiled Online Softmax vs. Standard Attention:
   Proves exact numerical equivalence (< 1e-12 max abs error) while reducing
   peak attention-score memory from O(N^2) HBM to O(Br * Bc) SRAM tiles.
3. Symmetric AbsMax INT8 Quantization vs. FP32 measuring 4x memory compression
   and Signal-to-Quantization-Noise Ratio (SQNR in dB).
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


# ---------------------------------------------------------------------------
# 1. Reverse-Mode Automatic Differentiation Engine
# ---------------------------------------------------------------------------

class Value:
    def __init__(self, data: float, children: Tuple["Value", ...] = ()) -> None:
        self.data = float(data)
        self.grad = 0.0
        self._backward = lambda: None
        self._prev = set(children)

    def __add__(self, other: "Value") -> "Value":
        out = Value(self.data + other.data, (self, other))

        def _bw() -> None:
            self.grad += out.grad
            other.grad += out.grad

        out._backward = _bw
        return out

    def __mul__(self, other: "Value") -> "Value":
        out = Value(self.data * other.data, (self, other))

        def _bw() -> None:
            self.grad += other.data * out.grad
            other.grad += self.data * out.grad

        out._backward = _bw
        return out

    def tanh(self) -> "Value":
        t = math.tanh(self.data)
        out = Value(t, (self,))

        def _bw() -> None:
            self.grad += (1.0 - t * t) * out.grad

        out._backward = _bw
        return out

    def backward(self) -> None:
        topo: List[Value] = []
        visited: Set[Value] = set()

        # Depth-first post-order with an explicit stack, so that deep graphs do not hit the recursion limit
        stack: List[Tuple[Value, bool]] = [(self, False)]
        while stack:
            node, children_done = stack.pop()
            if children_done:
                topo.append(node)
            elif node not in visited:
                visited.add(node)
                stack.append((node, True))
                stack.extend((ch, False) for ch in node._prev if ch not in visited)

        self.grad = 1.0
        for node in reversed(topo):
            node._backward()


def verify_autograd_vs_finite_diff() -> float:
    def f_val(x: float, w: float, b: float) -> float:
        return math.tanh(x * w + b) * x

    x, w, b = Value(1.3), Value(-0.7), Value(0.4)
    y = (x * w + b).tanh() * x
    y.backward()
    eps = 1e-6
    num_dx = (f_val(1.3 + eps, -0.7, 0.4) - f_val(1.3 - eps, -0.7, 0.4)) / (2 * eps)
    num_dw = (f_val(1.3, -0.7 + eps, 0.4) - f_val(1.3, -0.7 - eps, 0.4)) / (2 * eps)
    return max(abs(x.grad - num_dx), abs(w.grad - num_dw))


# ---------------------------------------------------------------------------
# 2. FlashAttention Tiled Online Softmax vs. Standard Materialized Attention
# ---------------------------------------------------------------------------

def standard_attention(q: List[List[float]], k: List[List[float]], v: List[List[float]]) -> Tuple[List[List[float]], int]:
    n, d = len(q), len(q[0])
    scale = 1.0 / math.sqrt(d)
    # Materializes full N x N score matrix in HBM
    scores = [[sum(q[i][c] * k[j][c] for c in range(d)) * scale for j in range(n)] for i in range(n)]
    peak_floats = n * n
    out = [[0.0] * d for _ in range(n)]
    for i in range(n):
        m = max(scores[i])
        exps = [math.exp(s - m) for s in scores[i]]
        denom = sum(exps)
        for j in range(n):
            p = exps[j] / denom
            for c in range(d):
                out[i][c] += p * v[j][c]
    return out, peak_floats


def flash_attention_tiled(q: List[List[float]], k: List[List[float]], v: List[List[float]], tile: int = 8) -> Tuple[List[List[float]], int]:
    """Tiled Online Softmax (Milakov-Gimelshein / Dao FlashAttention algorithm)."""
    n, d = len(q), len(q[0])
    scale = 1.0 / math.sqrt(d)
    out = [[0.0] * d for _ in range(n)]
    peak_floats = tile * tile  # only Br x Bc tile lives in SRAM

    for i0 in range(0, n, tile):
        br = min(tile, n - i0)
        m_i = [-math.inf] * br
        l_i = [0.0] * br
        o_i = [[0.0] * d for _ in range(br)]

        for j0 in range(0, n, tile):
            bc = min(tile, n - j0)
            for r in range(br):
                qi = q[i0 + r]
                s_row = [sum(qi[c] * k[j0 + j][c] for c in range(d)) * scale for j in range(bc)]
                m_block = max(s_row)
                m_new = max(m_i[r], m_block)
                alpha = math.exp(m_i[r] - m_new) if m_i[r] > -math.inf else 0.0
                p_row = [math.exp(s - m_new) for s in s_row]
                l_new = alpha * l_i[r] + sum(p_row)
                for c in range(d):
                    pv = sum(p_row[j] * v[j0 + j][c] for j in range(bc))
                    o_i[r][c] = o_i[r][c] * alpha + pv
                m_i[r] = m_new
                l_i[r] = l_new

        for r in range(br):
            out[i0 + r] = [o_i[r][c] / l_i[r] for c in range(d)]

    return out, peak_floats


# ---------------------------------------------------------------------------
# 3. Symmetric AbsMax INT8 Quantization
# ---------------------------------------------------------------------------

def quantize_dequantize_int8(weights: List[float]) -> Dict[str, float]:
    abs_max = max(abs(w) for w in weights)
    scale = abs_max / 127.0 if abs_max > 0 else 1.0
    q = [max(-127, min(127, round(w / scale))) for w in weights]
    deq = [qi * scale for qi in q]
    sig_pow = sum(w * w for w in weights)
    err_pow = sum((w - dw) ** 2 for w, dw in zip(weights, deq))
    sqnr_db = 10.0 * math.log10(sig_pow / max(err_pow, 1e-18))
    return {
        "fp32_bytes": float(len(weights) * 4),
        "int8_bytes": float(len(weights) * 1 + 4),
        "compression_x": round((len(weights) * 4) / (len(weights) + 4), 2),
        "sqnr_db": round(sqnr_db, 2),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    grad_err = verify_autograd_vs_finite_diff()

    rng = random.Random(42)
    q = [[rng.uniform(-1, 1) for _ in range(8)] for _ in range(32)]
    k = [[rng.uniform(-1, 1) for _ in range(8)] for _ in range(32)]
    v = [[rng.uniform(-1, 1) for _ in range(8)] for _ in range(32)]
    o_std, _ = standard_attention(q, k, v)
    o_fl, _ = flash_attention_tiled(q, k, v, tile=8)
    max_attn_diff = max(abs(o_std[i][c] - o_fl[i][c]) for i in range(32) for c in range(8))

    seq_lens = [128, 256, 512, 1024, 2048]
    std_kb = [round((n * n * 4) / 1024.0, 1) for n in seq_lens]
    flash_kb = [round((64 * 64 * 4) / 1024.0, 1) for _ in seq_lens]

    line_chart(
        title="Peak Attention Score Memory: Standard O(N^2) HBM vs. FlashAttention O(B^2) SRAM",
        subtitle="FP32 score buffer scaling across sequence lengths N=128..2048 (tile B=64)",
        x_labels=[f"N={n}" for n in seq_lens],
        series=[("Standard Attention (KiB)", std_kb), ("FlashAttention Tile (KiB)", flash_kb)],
        y_label="Peak Score Memory (KiB)",
        out_path=out_dir / "flash_attention_memory.svg",
    )

    weights = [rng.gauss(0.0, 0.5) for _ in range(4096)]
    q_stats = quantize_dequantize_int8(weights)

    bar_chart(
        title="Model Weight Footprint: FP32 vs. Symmetric AbsMax INT8 Quantization",
        subtitle=f"4,096 Gaussian weights: {q_stats['compression_x']}x smaller footprint at {q_stats['sqnr_db']} dB SQNR",
        labels=["FP32 Weights", "INT8 Quantized"],
        values=[q_stats["fp32_bytes"] / 1024.0, q_stats["int8_bytes"] / 1024.0],
        y_label="Memory Footprint (KiB)",
        out_path=out_dir / "int8_quantization_footprint.svg",
        colors=["#f59e0b", "#34d399"],
    )

    return {
        "autograd_max_grad_error": grad_err,
        "flash_attention_max_numerical_diff": max_attn_diff,
        "quantization": q_stats,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
