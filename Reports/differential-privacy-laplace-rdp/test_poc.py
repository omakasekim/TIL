"""Unit tests for Differential Privacy (Laplace & RDP Accountant)."""

from __future__ import annotations

import importlib.util
import math
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_dp_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDifferentialPrivacy(unittest.TestCase):
    def test_rdp_tighter_than_advanced_and_basic(self) -> None:
        sigma = 20.0
        delta = 1e-5
        for k in (100, 250, 500):
            eps0 = poc.gaussian_single_eps(sigma, delta / (2.0 * k))
            b = poc.compose_basic(k, eps0)
            a = poc.compose_advanced(k, eps0, delta / 2.0)
            r = poc.compose_rdp_gaussian(k, sigma, delta)
            self.assertLess(r, a)
            self.assertLess(a, b)

    def test_laplace_empirical_rmse_close_to_theory(self) -> None:
        rng = random.Random(7)
        eps = 1.0
        errs = [(poc.laplace_mechanism(50.0, 1.0, eps, rng) - 50.0) ** 2 for _ in range(4000)]
        emp_rmse = math.sqrt(sum(errs) / len(errs))
        theo_rmse = math.sqrt(2.0) / eps
        self.assertAlmostEqual(emp_rmse, theo_rmse, delta=0.12)


if __name__ == "__main__":
    unittest.main()
