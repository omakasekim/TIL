"""Unit tests for Master's Year 2: LoRA Low-Rank Adaptation."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("lora_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLoRAAdaptation(unittest.TestCase):
    def test_lora_converges_and_merges_with_zero_inference_error(self) -> None:
        rng = random.Random(3)
        d, n = 12, 36
        x = [[rng.gauss(0, 1) for _ in range(d)] for _ in range(n)]
        w0 = [[rng.gauss(0, 0.2) for _ in range(d)] for _ in range(d)]
        u = [[rng.gauss(0, 0.4) for _ in range(2)] for _ in range(d)]
        v = [[rng.gauss(0, 0.4) for _ in range(d)] for _ in range(2)]
        dw = poc.matmul(u, v)
        y = poc.matmul(x, [[w0[i][j] + dw[i][j] for j in range(d)] for i in range(d)])
        base_mse = poc.mse_loss(poc.matmul(x, w0), y)
        _, _, final_mse, merge_err = poc.train_lora_adapter(x, y, w0, rank=2, steps=100, lr=0.25, seed=9)
        self.assertLess(final_mse, base_mse * 0.15)
        self.assertLess(merge_err, 1e-12)

    def test_lora_r8_cuts_4096_layer_memory_256x(self) -> None:
        full = poc.projection_layer_memory_mb(4096, None)
        lora = poc.projection_layer_memory_mb(4096, 8)
        self.assertAlmostEqual(full["adamw_state_mb"] / lora["adamw_state_mb"], 256.0, places=1)


if __name__ == "__main__":
    unittest.main()
