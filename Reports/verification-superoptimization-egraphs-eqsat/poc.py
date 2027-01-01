#!/usr/bin/env python3
"""PhD Year 2: Superoptimization via E-Graphs & Equality Saturation (egg-style).

Implements a complete E-Graph & Equality Saturation engine in pure Python:
- ENode(op, children), EClass union-find canonicalization, hashconsing, and
  worklist-based congruence closure (`rebuild()`)
- E-matching pattern engine supporting pattern variables and nested templates
- Algebraic & bitvector rewrite rules (strength reduction, shift cancellation,
  commutativity, associativity, identity elimination) applied simultaneously
  to eliminate compiler phase-ordering problems
- Optimal bottom-up AST extraction under a hardware latency cost model
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass(frozen=True)
class ENode:
    op: str
    children: Tuple[int, ...] = ()


@dataclass(frozen=True)
class Expr:
    op: str
    args: Tuple[Expr, ...] = ()

    def __str__(self) -> str:
        if not self.args:
            return self.op
        return f"({self.op} {' '.join(str(a) for a in self.args)})"


@dataclass(frozen=True)
class PatVar:
    name: str


@dataclass(frozen=True)
class PatApp:
    op: str
    args: Tuple[Pattern, ...] = ()


Pattern = Union[PatVar, PatApp]


@dataclass(frozen=True)
class RewriteRule:
    name: str
    lhs: Pattern
    rhs: Pattern


# Hardware latency cost model (cycles)
OP_COST: Dict[str, int] = {
    "div": 14,
    "mul": 4,
    "add": 1,
    "sub": 1,
    "shl": 1,
    "shr": 1,
}


def expr_cost(e: Expr) -> int:
    return OP_COST.get(e.op, 1) + sum(expr_cost(a) for a in e.args)


class EGraph:
    def __init__(self) -> None:
        self.parent: Dict[int, int] = {}
        # Insertion-ordered node sets keep every run identical (string hashes are randomized)
        self.classes: Dict[int, Dict[ENode, None]] = {}
        self.hashcons: Dict[ENode, int] = {}
        self.parents_of: Dict[int, List[Tuple[ENode, int]]] = {}
        self.worklist: List[int] = []
        self.next_id = 0

    def find(self, cid: int) -> int:
        while self.parent[cid] != cid:
            self.parent[cid] = self.parent[self.parent[cid]]
            cid = self.parent[cid]
        return cid

    def canonicalize(self, node: ENode) -> ENode:
        return ENode(node.op, tuple(self.find(c) for c in node.children))

    def add(self, node: ENode) -> int:
        canon = self.canonicalize(node)
        if canon in self.hashcons:
            return self.find(self.hashcons[canon])
        cid = self.next_id
        self.next_id += 1
        self.parent[cid] = cid
        self.classes[cid] = {canon: None}
        self.parents_of[cid] = []
        self.hashcons[canon] = cid
        for ch in canon.children:
            self.parents_of[ch].append((canon, cid))
        return cid

    def add_expr(self, expr: Expr) -> int:
        child_ids = tuple(self.add_expr(a) for a in expr.args)
        return self.add(ENode(expr.op, child_ids))

    def union(self, id1: int, id2: int) -> int:
        r1, r2 = self.find(id1), self.find(id2)
        if r1 == r2:
            return r1
        # Keep smaller class id as canonical root
        if r1 > r2:
            r1, r2 = r2, r1
        self.parent[r2] = r1
        self.classes[r1].update(self.classes.pop(r2))
        self.parents_of[r1].extend(self.parents_of.pop(r2))
        self.worklist.append(r1)
        return r1

    def rebuild(self) -> None:
        """Restore hashcons and congruence invariants after batched unions."""
        while self.worklist:
            todo = {self.find(c) for c in self.worklist}
            self.worklist.clear()
            for cid in todo:
                self._repair(cid)
        # Merged children leave outdated duplicates in parent classes; keep one canonical copy
        for cid, nodes in self.classes.items():
            self.classes[cid] = dict.fromkeys(self.canonicalize(n) for n in nodes)

    def _repair(self, cid: int) -> None:
        cid = self.find(cid)
        new_parents: Dict[ENode, int] = {}
        parents, self.parents_of[cid] = self.parents_of[cid], []
        for p_node, p_cid in parents:
            self.hashcons.pop(p_node, None)
            canon_p = self.canonicalize(p_node)
            p_root = self.find(p_cid)
            if canon_p in new_parents:
                self.union(new_parents[canon_p], p_root)
            else:
                new_parents[canon_p] = p_root
            self.hashcons[canon_p] = self.find(p_root)
        # A merge above may have moved this class; its new root can own further parents
        self.parents_of[self.find(cid)].extend((n, self.find(c)) for n, c in new_parents.items())

    def ematch(self, pat: Pattern, cid: int, subst: Dict[str, int]) -> List[Dict[str, int]]:
        cid = self.find(cid)
        if isinstance(pat, PatVar):
            if pat.name in subst:
                return [subst] if self.find(subst[pat.name]) == cid else []
            nxt = dict(subst)
            nxt[pat.name] = cid
            return [nxt]

        results: List[Dict[str, int]] = []
        for node in self.classes[cid]:
            if node.op != pat.op or len(node.children) != len(pat.args):
                continue
            cur_substs = [subst]
            for p_arg, ch_id in zip(pat.args, node.children):
                nxt_substs: List[Dict[str, int]] = []
                for s in cur_substs:
                    nxt_substs.extend(self.ematch(p_arg, ch_id, s))
                cur_substs = nxt_substs
                if not cur_substs:
                    break
            results.extend(cur_substs)
        return results

    def instantiate(self, pat: Pattern, subst: Dict[str, int]) -> int:
        if isinstance(pat, PatVar):
            return self.find(subst[pat.name])
        ch_ids = tuple(self.instantiate(a, subst) for a in pat.args)
        return self.add(ENode(pat.op, ch_ids))

    def saturate(self, rules: Sequence[RewriteRule], max_iters: int = 12, max_nodes: int = 1500) -> int:
        """Run equality saturation until fixpoint or budget limit. Returns iterations executed."""
        iters = 0
        for _ in range(max_iters):
            iters += 1
            matches: List[Tuple[int, RewriteRule, Dict[str, int]]] = []
            for cid in list(self.classes.keys()):
                for rule in rules:
                    for subst in self.ematch(rule.lhs, cid, {}):
                        matches.append((cid, rule, subst))

            before_classes = len(self.classes)
            before_nodes = sum(len(s) for s in self.classes.values())
            for cid, rule, subst in matches:
                if sum(len(s) for s in self.classes.values()) >= max_nodes:
                    break
                rhs_id = self.instantiate(rule.rhs, subst)
                self.union(cid, rhs_id)
            self.rebuild()

            after_classes = len(self.classes)
            after_nodes = sum(len(s) for s in self.classes.values())
            if after_classes == before_classes and after_nodes == before_nodes:
                break
        return iters

    def extract(self, root_id: int) -> Tuple[Expr, int]:
        """Bottom-up fixed-point optimal cost extraction from the saturated e-graph."""
        best_cost: Dict[int, int] = {}
        best_node: Dict[int, ENode] = {}

        changed = True
        while changed:
            changed = False
            for cid, nodes in self.classes.items():
                for node in nodes:
                    if all(self.find(ch) in best_cost for ch in node.children):
                        c = OP_COST.get(node.op, 1) + sum(best_cost[self.find(ch)] for ch in node.children)
                        if cid not in best_cost or c < best_cost[cid]:
                            best_cost[cid] = c
                            best_node[cid] = node
                            changed = True

        def build_expr(cid: int) -> Expr:
            cid = self.find(cid)
            node = best_node[cid]
            return Expr(node.op, tuple(build_expr(ch) for ch in node.children))

        r = self.find(root_id)
        return build_expr(r), best_cost[r]


def standard_superopt_rules() -> List[RewriteRule]:
    """Rules valid for integers that do not overflow and divisors other than zero."""
    a, b, c = PatVar("a"), PatVar("b"), PatVar("c")
    c0, c1, c2 = PatApp("0"), PatApp("1"), PatApp("2")
    return [
        RewriteRule("mul-2-shl", PatApp("mul", (a, c2)), PatApp("shl", (a, c1))),
        RewriteRule("shl-1-mul-2", PatApp("shl", (a, c1)), PatApp("mul", (a, c2))),
        RewriteRule("add-self-shl", PatApp("add", (a, a)), PatApp("shl", (a, c1))),
        RewriteRule("mul-assoc", PatApp("mul", (PatApp("mul", (a, b)), c)), PatApp("mul", (a, PatApp("mul", (b, c))))),
        # Not (a * b) / c -> a * (b / c): integer division rounds, so (3 * 1) / 2 = 1 but 3 * (1 / 2) = 0
        RewriteRule("div-mul-cancel", PatApp("div", (PatApp("mul", (a, b)), b)), a),
        RewriteRule("div-self", PatApp("div", (a, a)), c1),
        RewriteRule("mul-one", PatApp("mul", (a, c1)), a),
        RewriteRule("mul-zero", PatApp("mul", (a, c0)), c0),
        RewriteRule("add-zero", PatApp("add", (a, c0)), a),
        RewriteRule("sub-self", PatApp("sub", (a, a)), c0),
        RewriteRule("mul-comm", PatApp("mul", (a, b)), PatApp("mul", (b, a))),
        RewriteRule("add-comm", PatApp("add", (a, b)), PatApp("add", (b, a))),
    ]


def run_benchmarks() -> Dict[str, object]:
    rules = standard_superopt_rules()
    x, y, z = Expr("x"), Expr("y"), Expr("z")
    c1, c2 = Expr("1"), Expr("2")

    workloads: List[Tuple[str, Expr]] = [
        ("Classic (a*2)/2", Expr("div", (Expr("mul", (x, c2)), c2))),
        ("Strength x*2 + x*2", Expr("add", (Expr("mul", (x, c2)), Expr("mul", (x, c2))))),
        ("Cancel ((x*2)/2)+(y-y)", Expr("add", (Expr("div", (Expr("mul", (x, c2)), c2)), Expr("sub", (y, y))))),
        (
            "Nested 2*(x*2)/2 + z*1",
            Expr("add", (Expr("div", (Expr("mul", (Expr("mul", (x, c2)), c2)), c2)), Expr("mul", (z, c1)))),
        ),
    ]

    rows: List[Dict[str, object]] = []
    for name, expr in workloads:
        before_cost = expr_cost(expr)
        eg = EGraph()
        root = eg.add_expr(expr)
        t0 = time.perf_counter()
        iters = eg.saturate(rules, max_iters=10)
        opt_expr, after_cost = eg.extract(root)
        ms = (time.perf_counter() - t0) * 1000.0
        rows.append(
            {
                "workload": name,
                "before_cost": before_cost,
                "after_cost": after_cost,
                "speedup_pct": round((before_cost - after_cost) / before_cost * 100.0, 1),
                "eclasses": len(eg.classes),
                "enodes": sum(len(s) for s in eg.classes.values()),
                "iters": iters,
                "extracted": str(opt_expr),
                "ms": round(ms, 3),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="E-Graph Equality Saturation: AST Hardware Latency Before vs After",
        subtitle="Cost model: div=14, mul=4, add/sub/shl=1, leaf=1 (zero phase-ordering trap)",
        categories=[f"W{i + 1}" for i in range(len(rows))],
        series=[
            ("Original AST Cost", [float(r["before_cost"]) for r in rows]),
            ("Extracted Optimal Cost", [float(r["after_cost"]) for r in rows]),
        ],
        y_label="Hardware Cycle Cost",
        out_path=charts_dir / "eqsat_cost_reduction.svg",
    )

    line_chart(
        title="Saturated E-Graph Representation Size (E-Classes vs E-Nodes)",
        subtitle="Compact equivalence-class sharing across all algebraic rewrites",
        x_labels=[f"W{i + 1}" for i in range(len(rows))],
        series=[
            ("Total E-Nodes", [float(r["enodes"]) for r in rows]),
            ("Total E-Classes", [float(r["eclasses"]) for r in rows]),
        ],
        y_label="Graph Elements",
        out_path=charts_dir / "eqsat_egraph_growth.svg",
    )

    return {"workloads": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
