"""Unit tests for PhD-Y2: Superoptimization via E-Graphs & Equality Saturation."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_eqsat_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestEGraphsEqSat(unittest.TestCase):
    def test_classic_phase_ordering_avoided(self) -> None:
        # (a * 2) / 2: greedy strength reduction turns a*2 -> a<<1 and gets stuck!
        # Equality saturation keeps BOTH a*2 and a<<1 in the same e-class and extracts `a`!
        expr = poc.Expr("div", (poc.Expr("mul", (poc.Expr("a"), poc.Expr("2"))), poc.Expr("2")))
        eg = poc.EGraph()
        root = eg.add_expr(expr)
        eg.saturate(poc.standard_superopt_rules(), max_iters=10)
        opt, cost = eg.extract(root)
        self.assertEqual(opt, poc.Expr("a"))
        self.assertEqual(cost, 1)

    def test_strength_reduction_mul_by_2_to_shl(self) -> None:
        expr = poc.Expr("mul", (poc.Expr("x"), poc.Expr("2")))
        eg = poc.EGraph()
        root = eg.add_expr(expr)
        eg.saturate(poc.standard_superopt_rules(), max_iters=6)
        opt, cost = eg.extract(root)
        self.assertEqual(opt.op, "shl")
        self.assertLess(cost, poc.expr_cost(expr))

    def test_congruence_closure_merges_parent_nodes(self) -> None:
        eg = poc.EGraph()
        a = eg.add(poc.ENode("a"))
        b = eg.add(poc.ENode("b"))
        fa = eg.add(poc.ENode("f", (a,)))
        fb = eg.add(poc.ENode("f", (b,)))
        self.assertNotEqual(eg.find(fa), eg.find(fb))
        eg.union(a, b)
        eg.rebuild()
        self.assertEqual(eg.find(fa), eg.find(fb))


if __name__ == "__main__":
    unittest.main()
