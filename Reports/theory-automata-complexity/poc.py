#!/usr/bin/env python3
"""Year 3-4 Module 04: Automata Theory & Computational Complexity (Hopcroft DFA & 2-SAT vs 3-SAT).

Implements:
1. Hopcroft's O(N log N) DFA Minimization algorithm on redundant deterministic
   finite automata (unreachable states removed first), checking that the language is kept.
2. Complexity Separation Demo (P vs. NP-Complete):
   - 2-SAT solved in linear O(V + E) time via Tarjan's Strongly Connected Components.
   - 3-SAT solved via DPLL backtracking near the clause/variable phase transition (m/n ~ 4.26).
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


# ---------------------------------------------------------------------------
# 1. Hopcroft DFA Minimization
# ---------------------------------------------------------------------------

@dataclass
class Dfa:
    states: Set[int]
    alphabet: Set[str]
    start: int
    accept: Set[int]
    trans: Dict[Tuple[int, str], int]

    def accepts(self, s: str) -> bool:
        cur = self.start
        for ch in s:
            cur = self.trans[(cur, ch)]
        return cur in self.accept


def reachable_states(dfa: Dfa) -> Set[int]:
    seen = {dfa.start}
    stack = [dfa.start]
    while stack:
        q = stack.pop()
        for ch in dfa.alphabet:
            nxt = dfa.trans[(q, ch)]
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


def hopcroft_minimize(dfa: Dfa) -> Dfa:
    """Minimal DFA for the same language. Unreachable states are dropped first."""
    reachable = reachable_states(dfa)
    accept = dfa.accept & reachable
    partitions: List[Set[int]] = [s for s in (set(accept), reachable - accept) if s]
    block_of: Dict[int, int] = {q: idx for idx, part in enumerate(partitions) for q in part}
    worklist: Set[int] = set(range(len(partitions)))

    # Reverse transition map
    rev: Dict[Tuple[int, str], Set[int]] = {}
    for (u, ch), v in dfa.trans.items():
        if u in reachable:
            rev.setdefault((v, ch), set()).add(u)

    while worklist:
        splitter = set(partitions[worklist.pop()])
        for ch in dfa.alphabet:
            # Group the predecessors by block: only blocks that are hit cost any work
            hit: Dict[int, Set[int]] = {}
            for q in splitter:
                for u in rev.get((q, ch), ()):
                    hit.setdefault(block_of[u], set()).add(u)
            for idx, inter in hit.items():
                block = partitions[idx]
                if len(inter) == len(block):
                    continue
                block -= inter
                new_idx = len(partitions)
                partitions.append(inter)
                for q in inter:
                    block_of[q] = new_idx
                if idx in worklist or len(inter) <= len(block):
                    worklist.add(new_idx)
                else:
                    worklist.add(idx)

    new_trans: Dict[Tuple[int, str], int] = {}
    for (u, ch), v in dfa.trans.items():
        if u in reachable:
            new_trans[(block_of[u], ch)] = block_of[v]
    return Dfa(
        states=set(range(len(partitions))),
        alphabet=set(dfa.alphabet),
        start=block_of[dfa.start],
        accept={block_of[q] for q in accept},
        trans=new_trans,
    )


def build_redundant_mod3_dfa(clones: int = 4) -> Dfa:
    """DFA accepting binary strings divisible by 3, duplicated `clones` times."""
    states = set(range(3 * clones))
    trans: Dict[Tuple[int, str], int] = {}
    for c in range(clones):
        nxt_c = (c + 1) % clones
        for r in range(3):
            u = c * 3 + r
            trans[(u, "0")] = nxt_c * 3 + ((r * 2) % 3)
            trans[(u, "1")] = nxt_c * 3 + ((r * 2 + 1) % 3)
    accept = {c * 3 for c in range(clones)}
    return Dfa(states=states, alphabet={"0", "1"}, start=0, accept=accept, trans=trans)


# ---------------------------------------------------------------------------
# 2. 2-SAT (Tarjan SCC, O(V + E)) vs. 3-SAT (DPLL)
# ---------------------------------------------------------------------------

def solve_2sat(n_vars: int, clauses: List[Tuple[int, int]]) -> bool:
    """Linear-time 2-SAT solver using Tarjan's SCC on the implication graph."""
    # Literal +v -> 2*(v-1), -v -> 2*(v-1)+1
    def lit(x: int) -> int:
        return 2 * (x - 1) if x > 0 else 2 * (-x - 1) + 1

    def neg(u: int) -> int:
        return u ^ 1

    adj: List[List[int]] = [[] for _ in range(2 * n_vars)]
    for a, b in clauses:
        la, lb = lit(a), lit(b)
        adj[neg(la)].append(lb)
        adj[neg(lb)].append(la)

    index = 0
    indices = [-1] * (2 * n_vars)
    lowlink = [0] * (2 * n_vars)
    on_stack = [False] * (2 * n_vars)
    stack: List[int] = []
    comp = [-1] * (2 * n_vars)
    comp_id = 0

    for start in range(2 * n_vars):
        if indices[start] != -1:
            continue
        call_stack: List[Tuple[int, int]] = [(start, 0)]
        indices[start] = lowlink[start] = index
        index += 1
        stack.append(start)
        on_stack[start] = True
        while call_stack:
            v, ei = call_stack[-1]
            if ei < len(adj[v]):
                call_stack[-1] = (v, ei + 1)
                w = adj[v][ei]
                if indices[w] == -1:
                    indices[w] = lowlink[w] = index
                    index += 1
                    stack.append(w)
                    on_stack[w] = True
                    call_stack.append((w, 0))
                elif on_stack[w]:
                    lowlink[v] = min(lowlink[v], indices[w])
            else:
                call_stack.pop()
                if call_stack:
                    p = call_stack[-1][0]
                    lowlink[p] = min(lowlink[p], lowlink[v])
                if lowlink[v] == indices[v]:
                    while True:
                        w = stack.pop()
                        on_stack[w] = False
                        comp[w] = comp_id
                        if w == v:
                            break
                    comp_id += 1

    return all(comp[2 * i] != comp[2 * i + 1] for i in range(n_vars))


def solve_3sat_dpll(n_vars: int, clauses: List[List[int]]) -> Tuple[bool, int]:
    """DPLL backtracking solver with unit propagation returning (sat, nodes)."""
    nodes = [0]

    def dpll(cnf: List[List[int]]) -> bool:
        nodes[0] += 1
        # Unit propagation
        changed = True
        while changed:
            changed = False
            for c in cnf:
                if not c:
                    return False
                if len(c) == 1:
                    unit = c[0]
                    new_cnf: List[List[int]] = []
                    for cl in cnf:
                        if unit in cl:
                            continue
                        if -unit in cl:
                            reduced = [x for x in cl if x != -unit]
                            if not reduced:
                                return False
                            new_cnf.append(reduced)
                        else:
                            new_cnf.append(cl)
                    cnf = new_cnf
                    changed = True
                    break
        if not cnf:
            return True
        lit = cnf[0][0]
        for val in (lit, -lit):
            nxt: List[List[int]] = []
            conflict = False
            for cl in cnf:
                if val in cl:
                    continue
                if -val in cl:
                    red = [x for x in cl if x != -val]
                    if not red:
                        conflict = True
                        break
                    nxt.append(red)
                else:
                    nxt.append(cl)
            if not conflict and dpll(nxt):
                return True
        return False

    return dpll(clauses), nodes[0]


def sat_scaling(ns: List[int], instances: int = 40) -> Tuple[List[float], List[float], List[float]]:
    """Mean 2-SAT ms, 3-SAT ms and DPLL nodes per size, with 3-SAT near the phase transition.

    Each size uses many random formulas, because the search effort varies widely between them.
    """
    rng = random.Random(42)
    t_2sat_ms, t_3sat_ms, nodes_3sat = [], [], []
    for n in ns:
        batch_2sat = [
            [(rng.choice([-1, 1]) * rng.randint(1, n), rng.choice([-1, 1]) * rng.randint(1, n)) for _ in range(int(n * 1.5))]
            for _ in range(instances)
        ]
        t0 = time.perf_counter()
        for c2 in batch_2sat:
            solve_2sat(n, c2)
        t_2sat_ms.append(round((time.perf_counter() - t0) / instances * 1000.0, 3))

        batch_3sat = [
            [[rng.choice([-1, 1]) * v for v in rng.sample(range(1, n + 1), 3)] for _ in range(int(n * 4.26))]
            for _ in range(instances)
        ]
        t1 = time.perf_counter()
        nodes = sum(solve_3sat_dpll(n, c3)[1] for c3 in batch_3sat)
        t_3sat_ms.append(round((time.perf_counter() - t1) / instances * 1000.0, 3))
        nodes_3sat.append(round(nodes / instances, 1))
    return t_2sat_ms, t_3sat_ms, nodes_3sat


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Hopcroft minimization benchmark
    raw_dfa = build_redundant_mod3_dfa(clones=5)
    min_dfa = hopcroft_minimize(raw_dfa)
    for x in range(1, 100):
        b = bin(x)[2:]
        assert raw_dfa.accepts(b) == min_dfa.accepts(b) == (x % 3 == 0)

    bar_chart(
        title="Hopcroft DFA Minimization (Binary Divisible-by-3 Automaton)",
        subtitle="Equivalence-class refinement collapses 15 redundant states to the unique 3-state minimal DFA",
        labels=["Unminimized DFA", "Hopcroft Minimal DFA"],
        values=[float(len(raw_dfa.states)), float(len(min_dfa.states))],
        y_label="Number of States",
        out_path=out_dir / "automata_state_minimization.svg",
        colors=["#f43f5e", "#34d399"],
    )

    ns = [12, 18, 24, 30]
    t_2sat_ms, t_3sat_ms, nodes_3sat = sat_scaling(ns)

    line_chart(
        title="P vs. NP-Complete Scaling: 2-SAT (Tarjan SCC) vs. 3-SAT (DPLL)",
        subtitle="Mean of 40 random formulas per size: 3-SAT at m/n = 4.26 grows much faster than linear 2-SAT",
        x_labels=[f"n={n}" for n in ns],
        series=[("2-SAT Tarjan O(V+E) (ms)", t_2sat_ms), ("3-SAT DPLL (ms)", t_3sat_ms)],
        y_label="Solve Time (ms)",
        out_path=out_dir / "sat_2sat_vs_3sat_scaling.svg",
    )

    return {
        "dfa_states_before": len(raw_dfa.states),
        "dfa_states_after": len(min_dfa.states),
        "sat_2sat_ms": dict(zip(ns, t_2sat_ms)),
        "sat_3sat_ms": dict(zip(ns, t_3sat_ms)),
        "sat_3sat_nodes": dict(zip(ns, nodes_3sat)),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
