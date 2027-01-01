"""Unit tests for Year 4 Module 04: Database Query Optimizer."""

from __future__ import annotations

import importlib.util
import itertools
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_04_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestQueryOptimizer(unittest.TestCase):
    def test_dp_bushy_le_dp_left_deep_le_greedy_le_naive(self) -> None:
        g, order = poc.make_chain_star_benchmark(6)
        p_naive = poc.optimize_left_to_right(g, order)
        p_greedy, _ = poc.optimize_greedy(g)
        p_ld, _ = poc.optimize_system_r_dp(g, bushy=False)
        p_bushy, _ = poc.optimize_system_r_dp(g, bushy=True)

        self.assertLessEqual(p_bushy.cost, p_ld.cost + 1e-6)
        self.assertLessEqual(p_ld.cost, p_greedy.cost + 1e-6)
        self.assertLessEqual(p_greedy.cost, p_naive.cost + 1e-6)

    def test_all_tables_covered_in_output_plan(self) -> None:
        g, order = poc.make_chain_star_benchmark(5)
        p_bushy, _ = poc.optimize_system_r_dp(g, bushy=True)
        self.assertEqual(p_bushy.tables, frozenset(order))


    def test_dp_matches_exhaustive_search_when_estimates_hit_one_row(self) -> None:
        g = poc.JoinGraph(
            [poc.Relation("R0", 1000.0), poc.Relation("R1", 1.0), poc.Relation("R2", 100.0), poc.Relation("R3", 50000.0)],
            {("R1", "R0"): 0.01, ("R2", "R1"): 0.001, ("R3", "R0"): 0.01, ("R3", "R1"): 0.0001},
        )

        def all_plans(names: tuple, bushy: bool) -> list:
            if len(names) == 1:
                return [poc.Plan(frozenset(names), g.relations[names[0]].rows, 0.0, names[0])]
            plans = []
            for size in range(1, len(names)):
                if not bushy and size != 1:
                    continue
                for right in itertools.combinations(names, size):
                    left = tuple(n for n in names if n not in right)
                    for lp in all_plans(left, bushy):
                        plans.extend(g.join_plans(lp, rp) for rp in all_plans(right, bushy))
            return plans

        for bushy in (False, True):
            plans = all_plans(("R0", "R1", "R2", "R3"), bushy)
            # The size of a result is a property of the joined set, whatever the order
            self.assertEqual(len({p.rows for p in plans}), 1)
            best = min(p.cost for p in plans)
            self.assertAlmostEqual(poc.optimize_system_r_dp(g, bushy=bushy)[0].cost, best, places=6)


if __name__ == "__main__":
    unittest.main()
