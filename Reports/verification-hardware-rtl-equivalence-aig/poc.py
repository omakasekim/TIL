#!/usr/bin/env python3
"""Hardware RTL Formal Equivalence Checking via AIG Miter & DPLL SAT Solver.

Implements from scratch using only Python's standard library:
1. And-Inverter Graph (AIG) manager with structural hashing (strash),
   constant propagation, and complement-bit edges (odd literal = negated).
2. Two structurally distinct RTL gate-level arithmetic architectures:
   - Ripple-Carry Adder (RCA): sequential carry chain O(w) depth.
   - Carry-Lookahead Adder (CLA): parallel generate/propagate prefix tree.
3. Combinational Equivalence Checking (CEC) via Miter AIG construction
   (OR of XORs across all w+1 output bits), Tseitin CNF encoding, and a
   genuine DPLL SAT solver with unit propagation:
   - UNSAT proves 100% equivalence across all 2^(2w) input combinations.
   - SAT on a bug-injected CLA immediately produces a concrete counterexample.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

# Literal convention: 0 = CONST_0, 1 = CONST_1; even 2*v = var v, odd 2*v+1 = NOT(var v)


class AIGManager:
    """And-Inverter Graph with structural hashing (strash) and constant propagation."""

    def __init__(self) -> None:
        self.next_var = 1
        self.and_nodes: Dict[int, Tuple[int, int]] = {}  # var_id -> (lit_a, lit_b)
        self.strash: Dict[Tuple[int, int], int] = {}     # canonical (a, b) -> even lit
        self.raw_and_requests = 0
        self.strash_hits = 0

    def const0(self) -> int:
        return 0

    def const1(self) -> int:
        return 1

    def new_var(self) -> int:
        v = self.next_var
        self.next_var += 1
        return 2 * v

    def neg(self, lit: int) -> int:
        return lit ^ 1

    def mk_and(self, a: int, b: int) -> int:
        self.raw_and_requests += 1
        if a == 0 or b == 0:
            self.strash_hits += 1
            return 0
        if a == 1:
            self.strash_hits += 1
            return b
        if b == 1:
            self.strash_hits += 1
            return a
        if a == b:
            self.strash_hits += 1
            return a
        if a == (b ^ 1):
            self.strash_hits += 1
            return 0
        key = (a, b) if a < b else (b, a)
        if key in self.strash:
            self.strash_hits += 1
            return self.strash[key]
        v = self.next_var
        self.next_var += 1
        lit = 2 * v
        self.and_nodes[v] = key
        self.strash[key] = lit
        return lit

    def mk_or(self, a: int, b: int) -> int:
        return self.neg(self.mk_and(self.neg(a), self.neg(b)))

    def mk_xor(self, a: int, b: int) -> int:
        return self.mk_or(self.mk_and(a, self.neg(b)), self.mk_and(self.neg(a), b))

    def cone_of_influence(self, target_lit: int) -> Set[int]:
        """Return the AND nodes that `target_lit` depends on."""
        cone: Set[int] = set()
        stack = [target_lit >> 1]
        while stack:
            v = stack.pop()
            if v in self.and_nodes and v not in cone:
                cone.add(v)
                la, lb = self.and_nodes[v]
                stack.extend((la >> 1, lb >> 1))
        return cone

    def to_tseitin_cnf(self, target_lit: int) -> Tuple[int, List[List[int]]]:
        """Convert AIG cone of `target_lit` into Tseitin CNF clauses (1-indexed DIMACS ints)."""
        clauses: List[List[int]] = []

        def to_dimacs(lit: int) -> int:
            v = lit >> 1
            return -(v + 1) if (lit & 1) else (v + 1)

        # Fix const0 (var 0 -> dimacs 1) to False: [-1]
        clauses.append([-1])
        cone = self.cone_of_influence(target_lit)
        for v, (la, lb) in self.and_nodes.items():
            if v not in cone:
                continue
            c_v = v + 1
            a_d = to_dimacs(la)
            b_d = to_dimacs(lb)
            # v <-> (a AND b): (~v | a), (~v | b), (v | ~a | ~b)
            clauses.append([-c_v, a_d])
            clauses.append([-c_v, b_d])
            clauses.append([c_v, -a_d, -b_d])
        clauses.append([to_dimacs(target_lit)])
        return self.next_var, clauses


# --- DPLL SAT Solver with Unit Propagation ---


def dpll_solve(clauses: List[List[int]], assignment: Dict[int, bool]) -> Optional[Dict[int, bool]]:
    # Unit propagation loop
    assign = dict(assignment)
    changed = True
    while changed:
        changed = False
        for cl in clauses:
            sat = False
            unassigned: List[int] = []
            for lit in cl:
                var = abs(lit)
                if var in assign:
                    if assign[var] == (lit > 0):
                        sat = True
                        break
                else:
                    unassigned.append(lit)
            if sat:
                continue
            if not unassigned:
                return None  # Conflict
            if len(unassigned) == 1:
                u = unassigned[0]
                assign[abs(u)] = u > 0
                changed = True

    # Find first unsatisfied clause and branch on an unassigned variable
    for cl in clauses:
        sat = False
        unassigned_var: Optional[int] = None
        for lit in cl:
            var = abs(lit)
            if var in assign:
                if assign[var] == (lit > 0):
                    sat = True
                    break
            elif unassigned_var is None:
                unassigned_var = var
        if not sat:
            assert unassigned_var is not None
            for val in (True, False):
                assign[unassigned_var] = val
                res = dpll_solve(clauses, assign)
                if res is not None:
                    return res
            del assign[unassigned_var]
            return None
    return assign


# --- RTL Architectures: Ripple-Carry Adder vs. Carry-Lookahead Adder ---


def build_rca(aig: AIGManager, a: List[int], b: List[int]) -> List[int]:
    """w-bit Ripple-Carry Adder returning w+1 sum+cout bits."""
    c = aig.const0()
    out: List[int] = []
    for ai, bi in zip(a, b):
        p = aig.mk_xor(ai, bi)
        s = aig.mk_xor(p, c)
        c_next = aig.mk_or(aig.mk_and(ai, bi), aig.mk_and(p, c))
        out.append(s)
        c = c_next
    out.append(c)
    return out


def build_cla(aig: AIGManager, a: List[int], b: List[int], inject_bug: bool = False) -> List[int]:
    """w-bit Carry-Lookahead Adder (parallel generate/propagate carry tree)."""
    w = len(a)
    g = [aig.mk_and(a[i], b[i]) for i in range(w)]
    p = [aig.mk_xor(a[i], b[i]) for i in range(w)]
    carries = [aig.const0()]
    for i in range(w):
        # c_{i+1} = g_i | (p_i & g_{i-1}) | (p_i & p_{i-1} & g_{i-2}) | ...
        # Subtle RTL bug when injected: the carry-out loses the generate term g_i of the MSB
        ci_next = aig.const0() if inject_bug and i == w - 1 else g[i]
        prod_p = p[i]
        for j in range(i - 1, -1, -1):
            term = aig.mk_and(prod_p, g[j])
            ci_next = aig.mk_or(ci_next, term)
            prod_p = aig.mk_and(prod_p, p[j])
        carries.append(ci_next)

    out = [aig.mk_xor(p[i], carries[i]) for i in range(w)]
    out.append(carries[w])
    return out


def check_rtl_equivalence(width: int, inject_bug: bool = False) -> Dict[str, object]:
    t0 = time.perf_counter()
    aig = AIGManager()
    a_bits = [aig.new_var() for _ in range(width)]
    b_bits = [aig.new_var() for _ in range(width)]

    rca_out = build_rca(aig, a_bits, b_bits)
    cla_out = build_cla(aig, a_bits, b_bits, inject_bug=inject_bug)

    miter = aig.const0()
    for r_bit, c_bit in zip(rca_out, cla_out):
        miter = aig.mk_or(miter, aig.mk_xor(r_bit, c_bit))

    _, clauses = aig.to_tseitin_cnf(miter)
    model = dpll_solve(clauses, {})
    sat_ms = (time.perf_counter() - t0) * 1000.0

    counterexample: Optional[Tuple[int, int]] = None
    if model is not None:
        a_val = sum((1 << i) for i, lit in enumerate(a_bits) if model.get((lit >> 1) + 1, False))
        b_val = sum((1 << i) for i, lit in enumerate(b_bits) if model.get((lit >> 1) + 1, False))
        counterexample = (a_val, b_val)

    return {
        "width": width,
        "input_space": 1 << (2 * width),
        "aig_nodes": len(aig.and_nodes),
        "raw_and_ops": aig.raw_and_requests,
        "strash_hits": aig.strash_hits,
        "cnf_clauses": len(clauses),
        "equivalent": model is None,
        "counterexample": counterexample,
        "sat_ms": round(sat_ms, 3),
    }


def run_benchmarks() -> Dict[str, object]:
    widths = [2, 3, 4, 5, 6]
    rows: List[Dict[str, object]] = []
    for w in widths:
        res = check_rtl_equivalence(w, inject_bug=False)
        assert res["equivalent"] is True
        rows.append(res)

    bug_res = check_rtl_equivalence(4, inject_bug=True)
    assert bug_res["equivalent"] is False and bug_res["counterexample"] is not None

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="AIG Structural Hashing (strash): Raw AND Ops vs. Unique AIG Nodes",
        subtitle="RCA vs. CLA miter construction across 2-bit to 6-bit datapaths",
        categories=[f"{r['width']}-bit" for r in rows],
        series=[
            ("Raw AND Requests", [float(r["raw_and_ops"]) for r in rows]),
            ("Unique AIG Nodes", [float(r["aig_nodes"]) for r in rows]),
        ],
        y_label="Node Count",
        out_path=charts_dir / "aig_strash_compression.svg",
    )

    line_chart(
        title="Formal Equivalence Proof Latency (AIG Miter + DPLL SAT)",
        subtitle="Proving RCA == CLA across all 2^(2w) inputs (UNSAT = formal equivalence)",
        x_labels=[f"{r['width']}-bit" for r in rows],
        series=[("Miter SAT Proof (ms)", [float(r["sat_ms"]) for r in rows])],
        y_label="Time (ms)",
        out_path=charts_dir / "aig_cec_latency.svg",
    )

    return {"cec_benchmarks": rows, "bug_injection_4bit": bug_res}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
