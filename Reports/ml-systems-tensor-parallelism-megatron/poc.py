#!/usr/bin/env python3
"""PhD Year 2: Megatron-LM 1D Tensor Parallelism (Column-Parallel + Row-Parallel MLP).

Implements exact numerical Megatron-LM 1D Tensor Parallelism for a Transformer MLP
block Y = GeLU(X @ W1) @ W2 with both forward and backward passes:
- Column-Parallel W1 = [W1_0 | ... | W1_{TP-1}]: zero forward communication;
  backward uses AllReduce on dX across TP ranks (conjugate pair f / f*)
- Row-Parallel W2 = [W2_0; ...; W2_{TP-1}]: single AllReduce on partial outputs
  Y = sum_r Y_r in forward; zero communication in backward (conjugate pair g / g*)
- Verifies exact numerical equivalence (<1e-11 max error) for forward output Y
  and gradients (dX, dW1, dW2) against an unsharded single-GPU reference
- Models Transformer-layer memory & compute-vs-communication scaling across TP={1,2,4,8}
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

Matrix = List[List[float]]


def matmul(A: Matrix, B: Matrix) -> Matrix:
    m, k = len(A), len(A[0])
    n = len(B[0])
    out = [[0.0] * n for _ in range(m)]
    for i in range(m):
        ai = A[i]
        oi = out[i]
        for t in range(k):
            a_it = ai[t]
            bt = B[t]
            for j in range(n):
                oi[j] += a_it * bt[j]
    return out


def transpose(A: Matrix) -> Matrix:
    m, n = len(A), len(A[0])
    return [[A[i][j] for i in range(m)] for j in range(n)]


def mat_add(A: Matrix, B: Matrix) -> Matrix:
    return [[a + b for a, b in zip(ra, rb)] for ra, rb in zip(A, B)]


def gelu(x: float) -> float:
    return 0.5 * x * (1.0 + math.erf(x / math.sqrt(2.0)))


def gelu_grad(x: float) -> float:
    cdf = 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))
    pdf = math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)
    return cdf + x * pdf


def single_gpu_mlp_fwd_bwd(
    X: Matrix,
    W1: Matrix,
    W2: Matrix,
    dY: Matrix,
) -> Tuple[Matrix, Matrix, Matrix, Matrix]:
    """Unsharded single-GPU reference forward & backward for Y = GeLU(X @ W1) @ W2."""
    U = matmul(X, W1)
    Z = [[gelu(v) for v in row] for row in U]
    Y = matmul(Z, W2)

    # Backward propagation
    dW2 = matmul(transpose(Z), dY)
    dZ = matmul(dY, transpose(W2))
    dU = [[dz * gelu_grad(u) for dz, u in zip(rz, ru)] for rz, ru in zip(dZ, U)]
    dW1 = matmul(transpose(X), dU)
    dX = matmul(dU, transpose(W1))
    return Y, dX, dW1, dW2


def megatron_tp_mlp_fwd_bwd(
    X: Matrix,
    W1: Matrix,
    W2: Matrix,
    dY: Matrix,
    tp: int,
) -> Tuple[Matrix, Matrix, Matrix, Matrix, int]:
    """Megatron-LM 1D Tensor-Parallel forward & backward across `tp` GPU ranks.

    Returns (Y, dX, reassembled_dW1, reassembled_dW2, num_allreduces).
    """
    h = len(W1)
    ffn = len(W1[0])
    assert ffn % tp == 0, f"FFN dim {ffn} must be divisible by tp={tp}"
    shard = ffn // tp

    # Shard W1 column-wise: [H, ffn/tp] per rank; W2 row-wise: [ffn/tp, H] per rank
    W1_shards = [[row[r * shard : (r + 1) * shard] for row in W1] for r in range(tp)]
    W2_shards = [W2[r * shard : (r + 1) * shard] for r in range(tp)]

    # --- Forward ---
    # 1. Column-parallel W1 + elementwise GeLU (ZERO communication!)
    U_shards = [matmul(X, W1_shards[r]) for r in range(tp)]
    Z_shards = [[[gelu(v) for v in row] for row in U_shards[r]] for r in range(tp)]
    # 2. Row-parallel W2 -> partial outputs Y_r, followed by 1 AllReduce (g)
    Y_partials = [matmul(Z_shards[r], W2_shards[r]) for r in range(tp)]
    Y = Y_partials[0]
    for r in range(1, tp):
        Y = mat_add(Y, Y_partials[r])
    allreduces = 1 if tp > 1 else 0

    # --- Backward ---
    # 3. Row-parallel W2 backward (ZERO communication: g* is identity!)
    dW2_shards = [matmul(transpose(Z_shards[r]), dY) for r in range(tp)]
    dZ_shards = [matmul(dY, transpose(W2_shards[r])) for r in range(tp)]
    dU_shards = [
        [[dz * gelu_grad(u) for dz, u in zip(rz, ru)] for rz, ru in zip(dZ_shards[r], U_shards[r])]
        for r in range(tp)
    ]
    # 4. Column-parallel W1 backward -> dW1_r local, partial dX_r summed by 1 AllReduce (f*)
    dW1_shards = [matmul(transpose(X), dU_shards[r]) for r in range(tp)]
    dX_partials = [matmul(dU_shards[r], transpose(W1_shards[r])) for r in range(tp)]
    dX = dX_partials[0]
    for r in range(1, tp):
        dX = mat_add(dX, dX_partials[r])
    if tp > 1:
        allreduces += 1

    # Reassemble sharded weight gradients solely for numerical equivalence check
    dW1_full = [
        [val for r in range(tp) for val in dW1_shards[r][i]]
        for i in range(h)
    ]
    dW2_full = [row for r in range(tp) for row in dW2_shards[r]]
    return Y, dX, dW1_full, dW2_full, allreduces


def max_abs_diff(A: Matrix, B: Matrix) -> float:
    return max(abs(a - b) for ra, rb in zip(A, B) for a, b in zip(ra, rb))


def analytical_transformer_layer_metrics(
    tp: int,
    batch_seq: int = 2048,
    hidden: int = 4096,
    dtype_bytes: int = 2,
    nvlink_gbps: float = 300.0,
    gpu_tflops: float = 312.0,
) -> Dict[str, float]:
    """Analytical per-GPU memory, FLOPs, and AllReduce time for 1 Transformer layer (Attn + MLP)."""
    # Weights per layer: 4*H^2 (QKV+O) + 8*H^2 (MLP W1, W2) = 12*H^2 params
    total_params = 12 * hidden * hidden
    per_gpu_weight_mb = (total_params / tp) * dtype_bytes / (1024 * 1024)

    # Forward+Backward FLOPs per layer per GPU: ~72 * B*S*H^2 / tp
    flops_per_gpu = (72.0 * batch_seq * hidden * hidden) / tp
    compute_ms = (flops_per_gpu / (gpu_tflops * 1e12)) * 1e3

    # Megatron-LM performs 4 AllReduces per layer (2 fwd + 2 bwd) of tensor [B*S, H]
    if tp == 1:
        comm_ms = 0.0
        comm_mb = 0.0
    else:
        msg_bytes = batch_seq * hidden * dtype_bytes
        ring_bytes_per_ar = 2.0 * ((tp - 1) / tp) * msg_bytes
        total_comm_bytes = 4.0 * ring_bytes_per_ar
        comm_mb = total_comm_bytes / (1024 * 1024)
        comm_ms = (total_comm_bytes / (nvlink_gbps * 1e9)) * 1e3

    return {
        "tp": tp,
        "weight_mb_per_gpu": round(per_gpu_weight_mb, 2),
        "compute_ms": round(compute_ms, 3),
        "comm_ms": round(comm_ms, 3),
        "comm_mb": round(comm_mb, 2),
        "comm_overhead_pct": round(100.0 * comm_ms / max(compute_ms + comm_ms, 1e-9), 2),
    }


def run_benchmarks() -> Dict[str, object]:
    # 1. Numerical equivalence test (B*S=6, H=8, FFN=32) at TP = 2, 4, 8
    rng = random.Random(2026)
    X = [[rng.uniform(-0.5, 0.5) for _ in range(8)] for _ in range(6)]
    W1 = [[rng.uniform(-0.3, 0.3) for _ in range(32)] for _ in range(8)]
    W2 = [[rng.uniform(-0.3, 0.3) for _ in range(8)] for _ in range(32)]
    dY = [[rng.uniform(-0.5, 0.5) for _ in range(8)] for _ in range(6)]

    ref_Y, ref_dX, ref_dW1, ref_dW2 = single_gpu_mlp_fwd_bwd(X, W1, W2, dY)
    errs: Dict[str, Dict[str, float]] = {}
    for tp in (2, 4, 8):
        tp_Y, tp_dX, tp_dW1, tp_dW2, num_ar = megatron_tp_mlp_fwd_bwd(X, W1, W2, dY, tp=tp)
        row = {
            "Y_err": max_abs_diff(ref_Y, tp_Y),
            "dX_err": max_abs_diff(ref_dX, tp_dX),
            "dW1_err": max_abs_diff(ref_dW1, tp_dW1),
            "dW2_err": max_abs_diff(ref_dW2, tp_dW2),
        }
        assert max(row.values()) < 1e-12
        errs[f"TP={tp}"] = {**row, "allreduces_mlp_fwd_bwd": num_ar}

    # 2. Analytical Transformer layer scaling across TP = 1, 2, 4, 8
    tp_rows = [analytical_transformer_layer_metrics(tp=tp) for tp in (1, 2, 4, 8)]

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Megatron-LM Tensor Parallelism: Per-GPU Weight Memory (H=4096)",
        subtitle="1D column/row sharding linearly reduces per-GPU parameter footprint as O(1/TP)",
        x_labels=[f"TP={int(r['tp'])}" for r in tp_rows],
        series=[
            ("Weights / GPU (MB)", [float(r["weight_mb_per_gpu"]) for r in tp_rows]),
            ("AllReduce Traffic / Layer (MB)", [float(r["comm_mb"]) for r in tp_rows]),
        ],
        y_label="Megabytes (MB)",
        out_path=charts_dir / "megatron_tp_memory_scaling.svg",
    )

    grouped_bar_chart(
        title="Megatron-LM Compute vs AllReduce Time per Layer (A100 312 TFLOPS, 300 GB/s)",
        subtitle="Compute scales down as 1/TP while 4 AllReduces grow toward 2*(TP-1)/TP",
        categories=[f"TP={int(r['tp'])}" for r in tp_rows],
        series=[
            ("Compute Time (ms)", [float(r["compute_ms"]) for r in tp_rows]),
            ("AllReduce Comm (ms)", [float(r["comm_ms"]) for r in tp_rows]),
        ],
        y_label="Time per Layer (ms)",
        out_path=charts_dir / "megatron_tp_comm_vs_compute.svg",
    )

    return {"numerical_verification": errs, "layer_scaling": tp_rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
