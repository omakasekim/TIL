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

    def test_buddy_takes_a_block_without_scanning_the_free_list(self) -> None:
        class NoScan(set):
            def __iter__(self):
                raise AssertionError("free list was scanned")

        b = poc.BuddyAllocator(total_bytes=4096, min_block=64)
        addrs = [b.alloc(64) for _ in range(64)]
        for a in addrs[::2]:
            b.free(a)
        b.free_lists = {order: NoScan(blocks) for order, blocks in b.free_lists.items()}
        self.assertEqual([b.alloc(64) for _ in range(32)], addrs[::2])

    def test_slab_does_not_look_at_full_pages(self) -> None:
        looks = []

        class Counted(list):
            def __len__(self):
                looks.append(1)
                return super().__len__()

        s = poc.SlabAllocator(total_bytes=65536, page_size=4096)
        addrs = [s.alloc(768) for _ in range(5 * 15)]
        for _, page, _ in list(s.allocated.values()):
            page.free_slots = Counted(page.free_slots)
        looks.clear()
        addrs.append(s.alloc(768))
        self.assertLess(len(looks), 5)
        self.assertEqual(len(set(addrs)), 76)


if __name__ == "__main__":
    unittest.main()
