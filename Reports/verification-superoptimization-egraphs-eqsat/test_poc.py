"""Unit tests for PhD-Y2: Superoptimization via E-Graphs & Equality Saturation."""

from __future__ import annotations

import importlib.util
import random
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

    def test_benchmarks_saturate_with_canonical_nodes(self) -> None:
        x, two = poc.Expr("x"), poc.Expr("2")
        doubled = poc.Expr("mul", (x, two))
        for expr in (poc.Expr("div", (doubled, two)), poc.Expr("div", (poc.Expr("mul", (doubled, two)), two))):
            eg = poc.EGraph()
            eg.add_expr(expr)
            # Fewer than 10 iterations means a fixpoint, not an exhausted budget
            self.assertLess(eg.saturate(poc.standard_superopt_rules(), max_iters=10), 10)
            nodes = [n for members in eg.classes.values() for n in members]
            self.assertEqual(len(nodes), len({eg.canonicalize(n) for n in nodes}))

    def test_rounding_division_is_not_reassociated(self) -> None:
        # (x * y) / z and x * (y / z) differ for x = 3, y = 1, z = 2 (1 and 0).
        x, y, z = poc.Expr("x"), poc.Expr("y"), poc.Expr("z")
        expr = poc.Expr(
            "sub",
            (poc.Expr("div", (poc.Expr("mul", (x, y)), z)), poc.Expr("mul", (x, poc.Expr("div", (y, z))))),
        )
        eg = poc.EGraph()
        root = eg.add_expr(expr)
        eg.saturate(poc.standard_superopt_rules(), max_iters=6, max_nodes=300)
        self.assertNotEqual(eg.extract(root)[0], poc.Expr("0"))

    def test_extracted_expressions_compute_the_same_values(self) -> None:
        def value(e: poc.Expr, env: dict[str, int]) -> int:
            if not e.args:
                return env[e.op] if e.op in env else int(e.op)
            a, b = (value(arg, env) for arg in e.args)
            if e.op == "div":
                quotient = abs(a) // abs(b)
                return quotient if (a < 0) == (b < 0) else -quotient
            return {"add": a + b, "sub": a - b, "mul": a * b, "shl": a << max(b, 0)}[e.op]

        rng = random.Random(8)

        def build(depth: int) -> poc.Expr:
            if depth == 0 or rng.random() < 0.2:
                return poc.Expr(rng.choice(["x", "y", "1", "2"]))
            return poc.Expr(rng.choice(["mul", "div", "div", "add"]), (build(depth - 1), build(depth - 1)))

        for _ in range(250):
            expr = build(3)
            eg = poc.EGraph()
            root = eg.add_expr(expr)
            eg.saturate(poc.standard_superopt_rules(), max_iters=5, max_nodes=120)
            best, _ = eg.extract(root)
            for x in range(-5, 6):
                for y in range(-5, 6):
                    env = {"x": x, "y": y}
                    try:
                        expected = value(expr, env)
                    except ZeroDivisionError:
                        continue
                    self.assertEqual(value(best, env), expected, (str(expr), str(best), env))


if __name__ == "__main__":
    unittest.main()
