"""Unit tests for ML Theory (PAC, VC-Dimension & Rademacher Bounds)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_pac_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPacRademacher(unittest.TestCase):
    def test_rademacher_tighter_than_vc_and_bounds_empirical_gap(self) -> None:
        rng = random.Random(123)
        d = 10
        w_true = poc._sample_unit_sphere(d, rng)
        train = poc.generate_dataset(400, d, w_true, 0.05, rng)
        test = poc.generate_dataset(1000, d, w_true, 0.05, rng)
        w_hat = poc.train_linear_erm(train, d)
        gap = abs(poc.zero_one_error(w_hat, test) - poc.zero_one_error(w_hat, train))
        rad = poc.empirical_rademacher_bound([x for x, _ in train], rng=rng)
        vc = poc.vc_generalization_bound(d + 1, 400)
        self.assertLess(gap, rad)
        self.assertLess(rad, vc)


if __name__ == "__main__":
    unittest.main()
