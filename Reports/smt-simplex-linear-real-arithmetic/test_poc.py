"""Unit tests for SMT Exact Rational Simplex (QF_LRA)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from fractions import Fraction
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_lra_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLraSimplex(unittest.TestCase):
    def test_satisfiable_triangle_system(self) -> None:
        # x + y >= 4, x - y >= 1, x <= 3, y >= 0 -> feasible (e.g. x=3, y=1.5)
        solver = poc.LraSimplexSolver(2)
        cons = [
            ({0: Fraction(1), 1: Fraction(1)}, Fraction(4), None),
            ({0: Fraction(1), 1: Fraction(-1)}, Fraction(1), None),
        ]
        for c, lb, ub in cons:
            solver.add_linear_constraint(c, lb, ub)
        solver.assert_upper(0, Fraction(3))
        solver.assert_lower(1, Fraction(0))
        sat, conflict = solver.check()
        self.assertTrue(sat)
        self.assertIsNone(conflict)
        self.assertTrue(solver.verify_model(cons))
        self.assertLessEqual(solver.val[0], Fraction(3))
        self.assertGreaterEqual(solver.val[1], Fraction(0))

    def test_unsatisfiable_system_returns_conflict(self) -> None:
        # x + y <= 2, x >= 2, y >= 1 -> UNSAT
        solver = poc.LraSimplexSolver(2)
        solver.add_linear_constraint({0: Fraction(1), 1: Fraction(1)}, None, Fraction(2))
        solver.assert_lower(0, Fraction(2))
        solver.assert_lower(1, Fraction(1))
        sat, conflict = solver.check()
        self.assertFalse(sat)
        self.assertIsNotNone(conflict)


if __name__ == "__main__":
    unittest.main()
