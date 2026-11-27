#!/usr/bin/env python3
"""ZeRO (Zero Redundancy Optimizer) Stages 1/2/3 & Data-Parallel Memory Sharding.

Implements:
1. Working multi-GPU AdamW distributed training simulator across N_d = 4 GPUs
   for DDP (Baseline), ZeRO-1 (Optimizer State Sharding), ZeRO-2 (+ Gradient
   Sharding), and ZeRO-3 (+ Parameter Sharding), explicitly performing
   AllReduce / ReduceScatter / AllGather collectives and asserting exact
   numerical equivalence (< 1e-12 max weight diff) across all 4 modes!
2. Exact mixed-precision memory & communication volume model (FP16 params 2*Psi,
   FP16 grads 2*Psi, FP32 master params + Adam m, v = 12*Psi -> 16*Psi total)
   for a 7B-parameter LLM across N_d in {1, 4, 8, 16, 64} GPUs:
   - DDP:    16*Psi per GPU, 2*Psi comm volume
   - ZeRO-1: 4*Psi + 12*Psi/N_d per GPU, 2*Psi comm volume
   - ZeRO-2: 2*Psi + 14*Psi/N_d per GPU, 2*Psi comm volume
   - ZeRO-3: 16*Psi/N_d per GPU, 3*Psi comm volume (1.5x comm for linear sharding)
"""

from __future__ import annotations

import json
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class ShardedRankState:
    rank: int
    params: List[float]          # Full params (DDP/Z1/Z2) or local shard (Z3)
    master_shard: List[float]    # FP32 master copy (full for DDP, sharded for Z1/Z2/Z3)
    m_shard: List[float]         # Adam 1st moment
    v_shard: List[float]         # Adam 2nd moment


def _adamw_update(
    master: List[float],
    m: List[float],
    v: List[float],
    grads: Sequence[float],
    step: int,
    lr: float = 1e-2,
    beta1: float = 0.9,
    beta2: float = 0.999,
    wd: float = 0.01,
    eps: float = 1e-8,
) -> None:
    bc1 = 1.0 - beta1**step
    bc2 = 1.0 - beta2**step
    for i, g in enumerate(grads):
        m[i] = beta1 * m[i] + (1.0 - beta1) * g
        v[i] = beta2 * v[i] + (1.0 - beta2) * g * g
        m_hat = m[i] / bc1
        v_hat = v[i] / bc2
        master[i] = master[i] * (1.0 - lr * wd) - lr * m_hat / (math.sqrt(v_hat) + eps)


def simulate_distributed_adamw(
    stage: int,
    n_gpus: int = 4,
    n_params: int = 64,
    n_steps: int = 5,
    seed: int = 42,
) -> Tuple[List[float], int, int]:
    """Run n_steps of AdamW under stage in {0 (DDP), 1 (ZeRO-1), 2 (ZeRO-2), 3 (ZeRO-3)}.

    Returns (final_weights, peak_floats_per_gpu, total_comm_floats_per_step).
    """
    assert n_params % n_gpus == 0
    shard_sz = n_params // n_gpus
    rng = random.Random(seed)
    init_w = [rng.gauss(0.0, 0.5) for _ in range(n_params)]

    # Pre-generate deterministic per-step per-GPU local gradients (linear loss grad)
    step_grads: List[List[List[float]]] = [
        [[rng.gauss(0.0, 0.2) for _ in range(n_params)] for _ in range(n_gpus)]
        for _ in range(n_steps)
    ]

    ranks: List[ShardedRankState] = []
    for r in range(n_gpus):
        lo, hi = r * shard_sz, (r + 1) * shard_sz
        if stage == 0:
            ranks.append(ShardedRankState(r, list(init_w), list(init_w), [0.0] * n_params, [0.0] * n_params))
        elif stage in (1, 2):
            ranks.append(ShardedRankState(r, list(init_w), list(init_w[lo:hi]), [0.0] * shard_sz, [0.0] * shard_sz))
        else:  # ZeRO-3: even FP16 parameters are sharded!
            ranks.append(ShardedRankState(r, list(init_w[lo:hi]), list(init_w[lo:hi]), [0.0] * shard_sz, [0.0] * shard_sz))

    comm_floats_step = 0
    peak_floats_gpu = 0

    for step in range(1, n_steps + 1):
        local_grads = step_grads[step - 1]
        step_comm = 0

        if stage == 0:
            # DDP: AllReduce full gradients (2*Psi volume), every GPU runs full AdamW
            avg_g = [sum(local_grads[r][i] for r in range(n_gpus)) / n_gpus for i in range(n_params)]
            step_comm = 2 * n_params
            for st in ranks:
                _adamw_update(st.master_shard, st.m_shard, st.v_shard, avg_g, step)
                st.params = list(st.master_shard)
            # Peak per GPU: params + grads + master + m + v
            peak_floats_gpu = 5 * n_params

        elif stage == 1:
            # ZeRO-1: AllReduce/ReduceScatter grads -> each GPU updates ONLY its shard -> AllGather updated params
            avg_g = [sum(local_grads[r][i] for r in range(n_gpus)) / n_gpus for i in range(n_params)]
            step_comm = 2 * n_params  # ReduceScatter (Psi) + AllGather (Psi)
            updated_shards: List[List[float]] = []
            for r, st in enumerate(ranks):
                lo, hi = r * shard_sz, (r + 1) * shard_sz
                _adamw_update(st.master_shard, st.m_shard, st.v_shard, avg_g[lo:hi], step)
                updated_shards.append(list(st.master_shard))
            full_w = [w for sh in updated_shards for w in sh]
            for st in ranks:
                st.params = list(full_w)
            peak_floats_gpu = 2 * n_params + 3 * shard_sz

        elif stage == 2:
            # ZeRO-2: ReduceScatter grads (each GPU keeps ONLY its grad shard) -> update shard -> AllGather params
            step_comm = 2 * n_params
            updated_shards = []
            for r, st in enumerate(ranks):
                lo, hi = r * shard_sz, (r + 1) * shard_sz
                g_shard = [sum(local_grads[g][i] for g in range(n_gpus)) / n_gpus for i in range(lo, hi)]
                _adamw_update(st.master_shard, st.m_shard, st.v_shard, g_shard, step)
                updated_shards.append(list(st.master_shard))
            full_w = [w for sh in updated_shards for w in sh]
            for st in ranks:
                st.params = list(full_w)
            peak_floats_gpu = n_params + 4 * shard_sz

        else:
            # ZeRO-3: AllGather params on-the-fly in fwd (Psi) + bwd (Psi) + ReduceScatter grads (Psi) = 3*Psi
            step_comm = 3 * n_params
            for r, st in enumerate(ranks):
                lo, hi = r * shard_sz, (r + 1) * shard_sz
                g_shard = [sum(local_grads[g][i] for g in range(n_gpus)) / n_gpus for i in range(lo, hi)]
                _adamw_update(st.master_shard, st.m_shard, st.v_shard, g_shard, step)
                st.params = list(st.master_shard)
            peak_floats_gpu = 5 * shard_sz

        comm_floats_step = step_comm

    final_w = ranks[0].params if stage < 3 else [w for st in ranks for w in st.params]
    return final_w, peak_floats_gpu, comm_floats_step


def memory_model_7b(n_gpus: int, psi_billions: float = 7.0) -> Dict[str, float]:
    """Exact mixed-precision per-GPU memory in GiB for a 7B-parameter model (16 bytes/param total)."""
    # 1B params * 1 byte = 1e9 / 2^30 GiB = 0.93132 GiB
    gib_per_byte_per_param = (psi_billions * 1e9) / (1024**3)
    ddp = 16.0 * gib_per_byte_per_param
    z1 = (4.0 + 12.0 / n_gpus) * gib_per_byte_per_param
    z2 = (2.0 + 14.0 / n_gpus) * gib_per_byte_per_param
    z3 = (16.0 / n_gpus) * gib_per_byte_per_param
    return {
        "n_gpus": n_gpus,
        "ddp_gib": round(ddp, 2),
        "zero1_gib": round(z1, 2),
        "zero2_gib": round(z2, 2),
        "zero3_gib": round(z3, 2),
        "zero3_reduction_x": float(n_gpus),
    }


def run_benchmarks() -> Dict[str, object]:
    # 1. Verify exact numerical equivalence across DDP, ZeRO-1, ZeRO-2, ZeRO-3 on N_d=4 GPUs
    w0, mem0, comm0 = simulate_distributed_adamw(0, n_gpus=4, n_params=64, n_steps=5)
    w1, mem1, comm1 = simulate_distributed_adamw(1, n_gpus=4, n_params=64, n_steps=5)
    w2, mem2, comm2 = simulate_distributed_adamw(2, n_gpus=4, n_params=64, n_steps=5)
    w3, mem3, comm3 = simulate_distributed_adamw(3, n_gpus=4, n_params=64, n_steps=5)

    max_diff = max(
        max(abs(a - b) for a, b in zip(w0, w1)),
        max(abs(a - b) for a, b in zip(w0, w2)),
        max(abs(a - b) for a, b in zip(w0, w3)),
    )
    assert max_diff < 1e-12

    # 2. 7B LLM per-GPU memory scaling across N_d in {1, 4, 8, 16, 64}
    mem_rows = [memory_model_7b(nd, psi_billions=7.0) for nd in (1, 4, 8, 16, 64)]

    stage_summary = [
        {"stage": "DDP", "sim_peak_floats": mem0, "comm_volume_psi": 2.0, "gpu8_7b_gib": mem_rows[2]["ddp_gib"]},
        {"stage": "ZeRO-1", "sim_peak_floats": mem1, "comm_volume_psi": 2.0, "gpu8_7b_gib": mem_rows[2]["zero1_gib"]},
        {"stage": "ZeRO-2", "sim_peak_floats": mem2, "comm_volume_psi": 2.0, "gpu8_7b_gib": mem_rows[2]["zero2_gib"]},
        {"stage": "ZeRO-3", "sim_peak_floats": mem3, "comm_volume_psi": 3.0, "gpu8_7b_gib": mem_rows[2]["zero3_gib"]},
    ]

    return {
        "max_weight_diff": max_diff,
        "mem_rows_7b": mem_rows,
        "stage_summary": stage_summary,
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    line_chart(
        title="7B LLM Mixed-Precision Per-GPU Memory (GiB): DDP vs. ZeRO-1/2/3",
        subtitle="ZeRO-3 shards optimizer, gradients, and parameters linearly as 16*Psi / N_d",
        x_labels=[f"{r['n_gpus']} GPUs" for r in res["mem_rows_7b"]],
        series=[
            ("DDP (GiB)", [r["ddp_gib"] for r in res["mem_rows_7b"]]),
            ("ZeRO-1 (GiB)", [r["zero1_gib"] for r in res["mem_rows_7b"]]),
            ("ZeRO-2 (GiB)", [r["zero2_gib"] for r in res["mem_rows_7b"]]),
            ("ZeRO-3 (GiB)", [r["zero3_gib"] for r in res["mem_rows_7b"]]),
        ],
        y_label="Per-GPU Memory (GiB)",
        out_path=out_dir / "zero_memory_scaling_7b.svg",
    )

    grouped_bar_chart(
        title="ZeRO Memory-Communication Tradeoff (7B Model on 8 GPUs)",
        subtitle="ZeRO-1/2 keep 2*Psi comm volume; ZeRO-3 trades 1.5x comm (3*Psi) for 8x memory reduction",
        categories=[r["stage"] for r in res["stage_summary"]],
        series=[
            ("Per-GPU Mem (GiB)", [r["gpu8_7b_gib"] for r in res["stage_summary"]]),
            ("Comm Volume (x10 Psi)", [r["comm_volume_psi"] * 10.0 for r in res["stage_summary"]]),
        ],
        y_label="GiB / Scaled Comm",
        out_path=out_dir / "zero_comm_tradeoff.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
