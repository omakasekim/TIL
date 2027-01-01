"""Unit tests for PhD-Y2: Megatron-LM 1D Tensor Parallelism."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("ml_megatron_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMegatronTensorParallelism(unittest.TestCase):
    def test_exact_forward_and_backward_equivalence_for_tp_2_4_8(self) -> None:
        rng = random.Random(101)
        X = [[rng.uniform(-1.0, 1.0) for _ in range(8)] for _ in range(4)]
        W1 = [[rng.uniform(-0.5, 0.5) for _ in range(16)] for _ in range(8)]
        W2 = [[rng.uniform(-0.5, 0.5) for _ in range(8)] for _ in range(16)]
        dY = [[rng.uniform(-1.0, 1.0) for _ in range(8)] for _ in range(4)]

        ref_Y, ref_dX, ref_dW1, ref_dW2 = poc.single_gpu_mlp_fwd_bwd(X, W1, W2, dY)
        for tp in (2, 4, 8):
            Y, dX, dW1, dW2, ar = poc.megatron_tp_mlp_fwd_bwd(X, W1, W2, dY, tp=tp)
            self.assertEqual(ar, 2)  # 1 fwd (row-parallel) + 1 bwd (col-parallel)
            self.assertLess(poc.max_abs_diff(ref_Y, Y), 1e-12)
            self.assertLess(poc.max_abs_diff(ref_dX, dX), 1e-12)
            self.assertLess(poc.max_abs_diff(ref_dW1, dW1), 1e-12)
            self.assertLess(poc.max_abs_diff(ref_dW2, dW2), 1e-12)

    def test_benchmark_checks_every_reported_tp(self) -> None:
        res = poc.run_benchmarks()["numerical_verification"]
        self.assertEqual(set(res), {"TP=2", "TP=4", "TP=8"})
        for row in res.values():
            self.assertLess(max(row["Y_err"], row["dX_err"], row["dW1_err"], row["dW2_err"]), 1e-15)


if __name__ == "__main__":
    unittest.main()
