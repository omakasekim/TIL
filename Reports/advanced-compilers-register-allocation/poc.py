#!/usr/bin/env python3
"""Year 4 Module 01: Advanced Compilers — Graph Coloring vs. Linear Scan Register Allocation.

Implements:
1. Liveness analysis (backward dataflow IN/OUT sets) over a 3-address-code CFG
   with loop back-edges, constructing both an interference graph and live intervals.
2. Chaitin-Briggs graph coloring register allocator (simplify, potential spill,
   select, and actual spill detection).
3. Poletto-Sarkar Linear Scan register allocator (active-interval expiry and
   furthest-endpoint spill heuristic).
4. Benchmark comparing spill counts, coloring success, and allocation runtime
   across register counts K in {2, 4, 6, 8, 12}.
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class Instruction:
    idx: int
    op: str
    dst: str | None
    uses: Tuple[str, ...]
    succs: Tuple[int, ...] = ()


@dataclass
class LiveInterval:
    var: str
    start: int
    end: int
    weight: float = 1.0


@dataclass
class AllocResult:
    algorithm: str
    k_regs: int
    coloring: Dict[str, int]
    spilled: Set[str]
    spill_cost: float
    elapsed_us: float


def build_synthetic_ir(n_vars: int = 28, n_insts: int = 120, seed: int = 42) -> List[Instruction]:
    """Generate a deterministic 3-address IR program with nested loop regions."""
    rng = random.Random(seed)
    vars_pool = [f"v{i}" for i in range(n_vars)]
    insts: List[Instruction] = []

    # Initialize a subset of live-in variables
    for i in range(min(8, n_vars)):
        insts.append(Instruction(idx=i, op="CONST", dst=vars_pool[i], uses=()))

    for idx in range(len(insts), n_insts):
        # Create structured locality with occasional long-lived variables
        if idx % 15 == 0:
            dst = vars_pool[rng.randrange(0, min(10, n_vars))]
        else:
            window_start = max(0, (idx * n_vars) // n_insts - 5)
            window_end = min(n_vars, window_start + 10)
            dst = vars_pool[rng.randrange(window_start, window_end)]
        u1 = vars_pool[rng.randrange(0, min(n_vars, max(2, idx)))]
        u2 = vars_pool[rng.randrange(0, min(n_vars, max(2, idx)))]
        insts.append(Instruction(idx=idx, op="ADD", dst=dst, uses=(u1, u2)))

    # Wire sequential control flow plus two loop back-edges
    for i in range(len(insts)):
        succs: List[int] = []
        if i + 1 < len(insts):
            succs.append(i + 1)
        if i == 55:
            succs.append(25)
        elif i == 105:
            succs.append(70)
        insts[i].succs = tuple(succs)
    return insts


def compute_liveness(insts: List[Instruction]) -> Tuple[List[Set[str]], List[Set[str]]]:
    """Standard backward iterative dataflow analysis for live-in and live-out sets."""
    n = len(insts)
    live_in: List[Set[str]] = [set() for _ in range(n)]
    live_out: List[Set[str]] = [set() for _ in range(n)]

    changed = True
    while changed:
        changed = False
        for i in range(n - 1, -1, -1):
            new_out: Set[str] = set()
            for s in insts[i].succs:
                new_out |= live_in[s]
            defs = {insts[i].dst} if insts[i].dst is not None else set()
            uses = set(insts[i].uses)
            new_in = uses | (new_out - defs)
            if new_in != live_in[i] or new_out != live_out[i]:
                live_in[i] = new_in
                live_out[i] = new_out
                changed = True
    return live_in, live_out


def build_interference_graph(
    insts: List[Instruction],
    live_in: List[Set[str]],
    live_out: List[Set[str]],
) -> Tuple[Dict[str, Set[str]], Dict[str, float]]:
    """Construct undirected interference graph and spill-cost weights (loop-weighted)."""
    graph: Dict[str, Set[str]] = {}
    weights: Dict[str, float] = {}

    def ensure(v: str) -> None:
        if v not in graph:
            graph[v] = set()
            weights[v] = 0.0

    for inst in insts:
        loop_mult = 10.0 if (25 <= inst.idx <= 55 or 70 <= inst.idx <= 105) else 1.0
        if inst.dst is not None:
            ensure(inst.dst)
            weights[inst.dst] += loop_mult
        for u in inst.uses:
            ensure(u)
            weights[u] += loop_mult

    for i, inst in enumerate(insts):
        live = live_out[i]
        if inst.dst is not None:
            for other in live:
                if other != inst.dst:
                    graph[inst.dst].add(other)
                    graph[other].add(inst.dst)
        # Also ensure simultaneously live variables at entry interfere
        in_list = list(live_in[i])
        for a_idx in range(len(in_list)):
            a = in_list[a_idx]
            for b_idx in range(a_idx + 1, len(in_list)):
                b = in_list[b_idx]
                graph[a].add(b)
                graph[b].add(a)

    return graph, weights


def compute_live_intervals(
    insts: List[Instruction],
    live_in: List[Set[str]],
    live_out: List[Set[str]],
    weights: Dict[str, float],
) -> List[LiveInterval]:
    """Collapse liveness sets into conservative [start, end] live intervals."""
    starts: Dict[str, int] = {}
    ends: Dict[str, int] = {}
    for i, inst in enumerate(insts):
        active = set(live_in[i]) | set(live_out[i])
        if inst.dst is not None:
            active.add(inst.dst)
        for u in inst.uses:
            active.add(u)
        for v in active:
            if v not in starts:
                starts[v] = i
            ends[v] = i
    intervals = [
        LiveInterval(var=v, start=starts[v], end=ends[v], weight=weights.get(v, 1.0))
        for v in sorted(starts.keys())
    ]
    intervals.sort(key=lambda iv: (iv.start, iv.end, iv.var))
    return intervals


def chaitin_briggs_allocate(
    graph: Dict[str, Set[str]],
    weights: Dict[str, float],
    k_regs: int,
) -> AllocResult:
    """Chaitin-Briggs simplify/spill/select graph-coloring register allocator."""
    t0 = time.perf_counter()
    remaining: Dict[str, Set[str]] = {v: set(adj) for v, adj in graph.items()}
    stack: List[str] = []

    while remaining:
        # Simplify: find a node with degree < K
        low_nodes = sorted(v for v, adj in remaining.items() if len(adj) < k_regs)
        if low_nodes:
            chosen = low_nodes[0]
        else:
            # Potential spill: pick node minimizing weight / degree
            chosen = min(
                sorted(remaining.keys()),
                key=lambda v: weights.get(v, 1.0) / max(len(remaining[v]), 1),
            )
        stack.append(chosen)
        neighbors = remaining.pop(chosen)
        for nb in neighbors:
            remaining[nb].discard(chosen)

    coloring: Dict[str, int] = {}
    spilled: Set[str] = set()
    while stack:
        v = stack.pop()
        used_colors = {coloring[nb] for nb in graph[v] if nb in coloring}
        free_color = next((c for c in range(k_regs) if c not in used_colors), None)
        if free_color is not None:
            coloring[v] = free_color
        else:
            spilled.add(v)

    elapsed_us = (time.perf_counter() - t0) * 1e6
    spill_cost = sum(weights.get(v, 1.0) for v in spilled)
    return AllocResult(
        algorithm="chaitin_briggs",
        k_regs=k_regs,
        coloring=coloring,
        spilled=spilled,
        spill_cost=round(spill_cost, 2),
        elapsed_us=round(elapsed_us, 2),
    )


def linear_scan_allocate(
    intervals: List[LiveInterval],
    k_regs: int,
) -> AllocResult:
    """Poletto-Sarkar Linear Scan register allocator."""
    t0 = time.perf_counter()
    active: List[LiveInterval] = []
    free_regs: List[int] = list(range(k_regs))
    coloring: Dict[str, int] = {}
    spilled: Set[str] = set()
    iv_map = {iv.var: iv for iv in intervals}

    for iv in intervals:
        # Expire old intervals that end before current start
        still_active: List[LiveInterval] = []
        for a in active:
            if a.end < iv.start:
                free_regs.append(coloring[a.var])
            else:
                still_active.append(a)
        active = still_active
        free_regs.sort()

        if len(active) == k_regs:
            # Spill the interval with the furthest end point
            active.sort(key=lambda x: x.end)
            furthest = active[-1]
            if furthest.end > iv.end:
                reg = coloring.pop(furthest.var)
                spilled.add(furthest.var)
                coloring[iv.var] = reg
                active[-1] = iv
                active.sort(key=lambda x: x.end)
            else:
                spilled.add(iv.var)
        else:
            reg = free_regs.pop(0)
            coloring[iv.var] = reg
            active.append(iv)
            active.sort(key=lambda x: x.end)

    elapsed_us = (time.perf_counter() - t0) * 1e6
    spill_cost = sum(iv_map[v].weight for v in spilled)
    return AllocResult(
        algorithm="linear_scan",
        k_regs=k_regs,
        coloring=coloring,
        spilled=spilled,
        spill_cost=round(spill_cost, 2),
        elapsed_us=round(elapsed_us, 2),
    )


def verify_coloring(graph: Dict[str, Set[str]], coloring: Dict[str, int], k_regs: int) -> bool:
    """Verify no two interfering non-spilled variables share a physical register."""
    for v, reg in coloring.items():
        if not (0 <= reg < k_regs):
            return False
        for nb in graph[v]:
            if nb in coloring and coloring[nb] == reg:
                return False
    return True


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    insts = build_synthetic_ir(n_vars=28, n_insts=120, seed=42)
    live_in, live_out = compute_liveness(insts)
    graph, weights = build_interference_graph(insts, live_in, live_out)
    intervals = compute_live_intervals(insts, live_in, live_out, weights)

    k_values = [2, 4, 6, 8, 12]
    cb_spills: List[int] = []
    ls_spills: List[int] = []
    cb_costs: List[float] = []
    ls_costs: List[float] = []
    cb_times: List[float] = []
    ls_times: List[float] = []
    rows: List[Dict[str, object]] = []

    for k in k_values:
        cb = chaitin_briggs_allocate(graph, weights, k)
        ls = linear_scan_allocate(intervals, k)
        assert verify_coloring(graph, cb.coloring, k)
        cb_spills.append(len(cb.spilled))
        ls_spills.append(len(ls.spilled))
        cb_costs.append(cb.spill_cost)
        ls_costs.append(ls.spill_cost)
        cb_times.append(cb.elapsed_us)
        ls_times.append(ls.elapsed_us)
        rows.append(
            {
                "k_regs": k,
                "cb_spilled": len(cb.spilled),
                "ls_spilled": len(ls.spilled),
                "cb_spill_cost": cb.spill_cost,
                "ls_spill_cost": ls.spill_cost,
                "cb_us": cb.elapsed_us,
                "ls_us": ls.elapsed_us,
            }
        )

    grouped_bar_chart(
        title="Register Allocation Spills: Chaitin-Briggs vs. Linear Scan",
        subtitle="28 virtual registers, 120 3-address IR instructions with two loop back-edges",
        categories=[f"K={k}" for k in k_values],
        series=[
            ("Chaitin-Briggs Spills", [float(x) for x in cb_spills]),
            ("Linear Scan Spills", [float(x) for x in ls_spills]),
        ],
        y_label="Spilled Virtual Registers (lower is better)",
        out_path=out_dir / "register_spills_comparison.svg",
    )

    line_chart(
        title="Loop-Weighted Spill Cost vs. Available Physical Registers",
        subtitle="Chaitin-Briggs uses degree-weighted spill heuristics; Linear Scan optimizes compile speed",
        x_labels=[f"K={k}" for k in k_values],
        series=[
            ("Chaitin-Briggs Spill Cost", cb_costs),
            ("Linear Scan Spill Cost", ls_costs),
        ],
        y_label="Weighted Spill Cost (lower is better)",
        out_path=out_dir / "spill_cost_scaling.svg",
    )

    edges = sum(len(adj) for adj in graph.values()) // 2
    return {
        "n_vars": len(graph),
        "n_insts": len(insts),
        "interference_edges": edges,
        "results": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
