"""Unit tests for Masters-Y1 Module 15: Fuzzing & Concolic Execution."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m15_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestFuzzingConcolic(unittest.TestCase):
    def test_concolic_finds_deep_magic_bug_and_full_coverage(self) -> None:
        cov, crash_at, total = poc.run_concolic_engine(budget=200)
        self.assertIsNotNone(crash_at)
        assert crash_at is not None
        self.assertLessEqual(crash_at, 10)
        self.assertEqual(cov[-1], 100.0)
        self.assertLessEqual(total, 20)

    def test_exact_crash_input_triggers_bug(self) -> None:
        branches, crashed, _ = poc.target_program(314, 356, 600)
        self.assertTrue(crashed)
        self.assertEqual(branches, {1, 2, 3, 4, 5})

    def test_concolic_beats_random_and_greybox_coverage(self) -> None:
        r_cov, _ = poc.run_random_fuzzer(budget=500, seed=7)
        g_cov, _ = poc.run_greybox_fuzzer(budget=500, seed=7)
        c_cov, _, _ = poc.run_concolic_engine(budget=500)
        self.assertGreater(c_cov[-1], g_cov[-1])
        self.assertGreater(c_cov[-1], r_cov[-1])

    def test_solver_handles_an_equality_on_y_or_z_alone(self) -> None:
        y_is_42 = poc.PathConstraint(poc.LinearExpr(ay=1, c=-42), "==", True)
        z_is_7 = poc.PathConstraint(poc.LinearExpr(az=2, c=-14), "==", True)
        sol = poc.solve_path_constraints([y_is_42, z_is_7])
        self.assertIsNotNone(sol)
        assert sol is not None
        self.assertEqual(sol[1:], (42, 7))


if __name__ == "__main__":
    unittest.main()
