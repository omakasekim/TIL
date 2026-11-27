"""Unit tests for Bravyi-Kitaev 15-to-1 Magic State Distillation."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("quantum_msd_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMagicStateDistillation(unittest.TestCase):
    def test_reed_muller_detects_all_weight_1_and_weight_2_errors(self) -> None:
        # Distance d = 3 => every single-qubit and two-qubit Z-error must yield non-zero syndrome
        for i in range(15):
            e1 = [0] * 15
            e1[i] = 1
            ok, _ = poc.simulate_15_to_1_round(e1)
            self.assertFalse(ok)
            for j in range(i + 1, 15):
                e2 = [0] * 15
                e2[i] = 1
                e2[j] = 1
                ok2, _ = poc.simulate_15_to_1_round(e2)
                self.assertFalse(ok2)

    def test_monte_carlo_matches_analytical_cubic_suppression(self) -> None:
        rng = random.Random(2026)
        res = poc.monte_carlo_distillation(p_in=0.05, trials=40000, rng=rng)
        self.assertLess(res["emp_p_out"], 0.01)
        self.assertAlmostEqual(res["emp_p_out"], res["exact_p_out"], delta=0.0025)
        factory = poc.simulate_multilevel_factory(p_phys=0.01, levels=3)
        self.assertLess(factory[2]["p_out"], 1e-20)


if __name__ == "__main__":
    unittest.main()
