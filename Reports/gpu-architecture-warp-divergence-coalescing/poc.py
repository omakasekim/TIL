#!/usr/bin/env python3
"""Year 4 Module 15: GPU Architecture — SIMT Warp Divergence & Global Memory Coalescing.

Implements:
1. 32-lane SIMT Warp Execution Simulator with active-lane bitmask and reconvergence
   stack, modeling serialized branch execution under control-flow divergence
   (uniform vs. half-warp vs. odd-even vs. multi-way switch divergence).
2. Global Memory Coalescing Unit (128-byte L1/L2 cache lines, 4-byte FP32 elements)
   counting distinct memory transactions per warp load/store for:
   - Coalesced SoA (stride = 1 -> 1 transaction, 100% bus utilization),
   - Unaligned offset (stride = 1, offset = 16 -> 2 transactions),
   - AoS struct-of-4-floats (stride = 4 -> 4 transactions),
   - Strided (stride = 8, 16, 32 -> up to 32 serialized transactions),
   - Random gather.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Callable, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

WARP_SIZE = 32
CACHE_LINE_BYTES = 128
ELEM_BYTES = 4


def simulate_warp_branch(
    branch_id_fn: Callable[[int], int],
    work_per_path: int = 10,
) -> Dict[str, float]:
    """Simulate SIMT warp execution across 32 lanes with path-serialized divergence."""
    path_masks: Dict[int, int] = {}
    for lane in range(WARP_SIZE):
        pid = branch_id_fn(lane)
        path_masks[pid] = path_masks.get(pid, 0) | (1 << lane)

    distinct_paths = len(path_masks)
    # Each taken path executes sequentially on the warp while non-matching lanes are masked off
    total_warp_cycles = distinct_paths * work_per_path
    useful_lane_ops = WARP_SIZE * work_per_path
    total_lane_slots = total_warp_cycles * WARP_SIZE
    efficiency_pct = (useful_lane_ops / total_lane_slots) * 100.0

    return {
        "distinct_paths": float(distinct_paths),
        "warp_cycles": float(total_warp_cycles),
        "lane_efficiency_pct": round(efficiency_pct, 2),
    }


def simulate_memory_coalescing(addresses: List[int]) -> Dict[str, float]:
    """Count 128-byte cache-line transactions required to satisfy a 32-lane warp load."""
    assert len(addresses) == WARP_SIZE
    cache_lines = {addr // CACHE_LINE_BYTES for addr in addresses}
    txns = len(cache_lines)
    requested_bytes = WARP_SIZE * ELEM_BYTES  # 128 bytes ideal
    fetched_bytes = txns * CACHE_LINE_BYTES
    bus_util_pct = (requested_bytes / fetched_bytes) * 100.0
    return {
        "transactions": float(txns),
        "fetched_bytes": float(fetched_bytes),
        "bus_utilization_pct": round(bus_util_pct, 2),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Warp Divergence Scenarios
    div_cases = [
        ("Uniform (1 path)", lambda lane: 0),
        ("2-Way Branch (lane<16)", lambda lane: 0 if lane < 16 else 1),
        ("Odd/Even (lane%2)", lambda lane: lane % 2),
        ("4-Way Switch (lane%4)", lambda lane: lane % 4),
        ("8-Way Switch (lane%8)", lambda lane: lane % 8),
    ]
    div_results: Dict[str, Dict[str, float]] = {}
    for name, fn in div_cases:
        div_results[name] = simulate_warp_branch(fn, work_per_path=10)

    bar_chart(
        title="SIMT Warp Execution Efficiency Under Control-Flow Divergence",
        subtitle="32-lane warp: divergent branches serialize on the same SM, slashing active lane utilization",
        labels=[c[0] for c in div_cases],
        values=[div_results[c[0]]["lane_efficiency_pct"] for c in div_cases],
        y_label="Active Lane Efficiency (%)",
        out_path=out_dir / "warp_divergence_efficiency.svg",
        colors=["#34d399", "#38bdf8", "#38bdf8", "#f59e0b", "#f43f5e"],
    )

    # 2. Memory Coalescing Scenarios
    rng = random.Random(42)
    mem_cases = [
        ("SoA Stride-1", [lane * 4 for lane in range(WARP_SIZE)]),
        ("Unaligned (+16B)", [16 + lane * 4 for lane in range(WARP_SIZE)]),
        ("AoS Stride-4", [lane * 16 for lane in range(WARP_SIZE)]),
        ("Stride-8", [lane * 32 for lane in range(WARP_SIZE)]),
        ("Stride-32", [lane * 128 for lane in range(WARP_SIZE)]),
        ("Random Gather", [rng.randrange(0, 65536, 4) for _ in range(WARP_SIZE)]),
    ]
    mem_results: Dict[str, Dict[str, float]] = {}
    for name, addrs in mem_cases:
        mem_results[name] = simulate_memory_coalescing(addrs)

    grouped_bar_chart(
        title="Global Memory Coalescing: 128B Transactions & Bus Utilization",
        subtitle="SoA stride-1 hits 1 transaction (100% bus efficiency); stride-32/random causes 32x amplification",
        categories=[c[0] for c in mem_cases],
        series=[
            ("128B Cache-Line Txns", [mem_results[c[0]]["transactions"] for c in mem_cases]),
            ("Bus Utilization (%)", [mem_results[c[0]]["bus_utilization_pct"] for c in mem_cases]),
        ],
        y_label="Transactions / Utilization (%)",
        out_path=out_dir / "memory_coalescing_efficiency.svg",
    )

    return {"warp_divergence": div_results, "memory_coalescing": mem_results}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
