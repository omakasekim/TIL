"""Unit tests for Year 4 Module 20: Simplex Method for Linear Programming."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_20_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSimplexLP(unittest.TestCase):
    def test_strong_duality_and_primal_feasibility(self) -> None:
        c = [30.0, 18.0, 12.0]
        A = [[4.0, 2.0, 1.0], [2.0, 3.0, 2.0], [1.0, 1.0, 3.0]]
        b = [100.0, 90.0, 80.0]
        res = poc.solve_simplex(c, A, b)
        self.assertEqual(res.status, "OPTIMAL")
        self.assertAlmostEqual(res.objective, res.dual_objective, places=4)
        # Verify all constraints A x <= b
        for row, bi in zip(A, b):
            lhs = sum(a * x for a, x in zip(row, res.primal_x))
            self.assertLessEqual(lhs, bi + 1e-5)

    def test_detects_unbounded_lp(self) -> None:
        res = poc.solve_simplex(c=[1.0, 1.0], A=[[-1.0, 0.0]], b=[1.0])
        self.assertEqual(res.status, "UNBOUNDED")

    def test_pivot_limit_is_not_reported_as_optimal(self) -> None:
        c = [30.0, 18.0, 12.0]
        A = [[4.0, 2.0, 1.0], [2.0, 3.0, 2.0], [1.0, 1.0, 3.0]]
        b = [100.0, 90.0, 80.0]
        cut = poc.solve_simplex(c, A, b, max_pivots=1)
        self.assertEqual(cut.status, "PIVOT_LIMIT")
        self.assertAlmostEqual(cut.objective, 750.0)
        done = poc.solve_simplex(c, A, b, max_pivots=3)
        self.assertEqual(done.status, "OPTIMAL")
        self.assertAlmostEqual(done.objective, 852.631579, places=5)

    def test_gap_and_slackness_are_measured_before_rounding(self) -> None:
        for seed in range(20):
            c, A, b = poc.generate_random_lp(6, 5, seed=seed)
            res = poc.solve_simplex(c, A, b)
            self.assertLess(res.duality_gap, 1e-9)
            self.assertLess(res.slackness, 1e-9)


if __name__ == "__main__":
    unittest.main()
