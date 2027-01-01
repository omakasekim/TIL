"""Unit tests for VQE Ansatz & Barren Plateaus PoC."""

from __future__ import annotations

import importlib.util
import itertools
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

    def test_sampled_gradient_variance_matches_exact_average(self) -> None:
        # The squared gradient is a trigonometric polynomial of degree <= 2 in each angle,
        # so averaging over 3 equally spaced points per angle gives the exact variance.
        grid = [2.0 * math.pi * k / 3.0 for k in range(3)]
        for n in (2, 3):
            grads = []
            for theta in itertools.product(grid, repeat=2 * n):
                plus = poc.run_hea_circuit(n, 2, (theta[0] + math.pi / 2, *theta[1:]))
                minus = poc.run_hea_circuit(n, 2, (theta[0] - math.pi / 2, *theta[1:]))
                grads.append(
                    (
                        0.5 * (poc.cost_global_zero(plus) - poc.cost_global_zero(minus)),
                        0.5 * (poc.cost_local_z(plus, n) - poc.cost_local_z(minus, n)),
                    )
                )
            for sampled, values in zip(poc.measure_barren_plateau(n), zip(*grads)):
                mean = sum(values) / len(values)
                exact = sum((g - mean) ** 2 for g in values) / len(values)
                self.assertAlmostEqual(sampled / exact, 1.0, delta=0.1)


if __name__ == "__main__":
    unittest.main()
