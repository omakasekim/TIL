"""Unit tests for ML Theory (Neural Tangent Kernel & Lazy Training)."""

from __future__ import annotations

import importlib.util
import math
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_ntk_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestNeuralTangentKernel(unittest.TestCase):
    def test_wider_network_converges_to_analytic_ntk_and_drifts_less(self) -> None:
        xs = [[math.cos(2.0 * math.pi * i / 6), math.sin(2.0 * math.pi * i / 6)] for i in range(6)]
        ys = [math.sin(2.0 * math.pi * i / 6) for i in range(6)]
        theta_inf = poc.analytic_relu_ntk(xs)

        narrow = poc.TwoLayerNtkNet(2, 16, random.Random(7))
        wide = poc.TwoLayerNtkNet(2, 512, random.Random(7))

        k0_n = narrow.empirical_ntk(xs)
        k0_w = wide.empirical_ntk(xs)
        self.assertLess(poc._rel_frob_diff(k0_w, theta_inf), poc._rel_frob_diff(k0_n, theta_inf))

        for _ in range(15):
            narrow.gd_step(xs, ys, lr=0.3)
            wide.gd_step(xs, ys, lr=0.3)

        drift_n = poc._rel_frob_diff(narrow.empirical_ntk(xs), k0_n)
        drift_w = poc._rel_frob_diff(wide.empirical_ntk(xs), k0_w)
        self.assertLess(drift_w, drift_n)

    def test_reported_end_loss_is_after_the_last_step(self) -> None:
        xs = [[math.cos(math.pi * i / 4), math.sin(math.pi * i / 4)] for i in range(8)]
        ys = [math.sin(math.pi * i / 2) for i in range(8)]
        net = poc.TwoLayerNtkNet(2, 16, random.Random(2026 + 16))
        for _ in range(25):
            net.gd_step(xs, ys, lr=0.4)
        after = sum(0.5 * (net.forward(x) - y) ** 2 for x, y in zip(xs, ys)) / 8
        self.assertEqual(poc.run_benchmark_and_charts()["benchmarks"]["m=16"]["loss_end"], round(after, 4))


if __name__ == "__main__":
    unittest.main()
