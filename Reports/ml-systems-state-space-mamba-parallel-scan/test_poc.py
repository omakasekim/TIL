"""Unit tests for Selective State Space Models (Mamba) & Blelloch Parallel Scan."""

from __future__ import annotations

import importlib.util
import random
import sys
import time
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("ml_mamba_scan_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMambaParallelScan(unittest.TestCase):
    def test_blelloch_scan_matches_sequential_ssm_to_machine_precision(self) -> None:
        rng = random.Random(77)
        xs = [rng.uniform(-1.5, 1.5) for _ in range(128)]
        a_diag = [-0.4, -1.0, -2.0, -3.5]
        w_b = [0.2, -0.3, 0.5, -0.1]
        w_c = [0.6, 0.1, -0.4, 0.3]
        a_bars, b_xs, cs = poc.selective_ssm_discretize(xs, a_diag, 0.5, -0.2, w_b, w_c)
        y_seq = poc.ssm_forward_sequential(a_bars, b_xs, cs)
        y_scan, depth = poc.ssm_forward_parallel_scan(a_bars, b_xs, cs)
        self.assertEqual(depth, 14)  # 2 * log2(128) = 14
        max_diff = max(abs(a - b) for a, b in zip(y_seq, y_scan))
        self.assertLess(max_diff, 1e-11)

    def test_mamba_linear_scaling_beats_quadratic_attention_at_long_context(self) -> None:
        res = poc.run_benchmarks()
        last = res["benchmarks"][-1]
        self.assertEqual(last["seq_len"], 1024)
        self.assertGreater(last["speedup_vs_attn"], 5.0)

    def test_mamba_time_includes_the_discretization(self) -> None:
        real = poc.selective_ssm_discretize

        def slow(*args: object) -> object:
            time.sleep(0.01)
            return real(*args)

        poc.selective_ssm_discretize = slow
        try:
            rows = poc.run_benchmarks()["benchmarks"]
        finally:
            poc.selective_ssm_discretize = real
        for row in rows:
            self.assertGreaterEqual(row["ssm_seq_ms"], 10.0)
            self.assertGreaterEqual(row["ssm_scan_ms"], 10.0)


if __name__ == "__main__":
    unittest.main()
