"""Unit tests for SMT Exact Rational Simplex (QF_LRA)."""

from __future__ import annotations

import importlib.util
import random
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

    def test_crossed_bounds_are_unsat_in_every_order(self) -> None:
        for heuristic in ("bland", "max_violation"):
            solver = poc.LraSimplexSolver(1)
            solver.add_linear_constraint({0: Fraction(1)}, Fraction(2), Fraction(1))
            sat, conflict = solver.check(heuristic)
            self.assertFalse(sat)
            assert conflict is not None
            self.assertTrue(solver.verify_conflict(conflict))
        solver = poc.LraSimplexSolver(1)
        self.assertTrue(solver.assert_upper(0, Fraction(3)))
        self.assertFalse(solver.assert_lower(0, Fraction(5)))
        self.assertEqual(solver.check(), (False, 0))

    def test_running_out_of_pivots_is_not_reported_as_unsat(self) -> None:
        solver = poc.LraSimplexSolver(1)
        solver.add_linear_constraint({0: Fraction(1)}, Fraction(1), None)
        with self.assertRaises(poc.PivotLimitError):
            solver.check(max_pivots=0)
        self.assertEqual(solver.check(), (True, None))

    def test_answers_match_fourier_motzkin_elimination(self) -> None:
        def feasible(cons: list, n: int) -> bool:
            rows = []
            for coeffs, lb, ub in cons:
                vec = tuple(coeffs.get(i, Fraction(0)) for i in range(n))
                if ub is not None:
                    rows.append((vec, ub))
                if lb is not None:
                    rows.append((tuple(-x for x in vec), -lb))
            for i in range(n):
                kept = [r for r in rows if r[0][i] == 0]
                for p, b in (r for r in rows if r[0][i] > 0):
                    for q, d in (r for r in rows if r[0][i] < 0):
                        vec = tuple(x / p[i] - y / q[i] for x, y in zip(p, q))
                        kept.append((vec, b / p[i] - d / q[i]))
                rows = list(set(kept))
            return all(b >= 0 for _, b in rows)

        rng = random.Random(8)
        answers = set()
        for _ in range(250):
            n = rng.randint(1, 3)
            cons = []
            for _ in range(rng.randint(1, 5)):
                coeffs = {i: Fraction(rng.randint(-2, 2)) for i in range(n)}
                lb = Fraction(rng.randint(-4, 4)) if rng.random() < 0.6 else None
                ub = Fraction(rng.randint(-4, 4)) if rng.random() < 0.6 else None
                cons.append((coeffs, lb, ub))
            for heuristic in ("bland", "max_violation"):
                solver = poc.LraSimplexSolver(n)
                for c, lb, ub in cons:
                    solver.add_linear_constraint(c, lb, ub)
                sat, conflict = solver.check(heuristic)
                self.assertEqual(sat, feasible(cons, n))
                answers.add(sat)
                if sat:
                    self.assertTrue(solver.verify_model(cons))
                else:
                    assert conflict is not None
                    self.assertTrue(solver.verify_conflict(conflict))
        self.assertEqual(answers, {True, False})


if __name__ == "__main__":
    unittest.main()
