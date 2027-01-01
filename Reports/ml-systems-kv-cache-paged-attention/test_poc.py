"""Unit tests for Master's Year 2: KV-Cache PagedAttention & CoW Prefix Sharing."""

from __future__ import annotations

import importlib.util
import random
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

    def test_fork_of_a_partly_filled_block_wastes_less_than_one_block(self) -> None:
        mgr = poc.PagedKVManager(total_token_slots=1024, block_size=16)
        mgr.allocate_sequence(0, 20)  # 2 blocks, 4 tokens in the second
        self.assertTrue(mgr.fork_sequence_cow(0, 1, 0))
        self.assertEqual(mgr.allocated_token_slots(), 32)  # nothing written yet: all shared
        self.assertTrue(mgr.fork_sequence_cow(0, 2, 4))
        self.assertEqual(len(mgr.sequences[2].block_table), 2)  # 24 tokens fit in 2 blocks
        self.assertEqual(mgr.allocated_token_slots(), 48)

    def test_random_forks_writes_and_frees_keep_the_books_straight(self) -> None:
        for seed in range(40):
            rng = random.Random(seed)
            mgr = poc.PagedKVManager(total_token_slots=512, block_size=8)
            for step in range(120):
                roll = rng.random()
                live = sorted(mgr.sequences)
                before = {s: list(mgr.sequences[s].block_table) for s in live}
                if roll < 0.3 or not live:
                    mgr.allocate_sequence(step, rng.randrange(1, 60))
                elif roll < 0.55:
                    mgr.fork_sequence_cow(rng.choice(live), step, rng.randrange(0, 20))
                elif roll < 0.8:
                    mgr.append_tokens(rng.choice(live), rng.randrange(0, 20))
                else:
                    mgr.free_sequence(rng.choice(live))
                uses = {}
                for seq in mgr.sequences.values():
                    self.assertEqual(len(seq.block_table), -(-seq.num_tokens // 8))
                    for b in seq.block_table:
                        uses[b] = uses.get(b, 0) + 1
                self.assertEqual(uses, mgr.ref_counts)
                self.assertEqual(sorted([*uses, *mgr.free_blocks]), list(range(64)))
                changed = [s for s in live if s in mgr.sequences and mgr.sequences[s].block_table != before[s]]
                self.assertLessEqual(len(changed), 1)  # a write moves blocks of the writer only
            for s in list(mgr.sequences):
                mgr.free_sequence(s)
            self.assertEqual(len(mgr.free_blocks), 64)


if __name__ == "__main__":
    unittest.main()
