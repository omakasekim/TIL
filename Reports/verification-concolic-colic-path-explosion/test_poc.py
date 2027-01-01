"""Unit tests for Concolic Execution & Path-Explosion Mitigation."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_concolic_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestConcolicExecution(unittest.TestCase):
    def test_linear_constraint_solver_finds_exact_magic_solution(self) -> None:
        c1 = poc.LinearConstraint(1, 1, -42, "==")
        c2 = poc.LinearConstraint(1, -2, 15, "==")
        c3 = poc.LinearConstraint(1, 0, -20, ">")
        sol = poc.solve_constraints([c1, c2, c3])
        self.assertEqual(sol, (23, 19))

    def test_sage_beats_random_and_reaches_deep_bug(self) -> None:
        rng = random.Random(42)
        rand_curve, rand_bug = poc.run_random_fuzzer(40, rng)
        sage_curve, sage_bug = poc.run_sage_generational(40)
        self.assertIsNotNone(sage_bug)
        self.assertIsNone(rand_bug)
        self.assertGreater(sage_curve[-1], rand_curve[-1])

    def test_solver_agrees_with_exhaustive_search(self) -> None:
        rng = random.Random(3)
        lo, hi = -6, 6
        for _ in range(1500):
            cs = [
                poc.LinearConstraint(
                    rng.randint(-3, 3), rng.randint(-3, 3), rng.randint(-12, 12), rng.choice(["==", "!=", "<=", ">"])
                )
                for _ in range(rng.randint(1, 4))
            ]
            solutions = {
                (x, y)
                for x in range(lo, hi + 1)
                for y in range(lo, hi + 1)
                if all(c.satisfied(x, y) for c in cs)
            }
            got = poc.solve_constraints(cs, lo, hi)
            if solutions:
                self.assertIn(got, solutions)
            else:
                self.assertIsNone(got)

    def test_diamond_prefix_has_25_feasible_paths(self) -> None:
        # Four thresholds on x and four on y split each axis into five intervals.
        self.assertEqual(poc.count_feasible_diamond_paths(-61, 76), 25)


if __name__ == "__main__":
    unittest.main()
