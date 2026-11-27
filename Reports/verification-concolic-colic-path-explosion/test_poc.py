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


if __name__ == "__main__":
    unittest.main()
