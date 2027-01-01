#!/usr/bin/env python3
"""OCP Microscaling (MX) FP4/FP6 Block-Floating-Point Quantization Simulator.

Implements:
1. Exact OCP Microscaling (MX) quantization with block size k = 32 and shared
   power-of-two E8M0 scale factor (exponent-only scale per 32 elements):
   - MXFP4 (E2M1: sign + 2-bit exp + 1-bit mantissa -> values +/-{0, 0.5, 1, 1.5, 2, 3, 4, 6})
   - MXFP6 (E2M3: sign + 2-bit exp + 3-bit mantissa -> max representable 7.5)
2. Baseline uniform quantizers for comparison:
   - INT4 Per-Tensor symmetric quantization (1 scale for entire tensor)
   - INT4 Group-32 symmetric quantization (FP16 scale per 32 elements)
3. Evaluates Signal-to-Quantization-Noise Ratio (SQNR in dB) and quantized GEMM
   relative Frobenius error across increasing activation outlier magnitudes,
   plus effective bits-per-parameter (BPP) memory footprint.
"""

from __future__ import annotations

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

from scripts.svg_charts import grouped_bar_chart, line_chart

# Exact representable non-negative magnitudes for FP4 E2M1
FP4_E2M1_LEVELS = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0)


def _build_fp6_e2m3_levels() -> Tuple[float, ...]:
    """Generate exact non-negative magnitudes for FP6 E2M3 (bias=1)."""
    vals = [0.0]
    # Subnormals (exp=0): (m / 8) * 2^(1 - 1) = m / 8 for m in 1..7
    for m in range(1, 8):
        vals.append(m / 8.0)
    # Normals (exp in 1..3): (1 + m / 8) * 2^(exp - 1)
    for exp in range(1, 4):
        for m in range(8):
            vals.append((1.0 + m / 8.0) * (2.0 ** (exp - 1)))
    return tuple(sorted(set(vals)))


FP6_E2M3_LEVELS = _build_fp6_e2m3_levels()


def _nearest_level(x: float, levels: Sequence[float]) -> float:
    """Round to the nearest level. Ties go to the even mantissa, as the OCP MX spec asks."""
    sign = -1.0 if x < 0.0 else 1.0
    ax = abs(x)
    best = 0
    best_err = abs(ax - levels[0])
    for idx in range(1, len(levels)):
        err = abs(ax - levels[idx])
        # `levels` is in code order, so an even index means an even mantissa
        if err < best_err or (err == best_err and idx % 2 == 0):
            best_err = err
            best = idx
    return sign * levels[best]


def _e8m0_shared_scale(block: Sequence[float], max_elem: float) -> float:
    """Compute power-of-two E8M0 shared exponent scale for a block of 32 values."""
    amax = max((abs(v) for v in block), default=0.0)
    if amax == 0.0:
        return 1.0
    # Shared scale X = 2^floor(log2(amax)) / 2^floor(log2(max_elem))
    exp_max = math.floor(math.log2(amax))
    exp_elem = math.floor(math.log2(max_elem))
    return 2.0 ** (exp_max - exp_elem)


def quantize_dequantize_mx(vec: Sequence[float], levels: Sequence[float], block_size: int = 32) -> List[float]:
    """Quantize and dequantize a vector using OCP MX block-floating-point format."""
    max_elem = levels[-1]
    out: List[float] = []
    for i in range(0, len(vec), block_size):
        blk = vec[i : i + block_size]
        scale = _e8m0_shared_scale(blk, max_elem)
        for v in blk:
            q = _nearest_level(v / scale, levels)
            out.append(q * scale)
    return out


def quantize_dequantize_int4_pertensor(vec: Sequence[float]) -> List[float]:
    amax = max((abs(v) for v in vec), default=1e-12)
    scale = amax / 7.0
    if scale == 0.0:
        return [0.0] * len(vec)
    return [max(-7, min(7, round(v / scale))) * scale for v in vec]


def quantize_dequantize_int4_group32(vec: Sequence[float], block_size: int = 32) -> List[float]:
    out: List[float] = []
    for i in range(0, len(vec), block_size):
        blk = vec[i : i + block_size]
        amax = max((abs(v) for v in blk), default=0.0)
        scale = amax / 7.0 if amax > 0.0 else 1.0
        for v in blk:
            out.append(max(-7, min(7, round(v / scale))) * scale)
    return out


def sqnr_db(ref: Sequence[float], approx: Sequence[float]) -> float:
    sig_pow = sum(x * x for x in ref)
    noise_pow = sum((x - y) ** 2 for x, y in zip(ref, approx))
    if noise_pow <= 1e-18:
        return 100.0
    return 10.0 * math.log10(sig_pow / noise_pow)


def generate_heavy_tail_tensor(n: int, outlier_mult: float, seed: int = 42) -> List[float]:
    """Generate Gaussian tensor with 2% heavy-tail outlier activations (LLM channel spikes)."""
    rng = random.Random(seed)
    vec = [rng.gauss(0.0, 1.0) for _ in range(n)]
    stride = 50
    for i in range(0, n, stride):
        vec[i] *= outlier_mult
    return vec


def gemm_rel_error(
    rows: int,
    k: int,
    cols: int,
    fmt: str,
    outlier_mult: float,
    seed: int = 7,
) -> float:
    """Measure relative Frobenius error of quantized A @ B vs. FP32 A @ B."""
    rng = random.Random(seed)
    A = [generate_heavy_tail_tensor(k, outlier_mult, seed=seed + r) for r in range(rows)]
    B = [[rng.gauss(0.0, 1.0) for _ in range(k)] for _ in range(cols)]  # B stored transposed (cols x k)

    def q_fn(v: List[float]) -> List[float]:
        if fmt == "INT4-PerTensor":
            return quantize_dequantize_int4_pertensor(v)
        if fmt == "INT4-Group32":
            return quantize_dequantize_int4_group32(v)
        if fmt == "MXFP4":
            return quantize_dequantize_mx(v, FP4_E2M1_LEVELS)
        if fmt == "MXFP6":
            return quantize_dequantize_mx(v, FP6_E2M3_LEVELS)
        raise ValueError(fmt)

    Aq = [q_fn(row) for row in A]
    Bq = [q_fn(col) for col in B]

    err_sq = 0.0
    ref_sq = 0.0
    for r in range(rows):
        for c in range(cols):
            exact = sum(a * b for a, b in zip(A[r], B[c]))
            approx = sum(a * b for a, b in zip(Aq[r], Bq[c]))
            ref_sq += exact * exact
            err_sq += (exact - approx) ** 2
    return math.sqrt(err_sq / max(ref_sq, 1e-18)) * 100.0


def run_benchmark() -> Dict[str, object]:
    t0 = time.perf_counter()
    outlier_scales = [1.0, 4.0, 8.0, 16.0]
    sqnr_rows: List[Dict[str, object]] = []
    for mult in outlier_scales:
        vec = generate_heavy_tail_tensor(2048, mult, seed=42)
        s_pt = sqnr_db(vec, quantize_dequantize_int4_pertensor(vec))
        s_g32 = sqnr_db(vec, quantize_dequantize_int4_group32(vec))
        s_mx4 = sqnr_db(vec, quantize_dequantize_mx(vec, FP4_E2M1_LEVELS))
        s_mx6 = sqnr_db(vec, quantize_dequantize_mx(vec, FP6_E2M3_LEVELS))
        sqnr_rows.append(
            {
                "outlier_mult": f"{int(mult)}x",
                "int4_pertensor_db": round(s_pt, 2),
                "int4_group32_db": round(s_g32, 2),
                "mxfp4_db": round(s_mx4, 2),
                "mxfp6_db": round(s_mx6, 2),
            }
        )

    formats = [
        ("INT4-PerTensor", 4.0),
        ("INT4-Group32", 4.5),  # 4 bits + 16-bit FP16 scale / 32
        ("MXFP4", 4.25),        # 4 bits + 8-bit E8M0 scale / 32
        ("MXFP6", 6.25),        # 6 bits + 8-bit E8M0 scale / 32
    ]
    gemm_rows: List[Dict[str, object]] = []
    for fmt, bpp in formats:
        err_clean = gemm_rel_error(16, 128, 16, fmt, outlier_mult=1.0, seed=13)
        err_out = gemm_rel_error(16, 128, 16, fmt, outlier_mult=12.0, seed=13)
        gemm_rows.append(
            {
                "format": fmt,
                "bits_per_param": bpp,
                "compression_vs_fp16": round(16.0 / bpp, 2),
                "gemm_err_normal_pct": round(err_clean, 2),
                "gemm_err_outlier_pct": round(err_out, 2),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Quantization SQNR (dB) vs. Activation Outlier Magnitude",
        subtitle="OCP Microscaling (MXFP4/MXFP6, k=32 E8M0) vs. Per-Tensor & Group-32 INT4",
        x_labels=[str(r["outlier_mult"]) for r in sqnr_rows],
        series=[
            ("MXFP6 (6.25 bpp)", [float(r["mxfp6_db"]) for r in sqnr_rows]),
            ("MXFP4 (4.25 bpp)", [float(r["mxfp4_db"]) for r in sqnr_rows]),
            ("INT4 Group-32 (4.5 bpp)", [float(r["int4_group32_db"]) for r in sqnr_rows]),
            ("INT4 Per-Tensor (4.0 bpp)", [float(r["int4_pertensor_db"]) for r in sqnr_rows]),
        ],
        y_label="SQNR (dB)",
        out_path=charts_dir / "mx_sqnr_outliers.svg",
    )

    grouped_bar_chart(
        title="Quantized GEMM Relative Error (%): Normal vs. 12x Outlier Channels",
        subtitle="16x128 @ 128x16 matmul error relative to FP32 reference",
        categories=[str(r["format"]) for r in gemm_rows],
        series=[
            ("Normal Dist Error (%)", [float(r["gemm_err_normal_pct"]) for r in gemm_rows]),
            ("12x Outlier Error (%)", [float(r["gemm_err_outlier_pct"]) for r in gemm_rows]),
        ],
        y_label="Relative Frobenius Error (%)",
        out_path=charts_dir / "mx_gemm_error_and_bpp.svg",
    )

    return {
        "sqnr_rows": sqnr_rows,
        "gemm_rows": gemm_rows,
        "benchmark_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
