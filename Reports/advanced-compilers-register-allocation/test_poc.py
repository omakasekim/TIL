"""Unit tests for Year 4 Module 01: Register Allocation."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_01_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRegisterAllocation(unittest.TestCase):
    def test_chaitin_briggs_valid_coloring_and_monotone_spills(self) -> None:
        insts = poc.build_synthetic_ir(n_vars=24, n_insts=100, seed=7)
        live_in, live_out = poc.compute_liveness(insts)
        graph, weights = poc.build_interference_graph(insts, live_in, live_out)

        r2 = poc.chaitin_briggs_allocate(graph, weights, k_regs=2)
        r8 = poc.chaitin_briggs_allocate(graph, weights, k_regs=8)
        self.assertTrue(poc.verify_coloring(graph, r2.coloring, 2))
        self.assertTrue(poc.verify_coloring(graph, r8.coloring, 8))
        self.assertLessEqual(len(r8.spilled), len(r2.spilled))

    def test_zero_spills_when_k_exceeds_vars(self) -> None:
        insts = poc.build_synthetic_ir(n_vars=12, n_insts=40, seed=3)
        live_in, live_out = poc.compute_liveness(insts)
        graph, weights = poc.build_interference_graph(insts, live_in, live_out)
        intervals = poc.compute_live_intervals(insts, live_in, live_out, weights)

        cb = poc.chaitin_briggs_allocate(graph, weights, k_regs=12)
        ls = poc.linear_scan_allocate(intervals, k_regs=12)
        self.assertEqual(len(cb.spilled), 0)
        self.assertEqual(len(ls.spilled), 0)

    def test_chaitin_briggs_beats_linear_scan_on_spill_cost(self) -> None:
        insts = poc.build_synthetic_ir(n_vars=28, n_insts=120, seed=42)
        live_in, live_out = poc.compute_liveness(insts)
        graph, weights = poc.build_interference_graph(insts, live_in, live_out)
        intervals = poc.compute_live_intervals(insts, live_in, live_out, weights)

        cb = poc.chaitin_briggs_allocate(graph, weights, k_regs=6)
        ls = poc.linear_scan_allocate(intervals, k_regs=6)
        self.assertLessEqual(cb.spill_cost, ls.spill_cost)


if __name__ == "__main__":
    unittest.main()
