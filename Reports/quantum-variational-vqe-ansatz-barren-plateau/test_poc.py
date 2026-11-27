"""Unit tests for VQE Ansatz & Barren Plateaus PoC."""

from __future__ import annotations

import importlib.util
import math
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_vqe_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestVQEBarrenPlateau(unittest.TestCase):
    def test_vqe_converges_to_exact_ising_ground_state(self) -> None:
        _, final_e = poc.run_vqe_ising(steps=60, lr=0.4, seed=42)
        self.assertAlmostEqual(final_e, -math.sqrt(2.0), places=3)

    def test_global_cost_vanishes_faster_than_local_cost(self) -> None:
        var_g2, var_l2 = poc.measure_barren_plateau(2, depth=2, samples=40, seed=42)
        var_g7, var_l7 = poc.measure_barren_plateau(7, depth=2, samples=40, seed=42)
        self.assertLess(var_g7, var_g2 * 0.1)
        self.assertGreater(var_l7, var_g7 * 5.0)


if __name__ == "__main__":
    unittest.main()
