#!/usr/bin/env python3
"""Year 4 Module 04: Database Query Optimizer — System-R DP vs. Greedy Join Ordering.

Implements:
1. Relation catalog with cardinalities and join-edge selectivities.
2. Cost model supporting Hash Join and Nested Loop Join with intermediate
   cardinality estimation.
3. System-R Bottom-Up Dynamic Programming optimizer (both Left-Deep and Bushy
   plan enumeration) guaranteeing global cost optimality.
4. Greedy minimum-intermediate-size join-order heuristic.
5. Benchmark comparing plan cost and optimization time across 4..9 table joins.
"""

from __future__ import annotations

import itertools
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass(frozen=True)
class Relation:
    name: str
    rows: float


@dataclass(frozen=True)
class Plan:
    tables: FrozenSet[str]
    rows: float
    cost: float
    expr: str


class JoinGraph:
    def __init__(self, relations: List[Relation], edges: Dict[Tuple[str, str], float]) -> None:
        self.relations: Dict[str, Relation] = {r.name: r for r in relations}
        self.edges: Dict[Tuple[str, str], float] = {}
        for (a, b), sel in edges.items():
            self.edges[(a, b)] = sel
            self.edges[(b, a)] = sel
        self._rows: Dict[FrozenSet[str], float] = {}

    def combined_selectivity(self, left: FrozenSet[str], right: FrozenSet[str]) -> Tuple[float, bool]:
        sel = 1.0
        connected = False
        for a in left:
            for b in right:
                if (a, b) in self.edges:
                    sel *= self.edges[(a, b)]
                    connected = True
        return sel, connected

    def cardinality(self, tables: FrozenSet[str]) -> float:
        """Estimated rows of a joined set. It depends on the set only, never on the join order."""
        if tables in self._rows:
            return self._rows[tables]
        names = sorted(tables)
        rows = 1.0
        for i, a in enumerate(names):
            rows *= self.relations[a].rows
            for b in names[:i]:
                rows *= self.edges.get((a, b), 1.0)
        self._rows[tables] = max(1.0, rows)
        return self._rows[tables]

    def join_plans(self, left: Plan, right: Plan) -> Plan:
        _, connected = self.combined_selectivity(left.tables, right.tables)
        out_rows = self.cardinality(left.tables | right.tables)
        # Hash join cost: build smaller + probe larger + output; penalize cartesian products
        hash_cost = 1.5 * min(left.rows, right.rows) + 1.0 * max(left.rows, right.rows) + 0.1 * out_rows
        nlj_cost = left.rows * right.rows * 0.05 + out_rows
        join_cost = min(hash_cost, nlj_cost)
        if not connected:
            join_cost *= 10.0  # Cartesian product penalty
        total_cost = left.cost + right.cost + join_cost
        return Plan(
            tables=left.tables | right.tables,
            rows=out_rows,
            cost=total_cost,
            expr=f"({left.expr} ⋈ {right.expr})",
        )


def optimize_left_to_right(graph: JoinGraph, order: List[str]) -> Plan:
    """Naive SQL declaration-order left-deep join."""
    cur = Plan(frozenset([order[0]]), graph.relations[order[0]].rows, 0.0, order[0])
    for name in order[1:]:
        nxt = Plan(frozenset([name]), graph.relations[name].rows, 0.0, name)
        cur = graph.join_plans(cur, nxt)
    return cur


def optimize_greedy(graph: JoinGraph) -> Tuple[Plan, float]:
    """Greedy left-deep join ordering: pick smallest relation, then cheapest next join."""
    t0 = time.perf_counter()
    remaining = set(graph.relations.keys())
    first = min(remaining, key=lambda n: graph.relations[n].rows)
    remaining.remove(first)
    cur = Plan(frozenset([first]), graph.relations[first].rows, 0.0, first)

    while remaining:
        best_plan: Plan | None = None
        best_name = ""
        for name in sorted(remaining):
            cand = graph.join_plans(cur, Plan(frozenset([name]), graph.relations[name].rows, 0.0, name))
            if best_plan is None or cand.cost < best_plan.cost:
                best_plan = cand
                best_name = name
        assert best_plan is not None
        cur = best_plan
        remaining.remove(best_name)

    return cur, round((time.perf_counter() - t0) * 1000.0, 3)


def optimize_system_r_dp(graph: JoinGraph, bushy: bool = False) -> Tuple[Plan, float]:
    """System-R bottom-up DP over relation subsets (left-deep or bushy)."""
    t0 = time.perf_counter()
    names = sorted(graph.relations.keys())
    dp: Dict[FrozenSet[str], Plan] = {
        frozenset([n]): Plan(frozenset([n]), graph.relations[n].rows, 0.0, n)
        for n in names
    }

    for size in range(2, len(names) + 1):
        for comb in itertools.combinations(names, size):
            subset = frozenset(comb)
            best: Plan | None = None
            if not bushy:
                # Left-deep: split off 1 table on the right
                for single in comb:
                    left_set = subset - {single}
                    right_set = frozenset([single])
                    cand = graph.join_plans(dp[left_set], dp[right_set])
                    if best is None or cand.cost < best.cost:
                        best = cand
            else:
                # Bushy: enumerate all non-empty proper bipartitions
                comb_list = list(comb)
                for left_sz in range(1, size // 2 + 1):
                    for left_comb in itertools.combinations(comb_list, left_sz):
                        left_set = frozenset(left_comb)
                        right_set = subset - left_set
                        cand = graph.join_plans(dp[left_set], dp[right_set])
                        if best is None or cand.cost < best.cost:
                            best = cand
            assert best is not None
            dp[subset] = best

    full = frozenset(names)
    return dp[full], round((time.perf_counter() - t0) * 1000.0, 3)


def make_chain_star_benchmark(n_tables: int) -> Tuple[JoinGraph, List[str]]:
    """Construct a realistic multi-table schema with skewed cardinalities and selective predicates."""
    sizes = [100_000, 50_000, 12_000, 80_000, 500, 20_000, 2_000, 150_000, 300]
    rels = [Relation(name=f"T{i}", rows=float(sizes[i % len(sizes)])) for i in range(n_tables)]
    edges: Dict[Tuple[str, str], float] = {}
    for i in range(n_tables - 1):
        sel = 0.0002 if (i % 2 == 0) else 0.002
        edges[(f"T{i}", f"T{i + 1}")] = sel
    # Add cross-links so bushy trees can exploit independent selective clusters
    if n_tables >= 5:
        edges[("T0", "T4")] = 0.00005
    if n_tables >= 7:
        edges[("T2", "T6")] = 0.0001
    if n_tables >= 8:
        edges[("T3", "T7")] = 0.00008
    order = [r.name for r in rels]
    return JoinGraph(rels, edges), order


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    table_counts = [4, 5, 6, 7, 8]
    rows: List[Dict[str, object]] = []
    naive_costs: List[float] = []
    greedy_costs: List[float] = []
    dp_ld_costs: List[float] = []
    dp_bushy_costs: List[float] = []
    dp_ld_ms: List[float] = []
    dp_bushy_ms: List[float] = []

    for n in table_counts:
        g, order = make_chain_star_benchmark(n)
        p_naive = optimize_left_to_right(g, order)
        p_greedy, t_greedy = optimize_greedy(g)
        p_ld, t_ld = optimize_system_r_dp(g, bushy=False)
        p_bushy, t_bushy = optimize_system_r_dp(g, bushy=True)

        naive_costs.append(round(p_naive.cost / 1000.0, 1))
        greedy_costs.append(round(p_greedy.cost / 1000.0, 1))
        dp_ld_costs.append(round(p_ld.cost / 1000.0, 1))
        dp_bushy_costs.append(round(p_bushy.cost / 1000.0, 1))
        dp_ld_ms.append(t_ld)
        dp_bushy_ms.append(t_bushy)
        rows.append(
            {
                "tables": n,
                "naive_kcost": round(p_naive.cost / 1000.0, 1),
                "greedy_kcost": round(p_greedy.cost / 1000.0, 1),
                "dp_left_deep_kcost": round(p_ld.cost / 1000.0, 1),
                "dp_bushy_kcost": round(p_bushy.cost / 1000.0, 1),
                "greedy_ms": t_greedy,
                "dp_left_deep_ms": t_ld,
                "dp_bushy_ms": t_bushy,
                "best_plan": p_bushy.expr,
            }
        )

    grouped_bar_chart(
        title="Join Plan Cost (Thousands): Greedy vs. System-R DP",
        subtitle="System-R DP (Left-Deep & Bushy) avoids expensive intermediate blowups vs. Greedy/Naive",
        categories=[f"{n} Tables" for n in table_counts],
        series=[
            ("Greedy", greedy_costs),
            ("System-R Left-Deep", dp_ld_costs),
            ("System-R Bushy", dp_bushy_costs),
        ],
        y_label="Estimated Plan Cost (x1,000, lower is better)",
        out_path=out_dir / "join_plan_costs.svg",
    )

    line_chart(
        title="Optimizer Enumeration Time vs. Number of Joined Tables",
        subtitle="Exponential O(3^n) Bushy DP vs. O(n * 2^n) Left-Deep DP planning latency",
        x_labels=[f"{n} Tables" for n in table_counts],
        series=[
            ("Left-Deep DP (ms)", dp_ld_ms),
            ("Bushy DP (ms)", dp_bushy_ms),
        ],
        y_label="Optimization Time (ms)",
        out_path=out_dir / "optimizer_runtime_scaling.svg",
    )

    return {"benchmarks": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
