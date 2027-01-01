"""Unit tests for PhD-Y2: Separation Logic Symbolic Heap Entailment & Frame Inference."""

from __future__ import annotations

import importlib.util
import itertools
import random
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

    def test_cells_that_may_form_a_cycle_are_not_folded(self) -> None:
        # x |-> y and x |-> x both satisfy the left side; only the first is a segment ls(x, y).
        one_cell = poc.SymbolicHeap(spatial=(poc.PointsTo("x", "y"),))
        goal = poc.SymbolicHeap(spatial=(poc.ListSeg("x", "y"),))
        self.assertFalse(poc.infer_frame(one_cell, goal).valid)
        distinct = poc.SymbolicHeap(neqs=(("x", "y"),), spatial=one_cell.spatial)
        self.assertTrue(poc.verify_entailment_exact(distinct, goal).valid)
        # ls(x, z) * z |-> y: y may be a cell inside ls(x, z), unless y is nil.
        for end, expected in (("y", False), (poc.NIL, True)):
            lhs = poc.SymbolicHeap(neqs=(("z", end),), spatial=(poc.ListSeg("x", "z"), poc.PointsTo("z", end)))
            rhs = poc.SymbolicHeap(spatial=(poc.ListSeg("x", end),))
            self.assertEqual(poc.verify_entailment_exact(lhs, rhs).valid, expected, end)

    def test_segments_take_part_in_contradictions(self) -> None:
        # A non-empty segment owns its first cell.
        clash = poc.SymbolicHeap(neqs=(("x", "y"),), spatial=(poc.ListSeg("x", "y"), poc.PointsTo("x", "z")))
        self.assertTrue(poc.is_unsat(clash))
        from_nil = poc.SymbolicHeap(neqs=(("x", poc.NIL),), spatial=(poc.ListSeg(poc.NIL, "x"),))
        self.assertTrue(poc.is_unsat(from_nil))

    def test_empty_segments_are_recognised(self) -> None:
        emp = poc.SymbolicHeap()
        self.assertTrue(poc.verify_entailment_exact(poc.SymbolicHeap(spatial=(poc.ListSeg("x", "x"),)), emp).valid)
        # x is already owned, so ls(x, y) is empty and x = y follows.
        lhs = poc.SymbolicHeap(spatial=(poc.PointsTo("x", "z"), poc.ListSeg("x", "y")))
        rhs = poc.SymbolicHeap(eqs=(("x", "y"),), spatial=(poc.PointsTo("y", "z"),))
        self.assertTrue(poc.verify_entailment_exact(lhs, rhs).valid)

    def test_proved_entailments_hold_in_every_small_heap(self) -> None:
        names = (poc.NIL, "x", "y")
        stacks = [{poc.NIL: 0, "x": x, "y": y} for x in range(3) for y in range(3)]
        cells = range(1, 4)
        heaps = [
            dict(zip(dom, values))
            for size in range(4)
            for dom in itertools.combinations(cells, size)
            for values in itertools.product(range(4), repeat=size)
        ]

        def describes(atoms: tuple, stack: dict, heap: dict) -> bool:
            left = dict(heap)
            for atom in atoms:
                cur, end = stack[atom.src], stack[atom.dst]
                if isinstance(atom, poc.PointsTo):
                    if left.pop(cur, None) != end:
                        return False
                else:
                    while cur != end:
                        if cur not in left:
                            return False
                        cur = left.pop(cur)
            return not left

        rng = random.Random(11)
        proved = 0
        for _ in range(1500):
            sides = [
                tuple(
                    rng.choice((poc.PointsTo, poc.ListSeg))(rng.choice(names), rng.choice(names))
                    for _ in range(rng.randint(1, 2))
                )
                for _ in range(2)
            ]
            neqs = ((rng.choice(names), rng.choice(names)),) if rng.random() < 0.6 else ()
            lhs = poc.SymbolicHeap(neqs=neqs, spatial=sides[0])
            res = poc.infer_frame(lhs, poc.SymbolicHeap(spatial=sides[1]))
            models = [
                (st, hp)
                for st in stacks
                if all(st[a] != st[b] for a, b in neqs)
                for hp in heaps
                if describes(lhs.spatial, st, hp)
            ]
            if poc.is_unsat(lhs):
                self.assertEqual(models, [], lhs)
            elif res.valid:
                proved += 1
                for st, hp in models:
                    self.assertTrue(describes(sides[1] + res.frame, st, hp), (lhs, sides[1], res.frame))
        self.assertGreater(proved, 10)


if __name__ == "__main__":
    unittest.main()
