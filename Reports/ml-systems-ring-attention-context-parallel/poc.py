#!/usr/bin/env python3
"""Ring Attention & Context Parallelism with Numerically Stable Online Softmax.

Implements from scratch using only Python's standard library:
1. Monolithic Causal Self-Attention reference computing exact Attention(Q, K, V)
   over the full sequence length L.
2. Distributed Ring Attention across P devices in a logical ring:
   - Each device r holds only its local query shard Q_r (length L/P) and local
     key-value shard (K_r, V_r).
   - Over P ring communication rounds, (K, V) blocks circulate clockwise while
     each device accumulates exact causal attention outputs using FlashAttention-
     style online Log-Sum-Exp (LSE) rescaling (maintaining running max m_i and
     denominator l_i without ever materializing the L x L attention matrix).
   - Verifies exact numerical equivalence (max error < 1e-11) against monolithic
     full-sequence causal self-attention across P in {2, 4, 8}.
3. Analytical roofline model of compute-vs-communication overlap
   (NVLink/RDMA KV ring pass overlapped with blockwise QK^T / PV GEMM) and
   per-device activation memory reduction (1/P scaling).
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

Matrix = List[List[float]]


def _dot(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def monolithic_causal_attention(q: Matrix, k: Matrix, v: Matrix) -> Matrix:
    """Exact full-sequence causal attention O(L^2 * d)."""
    seq_len = len(q)
    d = len(q[0])
    scale = 1.0 / math.sqrt(d)
    out: Matrix = [[0.0] * d for _ in range(seq_len)]
    for i in range(seq_len):
        scores = [_dot(q[i], k[j]) * scale for j in range(i + 1)]
        m = max(scores)
        exps = [math.exp(s - m) for s in scores]
        denom = sum(exps)
        for j, w in enumerate(exps):
            wj = w / denom
            vj = v[j]
            for c in range(d):
                out[i][c] += wj * vj[c]
    return out


def ring_attention_causal(
    q: Matrix, k: Matrix, v: Matrix, num_devices: int
) -> Tuple[Matrix, Dict[str, float]]:
    """Simulate P-device Ring Attention with exact online LSE softmax rescaling.

    Each device r owns Q_r = Q[r*B:(r+1)*B] and circulates (K_src, V_src) blocks
    around the ring for P rounds, skipping strictly future KV blocks (causal mask).
    """
    seq_len = len(q)
    d = len(q[0])
    assert seq_len % num_devices == 0
    block = seq_len // num_devices
    scale = 1.0 / math.sqrt(d)

    # Shard Q, K, V across P devices
    q_shards = [q[r * block : (r + 1) * block] for r in range(num_devices)]
    k_shards = [k[r * block : (r + 1) * block] for r in range(num_devices)]
    v_shards = [v[r * block : (r + 1) * block] for r in range(num_devices)]

    # Per-device online softmax state: running output acc, running max m, running sum l
    acc = [[[0.0] * d for _ in range(block)] for _ in range(num_devices)]
    m_run = [[-1e30] * block for _ in range(num_devices)]
    l_run = [[0.0] * block for _ in range(num_devices)]

    # Circulating KV buffers: initially device r holds shard r
    cur_kv_owner = list(range(num_devices))
    blocks_computed = 0
    blocks_skipped_causal = 0

    for _step in range(num_devices):
        for r in range(num_devices):
            kv_id = cur_kv_owner[r]
            q_start = r * block
            kv_start = kv_id * block
            if kv_start > q_start + block - 1:
                # Entire KV block is strictly in the future -> skipped by causal mask!
                blocks_skipped_causal += 1
                continue
            blocks_computed += 1
            qr = q_shards[r]
            ks = k_shards[kv_id]
            vs = v_shards[kv_id]

            for qi in range(block):
                global_q = q_start + qi
                # Compute valid causal keys in this KV block
                valid_end = min(block, global_q - kv_start + 1)
                if valid_end <= 0:
                    continue
                scores = [_dot(qr[qi], ks[kj]) * scale for kj in range(valid_end)]
                m_blk = max(scores)
                m_new = max(m_run[r][qi], m_blk)

                # Rescale previous accumulator and denominator
                alpha = math.exp(m_run[r][qi] - m_new) if l_run[r][qi] > 0.0 else 0.0
                exps = [math.exp(s - m_new) for s in scores]
                l_blk = sum(exps)
                l_new = alpha * l_run[r][qi] + l_blk

                row_acc = acc[r][qi]
                if alpha != 1.0:
                    for c in range(d):
                        row_acc[c] *= alpha
                for kj in range(valid_end):
                    w = exps[kj]
                    vk = vs[kj]
                    for c in range(d):
                        row_acc[c] += w * vk[c]

                m_run[r][qi] = m_new
                l_run[r][qi] = l_new

        # Ring shift: device r receives KV block from (r - 1) mod P
        cur_kv_owner = [cur_kv_owner[(r - 1) % num_devices] for r in range(num_devices)]

    # Finalize normalized outputs across all P devices
    full_out: Matrix = []
    for r in range(num_devices):
        for qi in range(block):
            inv_l = 1.0 / l_run[r][qi]
            full_out.append([v_c * inv_l for v_c in acc[r][qi]])

    metrics = {
        "blocks_computed": float(blocks_computed),
        "blocks_skipped_causal": float(blocks_skipped_causal),
        "peak_kv_tokens_per_device": float(2 * block),  # current + double-buffered incoming KV
    }
    return full_out, metrics


def model_overlap_latency_ms(
    block_tokens: int,
    hidden_dim: int = 4096,
    num_devices: int = 8,
    gpu_tflops: float = 300.0,
    link_gbps: float = 400.0,
) -> Tuple[float, float, float]:
    """Roofline model comparing non-overlapped vs. overlapped Ring Attention step time.

    Returns (compute_ms, comm_ms, overlapped_step_ms) per ring round.
    - Blockwise attention FLOPs (QK^T + PV): 4 * B^2 * d
    - KV block transfer size (FP16 K + V): 2 * B * d * 2 bytes = 4 * B * d bytes
    """
    flops = 4.0 * (block_tokens ** 2) * hidden_dim
    compute_ms = (flops / (gpu_tflops * 1e12)) * 1000.0
    comm_bytes = 4.0 * block_tokens * hidden_dim
    comm_ms = (comm_bytes / (link_gbps * 1e9)) * 1000.0
    overlapped_ms = max(compute_ms, comm_ms)
    return round(compute_ms, 4), round(comm_ms, 4), round(overlapped_ms, 4)


def comm_hidden_pct(block_tokens: int, gpu_tflops: float = 300.0, link_gbps: float = 400.0) -> float:
    """Share of the KV transfer that fits behind compute: 4*B^2*d/F over 4*B*d/W = B*W/F."""
    return round(min(1.0, block_tokens * link_gbps / (gpu_tflops * 1000.0)) * 100.0, 1)


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    seq_len = 64
    d = 16
    q = [[rng.uniform(-1.0, 1.0) for _ in range(d)] for _ in range(seq_len)]
    k = [[rng.uniform(-1.0, 1.0) for _ in range(d)] for _ in range(seq_len)]
    v = [[rng.uniform(-1.0, 1.0) for _ in range(d)] for _ in range(seq_len)]

    t0 = time.perf_counter()
    ref_out = monolithic_causal_attention(q, k, v)
    ref_ms = (time.perf_counter() - t0) * 1000.0

    ring_rows: List[Dict[str, object]] = []
    for p in (1, 2, 4, 8):
        t0 = time.perf_counter()
        ring_out, meta = ring_attention_causal(q, k, v, num_devices=p)
        r_ms = (time.perf_counter() - t0) * 1000.0
        max_err = max(
            abs(ref_out[i][c] - ring_out[i][c]) for i in range(seq_len) for c in range(d)
        )
        assert max_err < 1e-11, f"Ring Attention numerical mismatch for P={p}: {max_err}"

        # Per-device activation memory (MB) for 128K context, d=4096, FP16 (2 bytes)
        ctx_128k = 131072
        mono_mem_mb = (3 * ctx_128k * 4096 * 2) / (1024 ** 2)  # Q, K, V full sequence
        ring_mem_mb = ((ctx_128k / p) * 4096 * 2 * 5) / (1024 ** 2)  # Q_shard + 2*(K,V) double-buf
        ring_rows.append(
            {
                "devices": p,
                "max_abs_err": float(f"{max_err:.2e}"),
                "sim_ms": round(r_ms, 2),
                "blocks_computed": int(meta["blocks_computed"]),
                "blocks_skipped_causal": int(meta["blocks_skipped_causal"]),
                "mono_mem_mb_128k": round(mono_mem_mb, 1),
                "ring_mem_mb_128k": round(ring_mem_mb, 1),
            }
        )

    # Compute vs. communication overlap across block sizes B (d=4096, 300 TFLOPS, 400 GB/s NVLink)
    block_sizes = [512, 1024, 2048, 4096, 8192]
    overlap_rows: List[Dict[str, object]] = []
    for b in block_sizes:
        comp, comm, ov = model_overlap_latency_ms(b)
        overlap_rows.append(
            {
                "block_tokens": b,
                "compute_ms": comp,
                "comm_ms": comm,
                "no_overlap_ms": round(comp + comm, 4),
                "overlapped_ms": ov,
                "comm_hidden_pct": comm_hidden_pct(b),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Per-Device Activation Memory (128K Context, d=4096, FP16)",
        subtitle="Ring Attention shards sequence length L across P devices (1/P memory scaling)",
        categories=[f"P={r['devices']}" for r in ring_rows],
        series=[
            ("Monolithic (MB)", [float(r["mono_mem_mb_128k"]) for r in ring_rows]),
            ("Ring Attention (MB)", [float(r["ring_mem_mb_128k"]) for r in ring_rows]),
        ],
        y_label="Memory / GPU (MB)",
        out_path=charts_dir / "ring_attention_memory_scaling.svg",
    )

    line_chart(
        title="Ring Attention Compute-Communication Overlap vs. Block Size",
        subtitle="As block size B >= 1024, quadratic O(B^2 d) compute completely hides linear O(B d) KV ring transfer",
        x_labels=[f"B={r['block_tokens']}" for r in overlap_rows],
        series=[
            ("Non-Overlapped (ms)", [float(r["no_overlap_ms"]) for r in overlap_rows]),
            ("Overlapped Ring (ms)", [float(r["overlapped_ms"]) for r in overlap_rows]),
            ("KV Transfer Only (ms)", [float(r["comm_ms"]) for r in overlap_rows]),
        ],
        y_label="Step Latency (ms)",
        out_path=charts_dir / "ring_comm_overlap.svg",
    )

    return {
        "ref_ms": round(ref_ms, 2),
        "ring_verification": ring_rows,
        "overlap_roofline": overlap_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
