"""Unit tests for Ring Attention & Context Parallelism with Online Softmax."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("ml_ring_attn_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRingAttention(unittest.TestCase):
    def test_ring_attention_exact_equivalence_across_ring_sizes(self) -> None:
        rng = random.Random(101)
        seq_len, d = 32, 8
        q = [[rng.uniform(-1.0, 1.0) for _ in range(d)] for _ in range(seq_len)]
        k = [[rng.uniform(-1.0, 1.0) for _ in range(d)] for _ in range(seq_len)]
        v = [[rng.uniform(-1.0, 1.0) for _ in range(d)] for _ in range(seq_len)]
        ref = poc.monolithic_causal_attention(q, k, v)
        for p in (2, 4, 8):
            out, meta = poc.ring_attention_causal(q, k, v, num_devices=p)
            err = max(abs(ref[i][c] - out[i][c]) for i in range(seq_len) for c in range(d))
            self.assertLess(err, 1e-11)
            self.assertGreater(meta["blocks_skipped_causal"], 0)

    def test_large_blocks_hide_communication_behind_compute(self) -> None:
        comp, comm, ov = poc.model_overlap_latency_ms(block_tokens=4096)
        self.assertGreater(comp, comm)
        self.assertEqual(ov, comp)

    def test_hidden_share_is_not_taken_from_rounded_times(self) -> None:
        # Compute / transfer = B / 750 for 300 TFLOPS and 400 GB/s
        self.assertEqual(poc.comm_hidden_pct(512), round(512 / 750 * 100.0, 1))
        self.assertEqual(poc.comm_hidden_pct(1024), 100.0)


if __name__ == "__main__":
    unittest.main()
