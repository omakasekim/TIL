"""Unit tests for PhD-Y2: Separation Logic Symbolic Heap Entailment & Frame Inference."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_seplogic_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSeparationLogic(unittest.TestCase):
    def test_inductive_list_folding_and_frame_inference(self) -> None:
        lhs = poc.SymbolicHeap(
            spatial=(
                poc.PointsTo("x", "y"),
                poc.PointsTo("y", "z"),
                poc.ListSeg("z", poc.NIL),
                poc.PointsTo("k", "v"),
            )
        )
        rhs = poc.SymbolicHeap(spatial=(poc.ListSeg("x", poc.NIL),))
        res = poc.infer_frame(lhs, rhs)
        self.assertTrue(res.valid)
        self.assertEqual(res.frame, (poc.PointsTo("k", "v"),))

        # Exact entailment rejects leftover heap cell (memory leak detection)
        exact = poc.verify_entailment_exact(lhs, rhs)
        self.assertFalse(exact.valid)
        self.assertEqual(exact.reason, "non_empty_frame_leak")

    def test_aliasing_contradiction_detected_as_unsat(self) -> None:
        # x = y /\ x |-> a * y |-> b is unsatisfiable under separating conjunction!
        heap = poc.SymbolicHeap(
            eqs=(("x", "y"),),
            spatial=(poc.PointsTo("x", "a"), poc.PointsTo("y", "b")),
        )
        self.assertTrue(poc.is_unsat(heap))

    def test_symbolic_free_prevents_double_free(self) -> None:
        heap = poc.SymbolicHeap(spatial=(poc.PointsTo("p", "1"), poc.PointsTo("q", "2")))
        ok1, heap2 = poc.symbolic_exec_free(heap, "p")
        self.assertTrue(ok1)
        self.assertEqual(len(heap2.spatial), 1)
        # Second free(p) must fail (use-after-free / double-free caught!)
        ok2, _ = poc.symbolic_exec_free(heap2, "p")
        self.assertFalse(ok2)


if __name__ == "__main__":
    unittest.main()
