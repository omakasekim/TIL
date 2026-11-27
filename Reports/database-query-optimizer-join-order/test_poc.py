"""Unit tests for Year 4 Module 04: Database Query Optimizer."""

from __future__ import annotations

import importlib.util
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


if __name__ == "__main__":
    unittest.main()
