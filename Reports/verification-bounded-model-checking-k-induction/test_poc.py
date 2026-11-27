"""Unit tests for PhD-Y2: Bounded Model Checking (BMC) & k-Induction."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_bmc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestBMCAndKInduction(unittest.TestCase):
    def test_dpll_sat_and_unsat(self) -> None:
        # (x1 | x2) & (-x1 | x2) & (-x2) -> UNSAT
        res_u = poc.dpll_solve([[1, 2], [-1, 2], [-2]], 2)
        self.assertFalse(res_u.sat)
        # (x1 | x2) & (-x1 | x3) & (-x2) -> SAT with x1=True, x2=False, x3=True
        res_s = poc.dpll_solve([[1, 2], [-1, 3], [-2]], 3)
        self.assertTrue(res_s.sat)
        assert res_s.model is not None
        self.assertTrue(res_s.model[1])
        self.assertFalse(res_s.model[2])
        self.assertTrue(res_s.model[3])

    def test_k_induction_proves_non_1_inductive_safe_pipeline(self) -> None:
        # A 4-stage pipeline is NOT 1-inductive, NOT 2-inductive, NOT 3-inductive,
        # but IS 4-inductive!
        sys_safe = poc.ShiftRegisterSystem(length=4, buggy=False)
        res_too_small = poc.k_induction_prove(sys_safe, max_k=3)
        self.assertEqual(res_too_small["status"], "UNKNOWN")

        res_exact = poc.k_induction_prove(sys_safe, max_k=5)
        self.assertEqual(res_exact["status"], "PROVED")
        self.assertEqual(res_exact["k"], 4)

    def test_bmc_finds_exact_counterexample_depth(self) -> None:
        sys_bug = poc.ShiftRegisterSystem(length=5, buggy=True)
        cex_depth, _, _, _ = poc.bmc_check(sys_bug, max_k=7)
        self.assertEqual(cex_depth, 5)


if __name__ == "__main__":
    unittest.main()
