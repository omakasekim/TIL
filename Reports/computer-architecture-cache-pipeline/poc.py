#!/usr/bin/env python3
"""Year 3-4 Module 02: Computer Architecture — Pipeline Forwarding, Branch Prediction & Cache Associativity.

Implements:
1. 5-Stage Pipelined CPU Hazard Analyzer: RAW data hazard cycles without
   forwarding vs. with EX/MEM & MEM/WB forwarding (load-use stall only).
2. Branch Predictors: Static Not-Taken vs. 2-Bit Saturating Counter vs. GShare
   (Global Branch History XOR PC) on correlated + nested-loop branch traces.
3. Set-Associative Cache Simulator (Direct-Mapped 1-Way vs. 2-Way vs. 4-Way vs. 8-Way LRU)
   on power-of-2 strided memory access patterns exposing conflict misses.
"""

from __future__ import annotations

import json
import sys
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. 5-Stage Pipeline RAW Hazard & Forwarding Cycle Model
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Insn:
    op: str  # "ADD", "LOAD", "STORE"
    rd: int | None
    rs1: int | None
    rs2: int | None


def simulate_pipeline_cycles(program: List[Insn], forwarding: bool) -> Dict[str, float]:
    """Compute exact total cycles & stall bubbles on a 5-stage in-order pipeline."""
    stalls = 0
    prev1: Insn | None = None
    prev2: Insn | None = None

    for insn in program:
        srcs = {r for r in (insn.rs1, insn.rs2) if r is not None and r != 0}
        stall_here = 0
        if forwarding:
            # With EX/MEM & MEM/WB forwarding, only load-use hazard stalls 1 cycle
            if prev1 and prev1.op == "LOAD" and prev1.rd in srcs:
                stall_here = 1
        else:
            # Without forwarding, consumer waits until producer finishes WB
            if prev1 and prev1.rd in srcs:
                stall_here = 2
            elif prev2 and prev2.rd in srcs:
                stall_here = 1
        stalls += stall_here
        if stall_here >= 2:
            prev2 = None
            prev1 = insn
        elif stall_here == 1:
            prev2 = None
            prev1 = insn
        else:
            prev2 = prev1
            prev1 = insn

    total_cycles = len(program) + 4 + stalls
    cpi = round(total_cycles / len(program), 3)
    return {"total_cycles": float(total_cycles), "stalls": float(stalls), "cpi": cpi}


# ---------------------------------------------------------------------------
# 2. Branch Predictors: Static vs. 2-Bit Bimodal vs. GShare
# ---------------------------------------------------------------------------

def generate_correlated_branch_trace(rounds: int = 400) -> List[Tuple[int, bool]]:
    """Correlated trace: 3-iteration inner loop + alternating correlated branch."""
    trace: List[Tuple[int, bool]] = []
    for r in range(rounds):
        cond = (r % 2 == 0)
        trace.append((0x100, cond))
        # Correlated branch at 0x104 depends on 0x100
        trace.append((0x104, not cond))
        # Short loop of length 4 (T, T, T, N) at 0x108
        for i in range(4):
            trace.append((0x108, i < 3))
    return trace


def eval_branch_predictors(trace: List[Tuple[int, bool]]) -> Dict[str, float]:
    n = len(trace)
    static_hits = sum(1 for _, taken in trace if not taken)

    # 2-bit bimodal saturating counter table (256 entries)
    bimodal = [1] * 256
    bi_hits = 0
    for pc, taken in trace:
        idx = (pc >> 2) & 0xFF
        pred = bimodal[idx] >= 2
        if pred == taken:
            bi_hits += 1
        bimodal[idx] = min(3, bimodal[idx] + 1) if taken else max(0, bimodal[idx] - 1)

    # GShare (8-bit global history XOR PC)
    gshare = [1] * 256
    ghr = 0
    gs_hits = 0
    for pc, taken in trace:
        idx = ((pc >> 2) ^ ghr) & 0xFF
        pred = gshare[idx] >= 2
        if pred == taken:
            gs_hits += 1
        gshare[idx] = min(3, gshare[idx] + 1) if taken else max(0, gshare[idx] - 1)
        ghr = ((ghr << 1) | (1 if taken else 0)) & 0xFF

    return {
        "static_not_taken_pct": round(static_hits / n * 100.0, 2),
        "bimodal_2bit_pct": round(bi_hits / n * 100.0, 2),
        "gshare_pct": round(gs_hits / n * 100.0, 2),
    }


# ---------------------------------------------------------------------------
# 3. Set-Associative Cache Simulator (Conflict Miss Analysis)
# ---------------------------------------------------------------------------

def sim_cache(addrs: List[int], total_bytes: int = 16384, line_bytes: int = 64, ways: int = 1) -> Dict[str, float]:
    num_sets = (total_bytes // line_bytes) // ways
    sets: List[OrderedDict[int, None]] = [OrderedDict() for _ in range(num_sets)]
    hits = 0
    misses = 0
    for addr in addrs:
        line = addr // line_bytes
        s_idx = line % num_sets
        tag = line // num_sets
        bucket = sets[s_idx]
        if tag in bucket:
            hits += 1
            bucket.move_to_end(tag)
        else:
            misses += 1
            if len(bucket) >= ways:
                bucket.popitem(last=False)
            bucket[tag] = None
    return {
        "ways": float(ways),
        "hit_rate_pct": round(hits / len(addrs) * 100.0, 2),
        "misses": float(misses),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Pipeline workload: repeated LOAD + ALU dependency chain
    prog: List[Insn] = []
    for _ in range(50):
        prog.extend([
            Insn("LOAD", 1, 10, None),
            Insn("ADD", 2, 1, 3),
            Insn("ADD", 4, 2, 5),
            Insn("ADD", 6, 4, 1),
        ])
    p_no_fwd = simulate_pipeline_cycles(prog, forwarding=False)
    p_fwd = simulate_pipeline_cycles(prog, forwarding=True)

    bp = eval_branch_predictors(generate_correlated_branch_trace(400))

    # Strided 4-array access with 16 KiB stride -> severe conflict misses in 1-way & 2-way
    addrs = []
    for _ in range(40):
        for off in range(0, 4096, 64):
            for arr in range(4):
                addrs.append(arr * 16384 + off)
    cache_res = {f"{w}way": sim_cache(addrs, total_bytes=16384, line_bytes=64, ways=w) for w in (1, 2, 4, 8)}

    bar_chart(
        title="Branch Prediction Accuracy on Correlated + Loop Workload",
        subtitle="GShare exploits global branch correlation to surpass 2-bit bimodal and static prediction",
        labels=["Static Not-Taken", "2-Bit Bimodal", "GShare (8-bit GHR)"],
        values=[bp["static_not_taken_pct"], bp["bimodal_2bit_pct"], bp["gshare_pct"]],
        y_label="Prediction Accuracy (%)",
        out_path=out_dir / "branch_predictor_accuracy.svg",
        colors=["#f43f5e", "#f59e0b", "#34d399"],
    )

    bar_chart(
        title="16 KiB Cache Hit Rate vs. Associativity (Power-of-2 Strided Access)",
        subtitle="4-way and 8-way LRU eliminate thrashing conflict misses seen in direct-mapped/2-way caches",
        labels=["1-Way (Direct)", "2-Way LRU", "4-Way LRU", "8-Way LRU"],
        values=[cache_res["1way"]["hit_rate_pct"], cache_res["2way"]["hit_rate_pct"], cache_res["4way"]["hit_rate_pct"], cache_res["8way"]["hit_rate_pct"]],
        y_label="Cache Hit Rate (%)",
        out_path=out_dir / "cache_associativity_misses.svg",
        colors=["#f43f5e", "#f59e0b", "#38bdf8", "#34d399"],
    )

    return {
        "pipeline": {"no_forwarding": p_no_fwd, "with_forwarding": p_fwd},
        "branch_predictors": bp,
        "cache_associativity": cache_res,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
