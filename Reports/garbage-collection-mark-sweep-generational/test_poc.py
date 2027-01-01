"""Unit tests for Year 4 Module 02: Garbage Collection."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

_SPEC = importlib.util.spec_from_file_location("y4_02_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGarbageCollection(unittest.TestCase):
    def test_mark_sweep_reclaims_cycles(self) -> None:
        heap = poc.MarkSweepHeap(gc_threshold=100)
        a = heap.allocate(is_root=True)
        b = heap.allocate(is_root=False)
        c = heap.allocate(is_root=False)
        heap.add_ref(b, c)
        heap.add_ref(c, b)
        reclaimed = heap.collect()
        self.assertEqual(reclaimed, 2)
        self.assertIn(a, heap.objects)
        self.assertNotIn(b, heap.objects)

    def test_generational_write_barrier_preserves_old_to_young_ref(self) -> None:
        heap = poc.GenerationalHeap(nursery_limit=10, old_limit=50, promotion_age=1)
        parent = heap.allocate(is_root=True)
        heap.minor_gc()  # promotes parent to old gen
        self.assertEqual(heap.objects[parent].gen, 1)
        child = heap.allocate(is_root=False)
        heap.add_ref(parent, child)
        self.assertIn(parent, heap.remembered_set)
        heap.minor_gc()
        self.assertIn(child, heap.objects)

    def test_generational_lower_avg_pause_than_mark_sweep(self) -> None:
        ms = poc.run_workload("mark_sweep", total_allocs=2000, long_lived_ratio=0.10, seed=42)
        gen = poc.run_workload("generational", total_allocs=2000, long_lived_ratio=0.10, seed=42)
        self.assertLess(gen["avg_pause_work"], ms["avg_pause_work"])
        self.assertLess(gen["total_gc_work"], ms["total_gc_work"])

    def test_both_collectors_get_the_same_heap(self) -> None:
        sizes = []
        real_ms, real_gen = poc.MarkSweepHeap.__init__, poc.GenerationalHeap.__init__

        def spy_ms(self, gc_threshold=400):
            sizes.append(gc_threshold)
            real_ms(self, gc_threshold)

        def spy_gen(self, nursery_limit=120, old_limit=600, promotion_age=2):
            sizes.append(nursery_limit + old_limit)
            real_gen(self, nursery_limit, old_limit, promotion_age)

        with mock.patch.object(poc.MarkSweepHeap, "__init__", spy_ms):
            with mock.patch.object(poc.GenerationalHeap, "__init__", spy_gen):
                poc.run_workload("mark_sweep", total_allocs=50)
                poc.run_workload("generational", total_allocs=50)
        self.assertEqual(sizes[0], sizes[1])


if __name__ == "__main__":
    unittest.main()
