"""Unit tests for Neural Network CROWN / IBP Formal Verification PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_crown_ibp_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCrownIBPBounds(unittest.TestCase):
    def test_soundness_contains_all_monte_carlo_perturbations(self) -> None:
        layers = poc.make_mlp([4, 8, 8, 2], seed=123)
        rng = random.Random(456)
        x0 = [0.2, -0.4, 0.5, -0.1]
        eps = 0.15

        _, ilo, ihi = poc.ibp_bounds(layers, x0, eps)
        cilo, cihi = poc.crown_ibp_bounds(layers, x0, eps)
        clo, chi = poc.crown_full_bounds(layers, x0, eps)

        # Sample 100 random perturbed points inside B_inf(x0, eps)
        for _ in range(100):
            xp = [v + rng.uniform(-eps, eps) for v in x0]
            out = poc.forward_mlp(layers, xp)
            for j, val in enumerate(out):
                self.assertGreaterEqual(val, ilo[j] - 1e-9)
                self.assertLessEqual(val, ihi[j] + 1e-9)
                self.assertGreaterEqual(val, cilo[j] - 1e-9)
                self.assertLessEqual(val, cihi[j] + 1e-9)
                self.assertGreaterEqual(val, clo[j] - 1e-9)
                self.assertLessEqual(val, chi[j] + 1e-9)

    def test_crown_tighter_than_ibp(self) -> None:
        layers = poc.make_mlp([6, 12, 12, 3], seed=99)
        x0 = [0.1, -0.2, 0.3, -0.4, 0.2, 0.0]
        eps = 0.1
        _, ilo, ihi = poc.ibp_bounds(layers, x0, eps)
        clo, chi = poc.crown_full_bounds(layers, x0, eps)
        ibp_width = sum(u - l for l, u in zip(ilo, ihi))
        crown_width = sum(u - l for l, u in zip(clo, chi))
        self.assertLess(crown_width, ibp_width)


if __name__ == "__main__":
    unittest.main()
