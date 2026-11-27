"""Unit tests for Hardware RTL Formal Equivalence Checking (AIG Miter + SAT)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_rtl_aig_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRtlAigEquivalence(unittest.TestCase):
    def test_rca_and_cla_formally_equivalent(self) -> None:
        for w in (2, 3, 4):
            res = poc.check_rtl_equivalence(w, inject_bug=False)
            self.assertTrue(res["equivalent"])
            self.assertIsNone(res["counterexample"])
            self.assertGreater(res["strash_hits"], 0)

    def test_injected_rtl_bug_produces_concrete_counterexample(self) -> None:
        res = poc.check_rtl_equivalence(4, inject_bug=True)
        self.assertFalse(res["equivalent"])
        self.assertIsNotNone(res["counterexample"])


if __name__ == "__main__":
    unittest.main()
