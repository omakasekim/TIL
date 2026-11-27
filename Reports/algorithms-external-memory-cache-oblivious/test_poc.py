"""Unit tests for Master's Year 2: External-Memory & Cache-Oblivious Algorithms."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("cache_oblivious_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCacheOblivious(unittest.TestCase):
    def test_veb_permutation_is_bijection_and_beats_bfs(self) -> None:
        perm = poc.compute_veb_permutation(height=6)
        self.assertEqual(sorted(perm), list(range(63)))
        res = poc.benchmark_tree_layouts(height=11, block_sizes=[8, 16], seed=3)
        self.assertLess(res["B=16"]["veb_avg_block_transfers"], res["B=16"]["bfs_avg_block_transfers"] * 0.6)

    def test_cache_oblivious_transpose_beats_naive(self) -> None:
        c1 = poc.BlockCacheSim(block_size=8, num_blocks_in_cache=16)
        c2 = poc.BlockCacheSim(block_size=8, num_blocks_in_cache=16)
        m1 = poc.transpose_naive(64, c1)
        m2 = poc.transpose_cache_oblivious(64, c2)
        self.assertLess(m2 * 3, m1)


if __name__ == "__main__":
    unittest.main()
