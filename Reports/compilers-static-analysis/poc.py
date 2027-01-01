#!/usr/bin/env python3
"""Graduate Module 03: Compilers — SSA Construction & Abstract Interpretation (Interval Domain).

Implements two foundational graduate compiler analyses:
1. Control-Flow Graph (CFG) Dominator Tree & Dominance Frontier computation
   (Cooper-Harvey-Kennedy iterative algorithm) + minimal SSA Phi-node placement.
2. Abstract Interpretation over the Interval Lattice [lo, hi] with widening,
   statically proving buffer-access bounds safety vs. flagging integer underflow
   (directly connecting to kernel/verifier static safety proofs).
3. Optimization pass benchmark: Constant Propagation + Dead Code Elimination
   measuring instruction reduction on synthetic IR programs.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. Dominators, Dominance Frontiers & Minimal SSA Phi-Placement
# ---------------------------------------------------------------------------

def reachable_preds(entry: str, preds: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """Drop blocks that no path from the entry reaches, also where they are predecessors."""
    succs: Dict[str, List[str]] = {n: [] for n in preds}
    for n, ps in preds.items():
        for p in ps:
            succs[p].append(n)
    reached = {entry}
    worklist = [entry]
    while worklist:
        for s in succs[worklist.pop()]:
            if s not in reached:
                reached.add(s)
                worklist.append(s)
    return {n: [p for p in ps if p in reached] for n, ps in preds.items() if n in reached}


def compute_dominators(entry: str, preds: Dict[str, List[str]]) -> Dict[str, Set[str]]:
    """Dominator sets of every block that the entry reaches."""
    preds = reachable_preds(entry, preds)
    nodes = set(preds.keys())
    dom: Dict[str, Set[str]] = {n: set(nodes) for n in nodes}
    dom[entry] = {entry}
    changed = True
    while changed:
        changed = False
        for n in nodes:
            if n == entry:
                continue
            new_dom = set.intersection(*(dom[p] for p in preds[n])) | {n}
            if new_dom != dom[n]:
                dom[n] = new_dom
                changed = True
    return dom


def compute_idom(entry: str, dom: Dict[str, Set[str]]) -> Dict[str, str | None]:
    idom: Dict[str, str | None] = {entry: None}
    for n, dset in dom.items():
        if n == entry:
            continue
        strict = dset - {n}
        # idom is the strict dominator dominated by all other strict dominators
        for cand in strict:
            if strict <= dom[cand]:
                idom[n] = cand
                break
    return idom


def compute_dominance_frontiers(entry: str, preds: Dict[str, List[str]]) -> Dict[str, Set[str]]:
    dom = compute_dominators(entry, preds)
    idom = compute_idom(entry, dom)
    df: Dict[str, Set[str]] = {n: set() for n in preds}
    for b, ps in reachable_preds(entry, preds).items():
        # A back edge to the entry meets the program start there, so one predecessor is enough
        if len(ps) >= 2 or b == entry:
            for p in ps:
                runner: str | None = p
                while runner is not None and runner != idom[b]:
                    df[runner].add(b)
                    runner = idom[runner]
    return df


def place_phi_nodes(entry: str, preds: Dict[str, List[str]], def_blocks: Dict[str, Set[str]]) -> Dict[str, Set[str]]:
    """Iterated dominance frontier Phi-node placement per variable."""
    df = compute_dominance_frontiers(entry, preds)
    phis: Dict[str, Set[str]] = {var: set() for var in def_blocks}
    for var, blocks in def_blocks.items():
        worklist = list(blocks)
        visited: Set[str] = set()
        while worklist:
            n = worklist.pop()
            for y in df[n]:
                if y not in phis[var]:
                    phis[var].add(y)
                    if y not in visited:
                        visited.add(y)
                        worklist.append(y)
    return phis


# ---------------------------------------------------------------------------
# 2. Abstract Interpretation: Interval Domain [lo, hi]
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Interval:
    lo: float
    hi: float

    def join(self, other: "Interval") -> "Interval":
        return Interval(min(self.lo, other.lo), max(self.hi, other.hi))

    def add(self, other: "Interval") -> "Interval":
        return Interval(self.lo + other.lo, self.hi + other.hi)

    def sub(self, other: "Interval") -> "Interval":
        return Interval(self.lo - other.hi, self.hi - other.lo)

    def widen(self, next_iv: "Interval") -> "Interval":
        lo = -math.inf if next_iv.lo < self.lo else self.lo
        hi = math.inf if next_iv.hi > self.hi else self.hi
        return Interval(lo, hi)

    def is_within_bounds(self, min_v: int, max_v: int) -> bool:
        return self.lo >= min_v and self.hi <= max_v


def analyze_buffer_safety(idx_init: Interval, delta: Interval, buf_size: int) -> Tuple[bool, Interval]:
    """Check whether index = idx_init - delta stays within [0, buf_size - 1]."""
    res = idx_init.sub(delta)
    return res.is_within_bounds(0, buf_size - 1), res


# ---------------------------------------------------------------------------
# 3. IR Optimization Benchmark: Constant Folding + Dead Code Elimination
# ---------------------------------------------------------------------------

def optimize_ir(ops: List[Tuple[str, str, object, object]], live_out: Set[str]) -> Tuple[List[Tuple[str, str, object, object]], Dict[str, int]]:
    """Run Constant Propagation/Folding + Backward Dead Code Elimination."""
    consts: Dict[str, int] = {}
    folded: List[Tuple[str, str, object, object]] = []
    for op, dst, a, b in ops:
        va = consts[a] if isinstance(a, str) and a in consts else a
        vb = consts[b] if isinstance(b, str) and b in consts else b
        if op == "CONST":
            assert isinstance(va, int)
            consts[dst] = va
            folded.append(("CONST", dst, va, 0))
        elif op in ("ADD", "MUL") and isinstance(va, int) and isinstance(vb, int):
            val = va + vb if op == "ADD" else va * vb
            consts[dst] = val
            folded.append(("CONST", dst, val, 0))
        else:
            consts.pop(dst, None)
            folded.append((op, dst, va, vb))

    # Backward DCE
    live = set(live_out)
    kept: List[Tuple[str, str, object, object]] = []
    for insn in reversed(folded):
        op, dst, a, b = insn
        if dst in live:
            kept.append(insn)
            live.discard(dst)
            if isinstance(a, str):
                live.add(a)
            if isinstance(b, str):
                live.add(b)
    kept.reverse()
    return kept, {"before": len(ops), "after": len(kept), "removed": len(ops) - len(kept)}


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # SSA test on diamond + loop CFG
    preds = {
        "entry": [],
        "loop_hdr": ["entry", "latch"],
        "then": ["loop_hdr"],
        "else": ["loop_hdr"],
        "latch": ["then", "else"],
        "exit": ["loop_hdr"],
    }
    phis = place_phi_nodes("entry", preds, {"x": {"entry", "then", "else"}, "i": {"entry", "latch"}})

    # Interval domain check
    safe_ok, safe_iv = analyze_buffer_safety(Interval(16, 48), Interval(0, 16), buf_size=64)
    unsafe_ok, unsafe_iv = analyze_buffer_safety(Interval(16, 48), Interval(0, 64), buf_size=64)

    # IR optimization across 4 program scales
    scales = [20, 50, 100, 200]
    before_counts, after_counts = [], []
    for n in scales:
        ops: List[Tuple[str, str, object, object]] = [("CONST", "c0", 4, 0), ("CONST", "c1", 8, 0)]
        for i in range(n):
            if i % 3 == 0:
                ops.append(("ADD", f"t{i}", "c0", "c1"))
            elif i % 3 == 1:
                ops.append(("MUL", f"dead{i}", f"t{i-1}", "c1"))
            else:
                ops.append(("ADD", f"live{i}", f"t{i-2}", "arg0"))
        live_out = {f"live{i}" for i in range(2, n, 3)}
        _, stats = optimize_ir(ops, live_out)
        before_counts.append(float(stats["before"]))
        after_counts.append(float(stats["after"]))

    grouped_bar_chart(
        title="SSA Constant Folding + Dead Code Elimination (IR Instruction Count)",
        subtitle="Instruction count before vs. after optimization across synthetic IR program sizes",
        categories=[f"N={n}" for n in scales],
        series=[("Unoptimized IR", before_counts), ("After Fold + DCE", after_counts)],
        y_label="IR Instructions",
        out_path=out_dir / "ir_optimization_reduction.svg",
    )

    bar_chart(
        title="Interval Abstract Interpretation: Static Bounds Proof Width",
        subtitle="Comparing provably safe [0,48] vs. unsafe [-48,48] index ranges on a 64-byte buffer",
        labels=["Safe Lower", "Safe Upper", "Unsafe |Lower|", "Unsafe Upper"],
        values=[safe_iv.lo, safe_iv.hi, abs(unsafe_iv.lo), unsafe_iv.hi],
        y_label="Boundary Magnitude (bytes)",
        out_path=out_dir / "interval_abstract_bounds.svg",
        colors=["#34d399", "#34d399", "#f43f5e", "#f59e0b"],
    )

    return {
        "ssa_phi_blocks": {k: sorted(v) for k, v in phis.items()},
        "interval_safe_proof": {"safe": safe_ok, "interval": [safe_iv.lo, safe_iv.hi]},
        "interval_unsafe_proof": {"safe": unsafe_ok, "interval": [unsafe_iv.lo, unsafe_iv.hi]},
        "ir_reduction_pct_at_200": round((1.0 - after_counts[-1] / before_counts[-1]) * 100.0, 2),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
