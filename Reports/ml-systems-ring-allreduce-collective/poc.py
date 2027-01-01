#!/usr/bin/env python3
"""PhD Year 2: Distributed ML Collective Communication (Ring AllReduce vs Tree vs PS).

Implements exact numerical Ring AllReduce (Scatter-Reduce + AllGather) across P
simulated GPU ranks and compares Hockney alpha-beta communication models for:
1. Parameter Server (PS): root bottlenecks at 2*(P-1)*M / BW
2. Ring AllReduce: 2*(P-1)*alpha + 2*((P-1)/P)*M / BW (bandwidth-optimal O(1) per GPU!)
3. Recursive Halving-Doubling (Tree) AllReduce: 2*log2(P)*alpha + 2*((P-1)/P)*M / BW
   (latency-optimal for small tensors!)
Verifies exact numerical gradient reduction equivalence across all P ranks.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

# Interconnect parameters (representative of NVLink / InfiniBand fabric)
ALPHA_US = 5.0  # per-step startup latency (microseconds)
BW_GBPS = 100.0  # per-link unidirectional bandwidth (GB/s = KB/us -> 100 GB/s = 100_000 B/us)
BW_BYTES_PER_US = BW_GBPS * 1000.0  # 1e11 B/s = 1e5 B/us


def ring_allreduce_numerical(rank_tensors: List[List[float]]) -> Tuple[List[List[float]], int, int]:
    """Execute exact Ring AllReduce (Scatter-Reduce + AllGather) across P ranks.

    Returns (reduced_tensors_per_rank, total_steps, bytes_sent_per_rank_floats).
    """
    p = len(rank_tensors)
    n = len(rank_tensors[0])
    if n % p != 0:
        raise ValueError(f"Tensor length {n} must be divisible by P={p}")
    chunk = n // p
    bufs = [list(t) for t in rank_tensors]
    floats_sent_per_rank = 0

    # Phase 1: Scatter-Reduce (P - 1 steps)
    # In step s, rank r sends chunk (r - s) mod P to rank (r + 1) mod P, which accumulates it
    for s in range(p - 1):
        in_flight: List[Tuple[int, int, List[float]]] = []
        for r in range(p):
            send_chunk_idx = (r - s) % p
            start = send_chunk_idx * chunk
            payload = bufs[r][start : start + chunk]
            dst = (r + 1) % p
            in_flight.append((dst, send_chunk_idx, payload))
        for dst, c_idx, payload in in_flight:
            start = c_idx * chunk
            for k in range(chunk):
                bufs[dst][start + k] += payload[k]
        floats_sent_per_rank += chunk

    # Phase 2: AllGather (P - 1 steps)
    # In step s, rank r sends its fully-reduced chunk (r + 1 - s) mod P to (r + 1) mod P
    for s in range(p - 1):
        in_flight_ag: List[Tuple[int, int, List[float]]] = []
        for r in range(p):
            send_chunk_idx = (r + 1 - s) % p
            start = send_chunk_idx * chunk
            payload = bufs[r][start : start + chunk]
            dst = (r + 1) % p
            in_flight_ag.append((dst, send_chunk_idx, payload))
        for dst, c_idx, payload in in_flight_ag:
            start = c_idx * chunk
            bufs[dst][start : start + chunk] = payload
        floats_sent_per_rank += chunk

    return bufs, 2 * (p - 1), floats_sent_per_rank


def hockney_time_us(algo: str, p: int, msg_bytes: int) -> float:
    """Analytical alpha-beta completion time (microseconds) for collective of size `msg_bytes`."""
    if p <= 1:
        return 0.0
    if algo == "PS":
        # Parameter server: root receives (P-1)*M and broadcasts (P-1)*M
        return 2.0 * ALPHA_US + (2.0 * (p - 1) * msg_bytes) / BW_BYTES_PER_US
    if algo == "RING":
        return 2.0 * (p - 1) * ALPHA_US + (2.0 * (p - 1) / p) * msg_bytes / BW_BYTES_PER_US
    if algo == "TREE":
        steps = 2.0 * math.log2(p)
        return steps * ALPHA_US + (2.0 * (p - 1) / p) * msg_bytes / BW_BYTES_PER_US
    raise ValueError(f"Unknown algorithm: {algo}")


def run_benchmarks() -> Dict[str, object]:
    # 1. Numerical verification on P=8 ranks, 64 floats
    rng = random.Random(2026)
    ranks_8 = [[rng.uniform(-1.0, 1.0) for _ in range(64)] for _ in range(8)]
    expected = [sum(ranks_8[r][i] for r in range(8)) for i in range(64)]
    out_8, steps_8, floats_sent = ring_allreduce_numerical(ranks_8)
    max_err = max(abs(out_8[r][i] - expected[i]) for r in range(8) for i in range(64))
    assert max_err < 1e-12

    # 2. Large-tensor scaling (M = 64 MB FP32 gradients) across P in {2, 4, 8, 16, 32}
    ps = [2, 4, 8, 16, 32]
    large_bytes = 64 * 1024 * 1024
    large_rows: List[Dict[str, object]] = []
    for p in ps:
        large_rows.append(
            {
                "gpus": p,
                "ps_us": round(hockney_time_us("PS", p, large_bytes), 1),
                "ring_us": round(hockney_time_us("RING", p, large_bytes), 1),
                "tree_us": round(hockney_time_us("TREE", p, large_bytes), 1),
                "ring_speedup_vs_ps": round(
                    hockney_time_us("PS", p, large_bytes) / hockney_time_us("RING", p, large_bytes), 2
                ),
            }
        )

    # 3. Message-size crossover at P = 32 GPUs (16 KB .. 64 MB)
    msg_sizes_kb = [16, 64, 256, 1024, 16384, 65536]
    crossover_rows: List[Dict[str, object]] = []
    for kb in msg_sizes_kb:
        b = kb * 1024
        crossover_rows.append(
            {
                "size_label": f"{kb}KB" if kb < 1024 else f"{kb // 1024}MB",
                "ring_us": round(hockney_time_us("RING", 32, b), 1),
                "tree_us": round(hockney_time_us("TREE", 32, b), 1),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="64 MB Gradient AllReduce Time vs GPU Count (100 GB/s Fabric)",
        subtitle="Ring & Tree AllReduce remain O(1) bandwidth per GPU while Parameter Server scales as O(P)",
        x_labels=[f"P={r['gpus']}" for r in large_rows],
        series=[
            ("Parameter Server (us)", [float(r["ps_us"]) for r in large_rows]),
            ("Ring AllReduce (us)", [float(r["ring_us"]) for r in large_rows]),
            ("Tree Halving-Doubling (us)", [float(r["tree_us"]) for r in large_rows]),
        ],
        y_label="Completion Time (us)",
        out_path=charts_dir / "allreduce_bandwidth_scaling.svg",
    )

    grouped_bar_chart(
        title="Ring vs Tree AllReduce Latency by Message Size (P=32 GPUs)",
        subtitle="Tree needs 10 steps, Ring 62: about 6x faster at 256 KB, 1.2x at 64 MB; Ring never overtakes here",
        categories=[str(r["size_label"]) for r in crossover_rows],
        series=[
            ("Ring AllReduce (us)", [float(r["ring_us"]) for r in crossover_rows]),
            ("Tree AllReduce (us)", [float(r["tree_us"]) for r in crossover_rows]),
        ],
        y_label="Completion Time (us)",
        out_path=charts_dir / "allreduce_small_vs_large_msg.svg",
    )

    return {
        "numerical_check": {"ranks": 8, "steps": steps_8, "floats_sent_per_rank": floats_sent, "max_err": max_err},
        "large_64mb_scaling": large_rows,
        "p32_size_crossover": crossover_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
