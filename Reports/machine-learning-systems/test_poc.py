"""Unit tests for Graduate Module 07: ML Systems (Autograd, FlashAttention, INT8)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("g07_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGraduateMLSystems(unittest.TestCase):
    def test_autograd_matches_numerical_gradient(self) -> None:
        self.assertLess(poc.verify_autograd_vs_finite_diff(), 1e-6)

    def test_flash_attention_matches_standard_numerically(self) -> None:
        rng = random.Random(3)
        q = [[rng.uniform(-1, 1) for _ in range(4)] for _ in range(24)]
        k = [[rng.uniform(-1, 1) for _ in range(4)] for _ in range(24)]
        v = [[rng.uniform(-1, 1) for _ in range(4)] for _ in range(24)]
        o1, mem1 = poc.standard_attention(q, k, v)
        o2, mem2 = poc.flash_attention_tiled(q, k, v, tile=6)
        diff = max(abs(o1[i][c] - o2[i][c]) for i in range(24) for c in range(4))
        self.assertLess(diff, 1e-12)
        self.assertLess(mem2, mem1)

    def test_int8_quantization_high_sqnr(self) -> None:
        rng = random.Random(5)
        res = poc.quantize_dequantize_int8([rng.gauss(0, 1) for _ in range(2048)])
        self.assertGreater(res["sqnr_db"], 35.0)
        self.assertGreater(res["compression_x"], 3.9)

    def test_backward_on_a_deep_graph(self) -> None:
        x = poc.Value(0.5)
        total = poc.Value(0.0)
        for _ in range(3000):
            total = total + x * x
        total.backward()
        self.assertAlmostEqual(x.grad, 3000 * 2 * 0.5)


if __name__ == "__main__":
    unittest.main()
