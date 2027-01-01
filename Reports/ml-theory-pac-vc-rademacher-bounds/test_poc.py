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

    def test_rademacher_bound_covers_ramp_loss_but_not_zero_one_error(self) -> None:
        res = poc.zero_one_gap_when_dimension_exceeds_samples()
        self.assertGreater(res["zero_one_gap"], res["rademacher_bound"])
        self.assertLess(res["ramp_gap"], res["rademacher_bound"])
        self.assertLess(res["zero_one_gap"], res["vc_bound"])

    def test_ramp_loss_upper_bounds_zero_one_error(self) -> None:
        data = [([1.0, 0.0], 1), ([0.5, 0.0], 1), ([0.5, 0.0], -1), ([0.0, 1.0], -1)]
        w = [1.0, 0.0]
        self.assertAlmostEqual(poc.ramp_loss(w, data), (0.0 + 0.5 + 1.0 + 1.0) / 4.0)
        self.assertGreaterEqual(poc.ramp_loss(w, data), poc.zero_one_error(w, data))


if __name__ == "__main__":
    unittest.main()
