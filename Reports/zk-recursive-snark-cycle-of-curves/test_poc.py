"""Unit tests for Recursive SNARKs & Cycle of Elliptic Curves PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from dataclasses import replace
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_cycle_curves_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCycleOfCurves(unittest.TestCase):
    def test_2cycle_orders_are_swapped_primes(self) -> None:
        e1, e2 = poc.find_curve_2cycle(start_p=191)
        self.assertEqual(e1.order, e2.p)
        self.assertEqual(e2.order, e1.p)
        self.assertNotEqual(e1.p, e2.p)
        self.assertTrue(e1.is_on_curve(e1.generator))
        self.assertTrue(e2.is_on_curve(e2.generator))
        self.assertIsNone(e1.mul(e1.order, e1.generator))
        self.assertIsNone(e2.mul(e2.order, e2.generator))

    def test_orders_match_a_direct_point_count(self) -> None:
        for curve in poc.find_curve_2cycle(start_p=191):
            affine = sum((y * y - x**3 - curve.b) % curve.p == 0 for x in range(curve.p) for y in range(curve.p))
            self.assertEqual(affine + 1, curve.order)

    def test_accumulator_may_pass_through_infinity(self) -> None:
        # About one step in 200 lands on the point at infinity, a valid accumulator value
        e1, e2 = poc.find_curve_2cycle(start_p=191)
        met_infinity = False
        for steps in range(1, 400):
            acc, ok = poc.run_cycle_ivc(e1, e2, steps)
            self.assertTrue(ok, steps)
            if acc.comm_e1 is None or acc.comm_e2 is None:
                met_infinity = True
                break
        self.assertTrue(met_infinity)

    def test_decider_rejects_a_wrong_accumulator(self) -> None:
        e1, e2 = poc.find_curve_2cycle(start_p=191)
        acc, _ = poc.run_cycle_ivc(e1, e2, steps=8)
        self.assertFalse(poc.decide(e1, e2, replace(acc, scalar_e1=acc.scalar_e1 + 1)))
        self.assertFalse(poc.decide(e1, e2, replace(acc, comm_e2=e2.add(acc.comm_e2, e2.generator))))

    def test_ivc_alternating_accumulation_verifies(self) -> None:
        e1, e2 = poc.find_curve_2cycle(start_p=191)
        acc, ok = poc.run_cycle_ivc(e1, e2, steps=16)
        self.assertTrue(ok)
        self.assertEqual(acc.step, 16)
        est = poc.estimate_verifier_constraints(256)
        self.assertGreater(est["non_native_constraints"], est["native_constraints"] * 10)


if __name__ == "__main__":
    unittest.main()
