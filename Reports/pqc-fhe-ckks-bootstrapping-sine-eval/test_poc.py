"""Unit tests for CKKS FHE Bootstrapping PoC."""

from __future__ import annotations

import importlib.util
import math
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_ckks_boot_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCKKSBootstrapping(unittest.TestCase):
    def test_canonical_embedding_roundtrip(self) -> None:
        slots = [complex(0.1 * i, -0.05 * i) for i in range(1, 5)]
        coeffs = poc.slots_to_coeffs(slots)
        recovered = poc.coeffs_to_slots(coeffs)
        for a, b in zip(slots, recovered):
            self.assertAlmostEqual(a.real, b.real, places=10)
            self.assertAlmostEqual(a.imag, b.imag, places=10)

    def test_bootstrap_removes_modraise_wraparound(self) -> None:
        rng = random.Random(123)
        slots = [complex(rng.uniform(-0.001, 0.001), rng.uniform(-0.001, 0.001)) for _ in range(4)]
        wrap_ints = [-3, 2, -1, 3, 0, -2, 1, 2]
        _, err_low, _, _ = poc.ckks_bootstrap_pipeline(slots, wrap_ints, degree=11, double_angle_r=0, bound_k=4.0)
        _, err_high, _, _ = poc.ckks_bootstrap_pipeline(slots, wrap_ints, degree=21, double_angle_r=3, bound_k=4.0)
        self.assertLess(err_high, 1e-6)
        self.assertLess(err_high, err_low)

    def test_paterson_stockmeyer_value_depth_and_mult_count(self) -> None:
        rng = random.Random(7)
        for degree in range(1, 40):
            coeffs = [rng.uniform(-1.0, 1.0) for _ in range(degree + 1)]
            x = rng.uniform(-4.0, 4.0)
            direct = sum(c * math.cos(j * math.acos(x / 4.0)) for j, c in enumerate(coeffs))
            value, depth, mults = poc.eval_chebyshev_paterson_stockmeyer(x, coeffs, 4.0)
            self.assertAlmostEqual(value, direct, places=10)
            self.assertLessEqual(depth, math.ceil(math.log2(degree + 1)) + 1, degree)
            if degree >= 8:
                self.assertLess(mults, degree - 1)  # the plain recurrence needs degree - 1


if __name__ == "__main__":
    unittest.main()
