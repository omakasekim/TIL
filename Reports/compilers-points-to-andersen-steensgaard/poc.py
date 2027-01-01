#!/usr/bin/env python3
"""Masters-Y1 Module 10: Points-To Analysis — Andersen's vs. Steensgaard's Algorithm.

Implements both canonical flow-insensitive pointer analyses over a pointer IR:
- `ALLOC(p, obj)`: p = &obj
- `COPY(p, q)`:    p = q
- `LOAD(p, q)`:    p = *q
- `STORE(p, q)`:   *p = q

Compares:
1. Andersen's Inclusion-Based Analysis (directed subset constraints `pts(q) ⊆ pts(p)`,
   worklist fixed-point solver, higher precision, O(N^3) worst-case).
2. Steensgaard's Unification-Based Analysis (bidirectional union-find equivalence
   classes, almost-linear O(N alpha(N)) time, coarser precision).
"""

from __future__ import annotations

import json
import random
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass(frozen=True)
class Stmt:
    kind: str  # "ALLOC" | "COPY" | "LOAD" | "STORE"
    lhs: str
    rhs: str


# ---------------------------------------------------------------------------
# 1. Andersen's Inclusion-Based Points-To Analysis
# ---------------------------------------------------------------------------

def solve_andersen(stmts: List[Stmt]) -> Tuple[Dict[str, Set[str]], int]:
    """Worklist fixed-point solver for Andersen subset constraints."""
    pts: Dict[str, Set[str]] = {}
    # Dicts keep insertion order, so the operation count is the same on every run
    copy_edges: Dict[str, Dict[str, None]] = {}
    loads: Dict[str, List[str]] = {}   # q -> [p] for p = *q
    stores: Dict[str, List[str]] = {}  # p -> [q] for *p = q
    worklist: deque[str] = deque()
    in_worklist: Set[str] = set()
    ops = 0

    def ensure(v: str) -> None:
        pts.setdefault(v, set())
        copy_edges.setdefault(v, {})

    def enqueue(v: str) -> None:
        if v not in in_worklist:
            in_worklist.add(v)
            worklist.append(v)

    for st in stmts:
        ensure(st.lhs)
        if st.kind == "ALLOC":
            if st.rhs not in pts[st.lhs]:
                pts[st.lhs].add(st.rhs)
                enqueue(st.lhs)
            ops += 1
        elif st.kind == "COPY":
            ensure(st.rhs)
            copy_edges[st.rhs][st.lhs] = None
            enqueue(st.rhs)
            ops += 1
        elif st.kind == "LOAD":
            ensure(st.rhs)
            loads.setdefault(st.rhs, []).append(st.lhs)
            enqueue(st.rhs)
            ops += 1
        elif st.kind == "STORE":
            ensure(st.rhs)
            stores.setdefault(st.lhs, []).append(st.rhs)
            enqueue(st.lhs)
            ops += 1

    while worklist:
        v = worklist.popleft()
        in_worklist.discard(v)
        v_pts = sorted(pts[v])

        # Complex constraints: *v = q  =>  for each o in pts(v): add edge q -> o
        for q in stores.get(v, ()):
            for o in v_pts:
                ensure(o)
                ops += 1
                if o not in copy_edges[q]:
                    copy_edges[q][o] = None
                    enqueue(q)

        # Complex constraints: p = *v  =>  for each o in pts(v): add edge o -> p
        for p in loads.get(v, ()):
            for o in v_pts:
                ensure(o)
                ops += 1
                if p not in copy_edges[o]:
                    copy_edges[o][p] = None
                    enqueue(o)

        # Simple copy propagation: v -> dst
        for dst in copy_edges.get(v, ()):
            ops += 1
            before = len(pts[dst])
            pts[dst].update(v_pts)
            if len(pts[dst]) > before:
                enqueue(dst)

    return pts, ops


# ---------------------------------------------------------------------------
# 2. Steensgaard's Unification-Based Points-To Analysis
# ---------------------------------------------------------------------------

class SteensgaardSolver:
    """Almost-linear O(N alpha(N)) unification-based pointer analysis."""

    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}
        self.points_to: Dict[str, Optional[str]] = {}
        self.objs: Dict[str, Set[str]] = {}
        self.ops = 0

    def _ensure(self, x: str) -> str:
        if x not in self.parent:
            self.parent[x] = x
            self.points_to[x] = None
            self.objs[x] = set()
        return self.find(x)

    def find(self, x: str) -> str:
        self.ops += 1
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        curr = x
        while self.parent[curr] != root:
            nxt = self.parent[curr]
            self.parent[curr] = root
            curr = nxt
        return root

    def join(self, a: str, b: str) -> str:
        ra, rb = self._ensure(a), self._ensure(b)
        if ra == rb:
            return ra
        self.ops += 1
        pa, pb = self.points_to[ra], self.points_to[rb]
        self.parent[rb] = ra
        self.objs[ra] |= self.objs[rb]
        if pa is not None and pb is not None:
            self.points_to[ra] = self.join(pa, pb)
        else:
            self.points_to[ra] = pa if pa is not None else pb
        return ra

    def target_of(self, v: str) -> str:
        rv = self._ensure(v)
        t = self.points_to[rv]
        if t is None:
            t = f"__slot_{rv}"
            self._ensure(t)
            self.points_to[rv] = t
        return self.find(t)

    def solve(self, stmts: List[Stmt]) -> Tuple[Dict[str, Set[str]], int]:
        vars_seen: Set[str] = set()
        for st in stmts:
            vars_seen.add(st.lhs)
            if st.kind != "ALLOC":
                vars_seen.add(st.rhs)

            if st.kind == "ALLOC":
                tgt = self.target_of(st.lhs)
                obj_rep = self._ensure(st.rhs)
                self.objs[obj_rep].add(st.rhs)
                self.join(tgt, obj_rep)
            elif st.kind == "COPY":
                self.join(self.target_of(st.lhs), self.target_of(st.rhs))
            elif st.kind == "LOAD":
                rhs_tgt = self.target_of(st.rhs)
                self.join(self.target_of(st.lhs), self.target_of(rhs_tgt))
            elif st.kind == "STORE":
                lhs_tgt = self.target_of(st.lhs)
                self.join(self.target_of(lhs_tgt), self.target_of(st.rhs))

        result: Dict[str, Set[str]] = {}
        for v in sorted(vars_seen):
            rv = self._ensure(v)
            t = self.points_to[rv]
            result[v] = set(self.objs[self.find(t)]) if t is not None else set()
        return result, self.ops


def generate_pointer_program(num_vars: int, seed: int = 42) -> List[Stmt]:
    """Generate a realistic pointer IR with hub variables (e.g., utility functions)."""
    rng = random.Random(seed)
    stmts: List[Stmt] = []
    # Give half the variables fresh allocations
    for i in range(num_vars // 2):
        stmts.append(Stmt("ALLOC", f"v{i}", f"o{i}"))
    # Directional copies + fan-in/fan-out hubs that highlight Steensgaard merging
    for i in range(num_vars // 2, num_vars):
        src1 = f"v{rng.randrange(num_vars // 2)}"
        src2 = f"v{rng.randrange(num_vars // 2)}"
        stmts.append(Stmt("COPY", f"v{i}", src1))
        if i % 3 == 0:
            stmts.append(Stmt("COPY", f"v{i}", src2))
    # Add indirect stores and loads
    for i in range(num_vars // 4):
        p = f"v{rng.randrange(num_vars)}"
        q = f"v{rng.randrange(num_vars)}"
        r = f"v{rng.randrange(num_vars)}"
        stmts.append(Stmt("STORE", p, q))
        stmts.append(Stmt("LOAD", r, p))
    return stmts


def avg_pts_size(pts: Dict[str, Set[str]], var_prefix: str = "v") -> float:
    vals = [len(s) for k, s in pts.items() if k.startswith(var_prefix)]
    return round(sum(vals) / max(1, len(vals)), 2)


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    sizes = [20, 40, 80, 120]
    and_pts, ste_pts = [], []
    and_ops, ste_ops = [], []
    table: Dict[str, Dict[str, float]] = {}

    for n in sizes:
        prog = generate_pointer_program(n, seed=100 + n)
        a_res, a_op = solve_andersen(prog)
        s_res, s_op = SteensgaardSolver().solve(prog)

        a_avg = avg_pts_size(a_res)
        s_avg = avg_pts_size(s_res)
        and_pts.append(a_avg)
        ste_pts.append(s_avg)
        and_ops.append(float(a_op))
        ste_ops.append(float(s_op))
        table[f"{n}_vars"] = {
            "andersen_avg_pts": a_avg,
            "steensgaard_avg_pts": s_avg,
            "andersen_ops": float(a_op),
            "steensgaard_ops": float(s_op),
        }

    grouped_bar_chart(
        title="Points-To Precision: Andersen (Inclusion) vs. Steensgaard (Unification)",
        subtitle="Average points-to set size per variable (lower = tighter precision, fewer false aliases)",
        categories=[f"{n} Vars" for n in sizes],
        series=[
            ("Andersen Avg |pts(v)|", and_pts),
            ("Steensgaard Avg |pts(v)|", ste_pts),
        ],
        y_label="Avg Points-To Set Size",
        out_path=out_dir / "points_to_precision.svg",
    )

    line_chart(
        title="Points-To Solver Work: Andersen Worklist vs. Steensgaard Union-Find",
        subtitle="Steensgaard scales almost linearly O(N alpha(N)); Andersen propagates directed subsets",
        x_labels=[f"{n} Vars" for n in sizes],
        series=[
            ("Andersen Ops", and_ops),
            ("Steensgaard Ops", ste_ops),
        ],
        y_label="Solver Operations",
        out_path=out_dir / "points_to_cost.svg",
    )

    return {"points_to_comparison": table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
