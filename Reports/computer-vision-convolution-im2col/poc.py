#!/usr/bin/env python3
"""Year 4 Module 13: Computer Vision — Direct 2D Convolution vs. im2col GEMM vs. Separable Conv.

Implements from scratch (pure Python stdlib):
1. Direct 2D Spatial Convolution (sliding window over H x W image with K x K kernel).
2. im2col + GEMM Convolution (unrolls K x K receptive fields into matrix columns
   and computes output via matrix-vector multiplication, mirroring cuDNN/BLAS).
3. Separable 1D-Factorized Convolution (for rank-1 kernels such as Gaussian blur
   and Sobel filters, reducing O(H*W*K^2) MACs to O(H*W*2K)).
4. Verifies exact numerical equivalence (< 1e-9 max abs error) and benchmarks MACs
   and runtime across kernel sizes K in {3, 5, 7, 9}.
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


def make_image(h: int, w: int, seed: int = 42) -> List[List[float]]:
    rng = random.Random(seed)
    return [[rng.uniform(0.0, 1.0) for _ in range(w)] for _ in range(h)]


def make_gaussian_1d(k: int, sigma: float = 1.5) -> List[float]:
    half = k // 2
    vals = [math.exp(-((i - half) ** 2) / (2.0 * sigma * sigma)) for i in range(k)]
    s = sum(vals)
    return [v / s for v in vals]


def outer_kernel(v: List[float], h: List[float]) -> List[List[float]]:
    return [[vi * hj for hj in h] for vi in v]


def conv2d_direct(img: List[List[float]], kernel: List[List[float]]) -> Tuple[List[List[float]], int]:
    H, W = len(img), len(img[0])
    K = len(kernel)
    out_h, out_w = H - K + 1, W - K + 1
    out = [[0.0] * out_w for _ in range(out_h)]
    macs = 0
    for r in range(out_h):
        for c in range(out_w):
            acc = 0.0
            for kr in range(K):
                row_img = img[r + kr]
                row_k = kernel[kr]
                for kc in range(K):
                    acc += row_img[c + kc] * row_k[kc]
            out[r][c] = acc
            macs += K * K
    return out, macs


def conv2d_im2col_gemm(img: List[List[float]], kernel: List[List[float]]) -> Tuple[List[List[float]], int]:
    """Unroll sliding patches into (out_h*out_w) x (K*K) matrix and multiply by flattened kernel."""
    H, W = len(img), len(img[0])
    K = len(kernel)
    out_h, out_w = H - K + 1, W - K + 1
    k_flat = [kernel[kr][kc] for kr in range(K) for kc in range(K)]

    # im2col matrix construction
    cols: List[List[float]] = []
    for r in range(out_h):
        for c in range(out_w):
            patch: List[float] = []
            for kr in range(K):
                patch.extend(img[r + kr][c : c + K])
            cols.append(patch)

    # GEMM (matrix-vector dot products)
    out_flat = [sum(a * b for a, b in zip(row, k_flat)) for row in cols]
    out = [out_flat[r * out_w : (r + 1) * out_w] for r in range(out_h)]
    macs = out_h * out_w * K * K
    return out, macs


def conv2d_separable(img: List[List[float]], k_vert: List[float], k_horiz: List[float]) -> Tuple[List[List[float]], int]:
    """Two-pass 1D convolution: horizontal pass followed by vertical pass."""
    H, W = len(img), len(img[0])
    K = len(k_horiz)
    out_h, out_w = H - K + 1, W - K + 1

    # Pass 1: Horizontal (H x out_w)
    tmp = [[0.0] * out_w for _ in range(H)]
    for r in range(H):
        row = img[r]
        for c in range(out_w):
            acc = 0.0
            for kc in range(K):
                acc += row[c + kc] * k_horiz[kc]
            tmp[r][c] = acc

    # Pass 2: Vertical (out_h x out_w)
    out = [[0.0] * out_w for _ in range(out_h)]
    for r in range(out_h):
        for c in range(out_w):
            acc = 0.0
            for kr in range(K):
                acc += tmp[r + kr][c] * k_vert[kr]
            out[r][c] = acc

    macs = (H * out_w + out_h * out_w) * K
    return out, macs


def max_abs_diff(a: List[List[float]], b: List[List[float]]) -> float:
    return max(abs(x - y) for ra, rb in zip(a, b) for x, y in zip(ra, rb))


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    img = make_image(48, 48, seed=42)
    kernels = [3, 5, 7, 9]
    rows: List[Dict[str, object]] = []
    dir_ms_list: List[float] = []
    im2_ms_list: List[float] = []
    sep_ms_list: List[float] = []
    dir_kmacs: List[float] = []
    sep_kmacs: List[float] = []

    for k in kernels:
        g1d = make_gaussian_1d(k)
        k2d = outer_kernel(g1d, g1d)

        t0 = time.perf_counter()
        out_dir_conv, macs_dir = conv2d_direct(img, k2d)
        t_dir = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        out_im2, macs_im2 = conv2d_im2col_gemm(img, k2d)
        t_im2 = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        out_sep, macs_sep = conv2d_separable(img, g1d, g1d)
        t_sep = (time.perf_counter() - t0) * 1000.0

        err_im2 = max_abs_diff(out_dir_conv, out_im2)
        err_sep = max_abs_diff(out_dir_conv, out_sep)
        assert err_im2 < 1e-9 and err_sep < 1e-9

        dir_ms_list.append(round(t_dir, 2))
        im2_ms_list.append(round(t_im2, 2))
        sep_ms_list.append(round(t_sep, 2))
        dir_kmacs.append(round(macs_dir / 1000.0, 1))
        sep_kmacs.append(round(macs_sep / 1000.0, 1))
        rows.append(
            {
                "kernel": f"{k}x{k}",
                "direct_ms": round(t_dir, 2),
                "im2col_ms": round(t_im2, 2),
                "separable_ms": round(t_sep, 2),
                "direct_kmacs": round(macs_dir / 1000.0, 1),
                "separable_kmacs": round(macs_sep / 1000.0, 1),
                "mac_reduction_x": round(macs_dir / macs_sep, 2),
            }
        )

    grouped_bar_chart(
        title="2D Convolution Multiply-Accumulate (KMACs): Direct/im2col vs. Separable",
        subtitle="48x48 image: rank-1 separable factorization reduces O(K^2) MACs to O(2K)",
        categories=[f"{k}x{k}" for k in kernels],
        series=[
            ("Direct / im2col (KMACs)", dir_kmacs),
            ("Separable 1D (KMACs)", sep_kmacs),
        ],
        y_label="Multiply-Accumulates (x1,000, lower is better)",
        out_path=out_dir / "conv2d_macs_comparison.svg",
    )

    line_chart(
        title="Pure-Python 2D Convolution Runtime Across Kernel Sizes (48x48 Image)",
        subtitle="Separable 1D scales linearly with K; Direct and im2col scale quadratically",
        x_labels=[f"{k}x{k}" for k in kernels],
        series=[
            ("Direct 2D (ms)", dir_ms_list),
            ("im2col + GEMM (ms)", im2_ms_list),
            ("Separable 1D (ms)", sep_ms_list),
        ],
        y_label="Elapsed Runtime (ms)",
        out_path=out_dir / "conv2d_runtime_scaling.svg",
    )

    return {"image_shape": [48, 48], "benchmarks": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
