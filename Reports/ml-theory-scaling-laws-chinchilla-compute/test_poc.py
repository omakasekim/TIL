"""Unit tests for Chinchilla Compute-Optimal Scaling Laws PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_chinchilla_scaling_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestChinchillaScalingLaws(unittest.TestCase):
    def test_kkt_analytic_matches_numerical_golden_section(self) -> None:
        for exp in (19, 21, 23):
            c = 10.0 ** exp
            n_an, d_an, l_an = poc.chinchilla_analytic_optimum(c)
            n_num, d_num, l_num = poc.golden_section_isoflop_min(c)
            self.assertAlmostEqual(6.0 * n_an * d_an / c, 1.0, places=9)
            self.assertLess(abs(n_an - n_num) / n_an, 1e-6)
            self.assertAlmostEqual(l_an, l_num, places=7)

    def test_chinchilla_strictly_beats_suboptimal_regimes_at_fixed_compute(self) -> None:
        c = 1e22
        _, _, l_opt = poc.regime_allocation(c, "chinchilla")
        _, _, l_kap = poc.regime_allocation(c, "kaplan_overparam")
        _, _, l_inf = poc.regime_allocation(c, "inference_overtrained")
        self.assertLess(l_opt, l_kap)
        self.assertLess(l_opt, l_inf)

    def test_isoflop_bowl_is_nearly_symmetric_around_the_optimum(self) -> None:
        small = poc.isoflop_penalty(1e22, 0.25)
        large = poc.isoflop_penalty(1e22, 4.0)
        self.assertAlmostEqual(large, 0.0405, places=4)
        self.assertAlmostEqual(small, 0.0429, places=4)
        self.assertGreater(small, large)
        self.assertAlmostEqual(poc.isoflop_penalty(1e22, 1.0), 0.0, places=12)


if __name__ == "__main__":
    unittest.main()
