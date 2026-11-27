"""Unit tests for Constrained Horn Clauses (CHC) & ICE Invariant Synthesis PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_chc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCHCSynthesis(unittest.TestCase):
    def test_synthesizes_safe_invariants_and_refutes_unsafe(self) -> None:
        res = poc.run_benchmarks()
        by_name = {r["name"]: r for r in res["benchmarks"]}
        self.assertEqual(by_name["lockstep_eq"]["status"], "SAFE")
        self.assertEqual(by_name["sum_conservation"]["status"], "SAFE")
        self.assertEqual(by_name["bounded_gap"]["status"], "SAFE")
        self.assertEqual(by_name["unsafe_overflow"]["status"], "UNSAFE")


if __name__ == "__main__":
    unittest.main()
