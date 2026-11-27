"""Unit tests for Master's Year 2: KV-Cache PagedAttention & CoW Prefix Sharing."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("paged_attn_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPagedAttention(unittest.TestCase):
    def test_paged_attention_slashes_waste_and_expands_batch_size(self) -> None:
        res = poc.run_fragmentation_benchmark(max_seq_len=2048, total_slots=32768, seed=7)
        self.assertGreater(res["contiguous_waste_pct"], 70.0)
        self.assertLess(res["paged_waste_pct"], 5.0)
        self.assertGreater(res["paged_max_batch"], res["contiguous_max_batch"] * 4)

    def test_cow_prefix_sharing_reduces_physical_blocks(self) -> None:
        mgr = poc.PagedKVManager(total_token_slots=4096, block_size=16)
        self.assertTrue(mgr.allocate_sequence(0, 256))
        before = mgr.allocated_token_slots()
        self.assertEqual(before, 256)
        self.assertTrue(mgr.fork_sequence_cow(0, 1, 32))
        self.assertTrue(mgr.fork_sequence_cow(0, 2, 32))
        # Shared 256 prompt + 32 + 32 private = 320 slots (vs 576 without CoW)
        self.assertEqual(mgr.allocated_token_slots(), 320)


if __name__ == "__main__":
    unittest.main()
