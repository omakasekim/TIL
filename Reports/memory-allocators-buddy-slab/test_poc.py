"""Unit tests for Memory Allocators: Buddy System, Slab Cache, and First-Fit."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("mem_alloc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMemoryAllocators(unittest.TestCase):
    def test_buddy_full_coalesce(self) -> None:
        b = poc.BuddyAllocator(total_bytes=4096, min_block=64)
        addrs = [b.alloc(60) for _ in range(16)]
        self.assertTrue(all(a is not None for a in addrs))
        self.assertGreater(b.splits, 0)
        for a in addrs:
            assert a is not None
            b.free(a)
        self.assertEqual(b.free_lists[b.max_order], {0})
        self.assertEqual(len(b.allocated), 0)

    def test_slab_page_reclamation(self) -> None:
        s = poc.SlabAllocator(total_bytes=8192, page_size=4096)
        initial_pages = len(s.free_pages)
        ptrs = [s.alloc(40) for _ in range(10)]
        self.assertEqual(len(s.free_pages), initial_pages - 1)
        for p in ptrs:
            assert p is not None
            s.free(p)
        self.assertEqual(len(s.free_pages), initial_pages)

    def test_first_fit_coalesces_adjacent_blocks(self) -> None:
        ff = poc.FirstFitAllocator(total_bytes=1024, align=8)
        a = ff.alloc(100)
        b = ff.alloc(200)
        c = ff.alloc(100)
        assert a is not None and b is not None and c is not None
        ff.free(b)
        ff.free(a)
        ff.free(c)
        self.assertEqual(ff.free_list, [(0, 1024)])

    def test_benchmark_slab_lower_frag_than_buddy(self) -> None:
        res = poc.benchmark_allocators(n_ops=1000, seed=7)
        self.assertLess(res["slab"]["avg_internal_frag_pct"], res["buddy"]["avg_internal_frag_pct"])


if __name__ == "__main__":
    unittest.main()
